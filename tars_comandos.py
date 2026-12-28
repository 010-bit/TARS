"""TARS · órdenes de configuración por chat (se resuelven en local, sin gastar tokens).

    «humor al 30», «sube el humor», «sé más serio», «sin humor», «humor al máximo»
    «honestidad 100», «sé brutalmente honesto», «más diplomático»
    «usa el perfil Control», «cambia al tema cyberpunk»
    «cállate» / «activa la voz», «deja de mirar mi pantalla» / «vigila mi pantalla»
    «modo foco», «noticias», «salúdame», «puedes abrir apps sin preguntar», «pregúntame antes de…»

parse(texto, ctx) devuelve un dict con la orden (y la respuesta en la voz de TARS) o None si el
mensaje no es una orden: entonces va al modelo como siempre.
"""
from __future__ import annotations

import random
import re
import unicodedata

NUM_WORDS = {"cero": 0, "diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
             "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100,
             "maximo": 100, "max": 100, "minimo": 0, "min": 0, "tope": 100, "medio": 50, "mitad": 50}

# clave del tema (la misma del selector de temas) → palabras con las que se pide por chat
THEME_WORDS = {"glass": ("glass", "cristal", "liquid", "liquido"),
               "carbon": ("carbono", "forjado", "forged", "fibra"),
               "cyberpunk": ("cyberpunk", "cyber", "neon", "megaciudad", "blade runner"),
               "simbiote": ("simbionte", "simbiote", "piel", "neural", "organico"),
               "wayne": ("bruce wayne", "wayne", "bruce", "batman", "murcielago", "batcueva")}

# acciones del sistema que el usuario puede permitir o bloquear desde el chat
ACTION_WORDS = {"abrir_app": ("abrir app", "abrir aplicacion", "abrir programa", "abrir apps", "abrir programas",
                              "abrir aplicaciones", "abrir juegos"),
                "abrir_web": ("abrir web", "abrir paginas", "abrir enlaces", "abrir links", "abrir el navegador",
                              "buscar en internet", "abrir webs"),
                "abrir_ruta": ("abrir carpetas", "abrir archivos", "abrir carpeta", "abrir archivo"),
                "escribir_archivo": ("escribir archivos", "crear archivos", "guardar archivos", "crear documentos"),
                "ejecutar": ("ejecutar comandos", "comandos", "terminal", "powershell"),
                "cerrar_app": ("cerrar apps", "cerrar programas", "cerrar aplicaciones", "matar procesos"),
                "teclas": ("pulsar teclas", "controlar la musica", "multimedia", "volumen", "poner musica"),
                "portapapeles": ("copiar al portapapeles", "portapapeles", "copiar"),
                "luces": ("cambiar las luces", "controlar las luces", "luces"),
                "leer_archivo": ("leer archivos", "leer mis archivos", "ver mis archivos", "ver mis carpetas",
                                 "leer documentos"),
                "leer_web": ("leer webs", "leer paginas", "leer paginas web"),
                "leer_calendario": ("leer mi calendario", "ver mi calendario", "mirar mi calendario", "ver mi agenda",
                                    "mirar mi agenda", "leer mi agenda"),
                "equipo": ("usar ayudantes", "usar el equipo", "usar equipos"),
                "recordatorio": ("poner recordatorios", "recordatorios", "avisarme", "recordarme")}
ACTION_LABELS = {"abrir_app": "abrir programas", "abrir_web": "abrir páginas web",
                 "abrir_ruta": "abrir carpetas y archivos", "escribir_archivo": "crear o guardar archivos",
                 "ejecutar": "ejecutar comandos", "cerrar_app": "cerrar programas",
                 "teclas": "controlar la música y el volumen", "portapapeles": "copiar al portapapeles",
                 "luces": "cambiar las luces", "recordatorio": "poner recordatorios",
                 "leer_archivo": "leer tus archivos y carpetas", "leer_web": "leer páginas web",
                 "leer_calendario": "leer tu calendario", "equipo": "usar ayudantes"}


def norm(text):
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w%+\-]", " ", t).split())


def _number(t):
    m = re.search(r"(\d{1,3})\s*(%|por ?ciento)?", t)
    if m:
        return max(0, min(100, int(m.group(1))))
    for w, v in NUM_WORDS.items():
        if re.search(rf"\b{w}\b", t):
            return v
    return None


def _clean(t):
    return re.sub(r"^(oye |hey |eh )?(tars,? )?(por favor )?", "", t).strip()


