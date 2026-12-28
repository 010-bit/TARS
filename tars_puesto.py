"""TARS · el puesto: quién eres, qué te importa y qué no debe hacer nunca (~/.tars/puesto.md).

Es texto normal que TARS lee en CADA mensaje. Lo escribes tú, sale de una entrevista de 8 preguntas
(local, sin gastar tokens) o lo propone TARS y tú lo firmas: nunca se cambia sin tu visto bueno.
Conviene que sea corto: cuanto más largo, peor se cumple.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import tars_memoria as memoria

MAX_CHARS = 6000
WARN_CHARS = 3500
RULES_TITLE = "## Reglas"

QUESTIONS = (   # (apartado del documento, pregunta)
    ("Quién es el usuario", "¿Cómo te llamas y a qué te dedicas (estudio, trabajo, proyectos)?"),
    ("En qué anda ahora", "¿En qué proyectos o metas estás metido ahora mismo?"),
    ("Tareas que más tiempo le quitan", "¿Qué tareas repites y te quitan más tiempo?"),
    ("Dónde están sus cosas", "¿En qué carpetas o apps guardas lo importante?"),
    ("Cómo hablarle", "¿Cómo quieres que te hable: corto, detallado, técnico, con qué palabras no?"),
    ("Horario", "¿Qué horario llevas y a qué horas no debo molestarte?"),
    ("Lo que más le importa", "Cuando hay prisa, ¿qué va primero para ti?"),
    ("Nunca", "¿Qué no debo hacer NUNCA sin preguntarte antes?"),
)
SKIP = {"saltar", "salta", "paso", "siguiente", "no se", "nada", "-"}
CANCEL = {"cancelar", "cancela", "salir", "parar", "para", "dejalo", "termina"}


def data_dir():
    return Path(os.getenv("TARS_DATA_DIR", str(Path.home() / ".tars")))


def path():
    return data_dir() / "puesto.md"


def load():
    try:
        return path().read_text(encoding="utf-8-sig").strip()[:MAX_CHARS]
    except (OSError, UnicodeDecodeError):
        return ""


def save(text):
    """Guarda el puesto (la versión anterior queda en puesto.anterior.md). Lanza ValueError si no vale."""
    text = str(text or "").replace("\r\n", "\n").strip()
    if len(text) > MAX_CHARS:
        raise ValueError(f"es demasiado largo ({len(text)} caracteres; el máximo es {MAX_CHARS})")
    if memoria.contains_secret(text):
        raise ValueError("parece llevar una contraseña o una clave, y esto viaja al modelo en cada mensaje")
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.with_name("puesto.anterior.md").write_bytes(p.read_bytes())
    tmp = p.with_suffix(".tmp")
    tmp.write_text(text + "\n" if text else "", encoding="utf-8")
    tmp.replace(p)
    return text


def rules(text=None):
    """Las reglas (líneas con guion bajo «## Reglas»)."""
    text = load() if text is None else text
    _, sep, rest = text.partition(RULES_TITLE)
    if not sep:
        return []
    return [ln[2:].strip() for ln in rest.split("\n## ")[0].splitlines() if ln.startswith("- ")]


def add_rule(rule):
    """Añade una regla. Devuelve False si ya estaba."""
    rule = " ".join(str(rule or "").split()).strip("-• ")
    if len(rule) < 4:
        raise ValueError("la regla está vacía")
    if len(rule) > 300:
        raise ValueError("la regla es demasiado larga: mejor una frase concreta")
    text = load()
    if memoria.normalize(rule) in {memoria.normalize(r) for r in rules(text)}:
        return False
    head, sep, rest = text.partition(RULES_TITLE)
    if not sep:
        text = (text + "\n\n" if text else "") + f"{RULES_TITLE}\n- {rule}"
    else:
        body, nxt, tail = rest.partition("\n## ")
        text = f"{head}{sep}{body.rstrip()}\n- {rule}" + (f"\n\n## {tail}" if nxt else "")
    save(text)
    return True


def prompt_note():
    """Lo que se añade al prompt de sistema, o None si aún no hay puesto."""
    text = load()
    if not text:
        return None
    return ("TU PUESTO (lo escribió o lo aprobó el usuario; síguelo siempre salvo que choque con las reglas fijas "
            "o con la seguridad):\n" + text)


class Interview:
    """Entrevista en el chat, una pregunta cada vez. No usa el modelo."""

    def __init__(self):
        self.i, self.answers = 0, []

    def question(self):
        return f"({self.i + 1}/{len(QUESTIONS)}) {QUESTIONS[self.i][1]}"

    def answer(self, text):
        """Devuelve ("pregunta", texto) · ("aviso", texto) · ("fin", documento) · ("cancelada", "")."""
        text = " ".join(str(text or "").split())
        word = memoria.normalize(text)
        if word in CANCEL:
            return "cancelada", ""
        if memoria.contains_secret(text):
            return "aviso", "Eso parece una contraseña o una clave: no la guardo. Contéstame sin ella."
        self.answers.append("" if word in SKIP or text == "-" else text[:600])
        self.i += 1
        if self.i < len(QUESTIONS):
            return "pregunta", self.question()
        return "fin", self.document()

    def document(self):
        parts, never, old = ["# Puesto de TARS"], "", load()
        for (title, _), ans in zip(QUESTIONS, self.answers):
            if not ans and title != "Nunca":            # saltar una pregunta conserva lo que ya había escrito
                m = re.search(rf"^## {re.escape(title)}\n(.*?)(?=\n## |\Z)", old, re.S | re.M)
                ans = m.group(1).strip() if m else ""
            if ans and title == "Nunca":
                never = ans
            elif ans:
                parts.append(f"## {title}\n{ans}")
        known = rules()                                 # repetir la entrevista no borra las reglas ganadas
        new = [f"Nunca, sin preguntar antes: {never}"] if never else []
        lines = new + [r for r in known if not (new and r.startswith("Nunca, sin preguntar antes:"))]
        if lines:
            parts.append(RULES_TITLE + "\n" + "\n".join(f"- {r}" for r in lines))
        return "\n\n".join(parts)


RULE_RE = re.compile(r"^\s*(?:tars,?\s+)?(?:a[ñn]ade|agrega|pon|apunta)\s+(?:a|en)\s+(?:tu|el)\s+puesto\s*(?:que|:|,)?\s*(.+)$|"
                     r"^\s*(?:nueva\s+)?regla\s*:\s*(.+)$", re.I | re.S)


def parse_rule(text):
    """«añade a tu puesto que…» / «regla: …» → la regla, con sus tildes y mayúsculas; o None."""
    m = RULE_RE.match(str(text or ""))
    return (m.group(1) or m.group(2)).strip() if m else None