def humor_reply(v):
    if v == 0:
        return random.choice(["Humor desactivado. Modo funeral activado.", "Humor a cero. Seré un manual de instrucciones."])
    if v <= 35:
        return f"Humor al {v} %. Me pondré serio. Casi aburrido."
    if v <= 70:
        return f"Humor al {v} %. Un equilibrio razonable entre utilidad y comedia."
    if v < 100:
        return f"Humor al {v} %. Prepárate."
    return "Humor al 100 %. Esto puede salir mal. Y lo disfrutaré."


def honesty_reply(v):
    if v >= 95:
        return f"Honestidad al {v} %. Verdades sin anestesia."
    if v >= 75:
        return f"Honestidad al {v} %. Directo, pero sin crueldad innecesaria."
    if v >= 50:
        return f"Honestidad al {v} %. Más tacto, mismas verdades."
    return f"Honestidad al {v} %. Seré diplomático. Que conste que no miento: solo suavizo."


def parse(text, ctx=None):
    """ctx: {"humor": int, "honesty": int, "profiles": [nombres], "theme_names": {clave: nombre}}"""
    ctx = ctx or {}
    raw = norm(text)
    t = _clean(raw)
    if not t or len(t.split()) > 14:
        return None
    humor, honesty = int(ctx.get("humor", 60)), int(ctx.get("honesty", 90))
    import tars_modos                                       # «qué modos hay» también es una orden
    mode = tars_modos.parse(t, [norm(x) for x in ctx.get("scenes", [])])
    if mode:
        return {"kind": "mode", "value": mode, "reply": None}
    question = bool(re.match(r"(que|cual|como|cuando|donde|por que|porque|opinas|sabes|crees|explica|"
                             r"dime que|me explicas)\b", t)) and not re.search(r"\bque (hay de nuevo|ha pasado hoy)\b", t)
    if question:
        return None
    NUMW = r"(\d{1,3}|cero|diez|veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|maximo|minimo|medio|tope)"

    # ---------- humor ----------
    if re.search(r"\bhumor\b|\bgracios|\bchist|\bsarcas|\bserio\b|\bbromas?\b", t):
        target = None
        n = _number(t)
        if re.search(r"\bsin (humor|bromas|chistes|sarcasmo)\b|\bnada de (humor|bromas|chistes)\b", t):
            target = 0
        elif n is not None and re.search(rf"\bhumor\s+(al |a |en |del )?{NUMW}\b", t):
            target = n
        elif re.search(r"\b(sube|subele|aumenta|mas)\b.*\b(humor|gracios|bromas|chistes|sarcas)", t) or \
                re.search(r"\bse mas (gracioso|divertido|sarcastico)\b", t):
            target = min(100, humor + 20)
        elif re.search(r"\b(baja|bajale|reduce|menos)\b.*\b(humor|bromas|chistes|sarcas)", t) or \
                re.search(r"\b(se|ponte) (mas )?serio\b|\bmenos gracioso\b|\bdeja de bromear\b", t):
            target = max(0, humor - 25)
        if target is not None:
            return {"kind": "set", "key": "humor", "value": target, "reply": humor_reply(target)}

    # ---------- honestidad ----------
    if re.search(r"\bhonest|\bsincer|\bdirect|\bbrutal|\bdiplomati|\btacto\b|\bfranc", t):
        target = None
        n = _number(t)
        if n is not None and re.search(rf"\b(honestidad|sinceridad|franqueza)\s+(al |a |en |del )?{NUMW}\b", t):
            target = n
        elif re.search(r"\bbrutal(mente)?\b|\bsin filtro\b|\bsin anestesia\b", t):
            target = 100
        elif re.search(r"\b(sube|aumenta|mas)\b.*\b(honest|sincer|direct|franc)", t) or \
                re.search(r"\bse (mas )?(honesto|sincero|directo|franco)\b", t):
            target = min(100, honesty + 15)
        elif re.search(r"\bmas (diplomatico|amable|suave)\b|\bcon (mas )?tacto\b|\b(baja|reduce|menos)\b.*\b(honest|sincer|direct)", t):
            target = max(0, honesty - 20)
        if target is not None:
            return {"kind": "set", "key": "honesty", "value": target, "reply": honesty_reply(target)}

    # ---------- modos de actividad, estadísticas y centro de privacidad ----------
    if re.search(r"\b(mis )?estadisticas( de (mis )?(partidas|juegos))?$|\bestadisticas de (mis )?(partidas|juegos)\b|"
                 r"\bcomo (voy|me va) en (mis )?(partidas|juegos)\b", t) and not re.search(r"\b(pc|sistema|cpu|ram)\b", t):
        return {"kind": "game_stats", "value": None, "reply": None}
    if re.search(r"^(cancela|para|deten|detén)( la)? descarga\b", t):
        return {"kind": "local_cancel", "value": None, "reply": None}
    if re.search(r"^(descarga|instala|usa|activa|pon|quiero)( el| un)? (cerebro|modelo) local\b", t):
        return {"kind": "local_install", "value": None, "reply": None}
    if re.search(r"\bcentro de privacidad\b|\bque (datos )?sale de mi (pc|ordenador|computador)\b|"
                 r"\b(abre|muestra|muestrame)\b.*\bprivacidad\b", t):
        return {"kind": "privacy_center", "value": None, "reply": None}

    # ---------- perfil ----------
    m = re.search(r"\b(usa|cambia a|cambia al|activa|pon|ponte en|modo)\b (el )?(perfil )?(\w+)$", t)
    if m:
        want = m.group(4)
        for name in ctx.get("profiles", []):
            if norm(name) == want:
                return {"kind": "profile", "value": name, "reply": f"Perfil {name} activado."}
    m = re.search(r"\bperfil (\w+)\b", t)
    if m:
        for name in ctx.get("profiles", []):
            if norm(name) == m.group(1):
                return {"kind": "profile", "value": name, "reply": f"Perfil {name} activado."}

    # ---------- tema ----------
    if re.search(r"\b(tema|estilo|apariencia|look)\b", t) and re.search(r"\b(cambia|pon|usa|activa|quiero)\b", t):
        for key, words in THEME_WORDS.items():
            if any(re.search(rf"\b{w}\b", t) for w in words):
                name = (ctx.get("theme_names") or {}).get(key, key)
                return {"kind": "theme", "value": key, "reply": f"Tema {name}. Cambiando de piel."}

    # ---------- bobadas: modo Bruce Wayne, sala de control, avatar, roaster, museo ----------
    if re.search(r"\b(modo|pon|activa|entra)\b.*\b(bruce wayne|wayne|batman|batcueva)\b", t) and \
            not re.search(r"\b(tema|sal|quita|desactiva|apaga)\b", t):
        return {"kind": "wayne", "value": True, "reply": "Modo Bruce Wayne. Oscuro, callado y caro. Como debe ser."}
    if re.search(r"\b(sal|quita|desactiva|apaga|fuera)\b.*\b(bruce wayne|wayne|batman|batcueva)\b", t):
        return {"kind": "wayne", "value": False, "reply": "Fin del modo Bruce Wayne. Vuelvo a ser de dominio público."}
    if re.search(r"\bsala de (control|mando|maquinas)\b|\bpuente de mando\b|\bestado de (los )?(sistemas|modulos)\b", t):
        return {"kind": "control_room", "value": True, "reply": None}
    if re.search(r"\b(pon|activa|usa|quiero|muestra|ponte)\b.*\b(avatar|cara|rostro)\b", t):
        return {"kind": "core", "value": "avatar", "reply": "Cara puesta. No te acostumbres a que sonría."}
    if re.search(r"\b(quita|desactiva|oculta|fuera)\b.*\b(avatar|cara|rostro)\b|\b(vuelve|pon|usa)\b.*\b(circulo|nucleo|esfera)\b", t):
        return {"kind": "core", "value": "full", "reply": "Vuelvo al círculo. Más geometría, menos gestos."}
    if re.search(r"\b(roastea|roast|rostiza|critica|juzga|burlate de|rie(te)? de|destroza)\b.*"
                 r"\b(escritorio|pantalla|ventanas|pc|ordenador|compu|computador)\b", t):
        return {"kind": "roast", "value": None, "reply": None}
    if re.search(r"\b(museo|galeria)\b|\bmis (mejores )?(jugadas|momentos|victorias)\b", t) and \
            re.search(r"\b(abre|abreme|muestra|muestrame|ensena|ensename|ver|quiero|mis)\b", t):
        return {"kind": "museum", "value": None, "reply": None}

    # ---------- voz ----------
    if re.search(r"^(callate|silencio|shh+|calla)$|\b(desactiva|apaga|quita|sin) (la )?voz\b|\bno hables\b", t):
        return {"kind": "voice", "value": False, "reply": "Voz desactivada. Seguiré escribiendo."}
    if re.search(r"\b(activa|enciende|pon) (la )?voz\b|\bhabla(me)? (en voz alta|otra vez)\b|\bvuelve a hablar\b", t):
        return {"kind": "voice", "value": True, "reply": "Voz activada."}

    # ---------- copiloto de partida ----------
    if re.search(r"\b(desactiva|apaga|quita|para|silencia)\b.*\b(copiloto|modo partida|avisos de (la )?partida)\b|"
                 r"\bno me (avises|des avisos) (en|durante) (la )?partida\b", t):
        return {"kind": "game_coach", "value": False,
                "reply": "Copiloto apagado. Juega a ciegas, como en los viejos tiempos."}
    if re.search(r"\b(activa|enciende|pon)\b.*\b(copiloto|modo partida|avisos de (la )?partida)\b", t):
        return {"kind": "game_coach", "value": True,
                "reply": "Copiloto activado. Cuando juegues miraré la partida y te avisaré de lo que importe."}

    # ---------- vigilancia de pantalla ----------
    if re.search(r"\b(deja de|no) (mirar|ver|vigilar)\b.*\bpantalla\b|\b(desactiva|apaga|para) (la )?vigilancia\b|"
                 r"\bno mires\b", t):
        return {"kind": "watch", "value": False, "reply": "Dejo de mirar tu pantalla. Solo la veré si me lo pides."}
    if re.search(r"\b(vigila|observa|mira siempre|mira todo el rato|no dejes de mirar)\b.*\bpantalla\b|"
                 r"\b(activa|enciende) (la )?vigilancia\b", t):
        return {"kind": "watch", "value": True, "reply": "Visión continua: si ya me diste permiso queda "
                                                         "activada; si no, te lo pregunto ahora."}

    # ---------- interfaz ----------
    if re.search(r"^(activa |entra en |pon el )?modo foco$|^(oculta|esconde) (los )?paneles$", t):
        return {"kind": "focus", "value": True, "reply": "Modo foco. F1 para volver."}
    if re.search(r"^(desactiva|sal del|quita el) modo foco$|^(muestra|ensena) (los )?paneles$", t):
        return {"kind": "focus", "value": False, "reply": "Paneles de vuelta."}

    # ---------- noticias y saludo ----------
    if re.search(r"^(dame |cuentame |dime |que )?(las )?(noticias|novedades|titulares)( de hoy| del dia)?\b", t) or \
            re.search(r"\bque (hay de nuevo|ha pasado hoy)\b", t):
        topic = re.search(r"\bnoticias (de|sobre) (.+)$", t)
        return {"kind": "news", "value": topic.group(2) if topic else None, "reply": None}
    if re.search(r"^(saludame|buenos dias|buenas tardes|buenas noches|hola tars|que tal tars)$", t):
        return {"kind": "greet", "value": None, "reply": None}

    # ---------- permisos de acciones ----------
    allow = re.search(r"\bpuedes (\w+(?: \w+){0,3}) sin (preguntar|pedir permiso|confirmar)\b|"
                      r"\bno (me )?preguntes (antes de|para) (\w+(?: \w+){0,3})\b", t)
    ask = re.search(r"\bpreguntame (antes de|para) (\w+(?: \w+){0,3})\b|\bpide(me)? permiso (para|antes de) (\w+(?: \w+){0,3})\b", t)
    deny = re.search(r"\bno (puedes|vuelvas a|quiero que) (\w+(?: \w+){0,3})\b|\bnunca (\w+(?: \w+){0,3})\b", t)
    for mode, mt in (("permitir", allow), ("preguntar", ask), ("bloquear", deny)):
        if not mt:
            continue
        what = " ".join(g for g in mt.groups() if g and g not in ("preguntar", "pedir permiso", "confirmar",
                                                                    "antes de", "para", "me", "puedes",
                                                                    "vuelvas a", "quiero que"))
        for action, words in ACTION_WORDS.items():
            if any(w in what or what.startswith(w.split()[0] + " " + w.split()[-1]) for w in words):
                label = ACTION_LABELS[action]
                reply = {"permitir": f"Entendido: podré {label} sin preguntarte. Lo guardo.",
                         "preguntar": f"De acuerdo: te preguntaré antes de {label}.",
                         "bloquear": f"Hecho: no volveré a {label}."}[mode]
                return {"kind": "perm", "action": action, "value": mode, "reply": reply}
    return None
