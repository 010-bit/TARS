"""Memoria con permiso: sensibles, secretos, duplicados, contradicciones, borrado efectivo."""
import json
from datetime import datetime, timedelta

from _apoyo import fresh_dir

import tars_memoria as M


def store():
    return M.MemoryStore(fresh_dir() / "memoria.json")


def test_basico_relevancia_nunca_caducidad_persistencia():
    st = store()
    a = st.add("Prefiere respuestas cortas y en español", "preferencia")
    assert st.add("prefiere respuestas cortas y en español.")["id"] == a["id"]
    st.add("Trabaja en el proyecto TARS OS con PyQt6", "proyecto")
    st.add("Toma medicamento para la ansiedad", "dato")
    assert next(i for i in st.items() if i["text"].startswith("Toma"))["sensitive"] is True
    assert any("PyQt6" in r for r in st.relevant("¿qué opinas de mi proyecto en PyQt6?"))
    assert not any("medicamento" in r for r in st.relevant("medicamento", include_sensitive=False))
    st.never_ask("Le gusta el café")
    assert st.is_never("le gusta el cafe")
    st.data["items"][0]["confirmed"] = (datetime.now() - timedelta(days=120)).isoformat()
    assert len(st.stale()) == 1
    assert len(M.MemoryStore(st.path).items()) == 3


def test_archivo_danado_no_rompe():
    st = store()
    st.path.write_text("{roto")
    assert M.MemoryStore(st.path).items() == []


def test_datos_sensibles_en_primera_y_tercera_persona():
    sensitive = ["Es alérgico a la penicilina", "Gana 2000 al mes", "Su email es a@b.com",
                 "Vive en la calle Mayor 3", "Va al psicólogo los martes", "Tiene una hipoteca",
                 "Su teléfono 600 123 456", "Su ex se llama Ana", "Mi madre está en el hospital"]
    normal = ["Prefiere el modo oscuro", "Trabaja en el proyecto Andromeda", "Usa VS Code"]
    for t in sensitive:
        assert M.looks_sensitive(t), t
    for t in normal:
        assert not M.looks_sensitive(t), t


def test_secretos_nunca_se_guardan():
    st = store()
    for t in ("Su contraseña es hunter22", "Tarjeta 4111 1111 1111 1111", "IBAN ES91 2100 0418 4502 0005 1332",
              "DNI 12345678Z", "clave: sk-abcdefghijklmnop"):
        assert M.contains_secret(t), t
        try:
            st.add(t)
            raise AssertionError("guardó un secreto: " + t)
        except ValueError:
            pass
    ok = st.add("Usa Linux", "dato")
    try:
        st.update(ok["id"], text="Su password es abc12345")
        raise AssertionError("actualizó con un secreto")
    except ValueError:
        pass
    assert [i["text"] for i in st.items()] == ["Usa Linux"]
    cands = M.extract_candidates(lambda m: json.dumps([{"texto": "Su contraseña es hunter22", "categoria": "dato"}]),
                                 "mi contraseña es hunter22 y la uso siempre", "", st)
    assert cands == []


def test_duplicados_y_contradicciones():
    st = store()
    a = st.add("Prefiere el modo oscuro", "preferencia")
    assert st.find_similar("Prefiere el modo claro") is None
    assert st.find_conflict("Prefiere el modo claro")["id"] == a["id"]
    b = st.add("Usa Linux en el trabajo", "dato")
    assert st.find_conflict("No usa Linux en el trabajo")["id"] == b["id"]
    s = st.add("Prefiere el café sin azúcar", "preferencia")
    assert st.find_similar("Prefiere el café con azúcar") is None
    assert st.find_conflict("Prefiere el café con azúcar")["id"] == s["id"]
    p = st.add("Trabaja en el proyecto Andromeda", "proyecto")
    assert st.find_conflict("Trabaja en el proyecto Orion") is None       # varios proyectos: normal
    assert st.find_conflict("Le gustan los gatos") is None
    st.add("Prefiere el modo claro", "preferencia", replace_id=a["id"])
    assert st.get(a["id"])["text"] == "Prefiere el modo claro"
    n = len(st.items())
    st.add("Prefiere el modo oscuro", "preferencia", force_new=True)
    assert len(st.items()) == n + 1
    cands = M.extract_candidates(lambda m: json.dumps([{"texto": "Usa Windows en el trabajo", "categoria": "dato"}]),
                                 "Ahora uso Windows en el trabajo siempre", "", st)
    assert cands and cands[0]["replaces"]["id"] == b["id"]
    assert p["id"]


def test_borrado_efectivo():
    st = store()
    for _ in range(3):
        st.note_mentions("el proyecto Orion va bien")
    o = st.add("Trabaja en el proyecto Orion", "proyecto")
    assert "orion" in st.data["mentions"]
    assert st.delete(o["id"]) and "orion" not in st.data["mentions"]
    assert "Orion" not in st.path.read_text(encoding="utf-8")
    st.never_ask("algo que no quiero")
    st.path.with_suffix(".dañado.json").write_text("{viejo}")
    st.clear(everything=True)
    raw = json.loads(st.path.read_text(encoding="utf-8"))
    assert raw["items"] == [] and raw["never"] == [] and not st.path.with_suffix(".dañado.json").exists()


def test_propuestas_filtradas():
    st = store()
    st.add("Prefiere respuestas breves", "preferencia")
    raw = ('Claro: [{"texto":"Usa Windows 11 en un portátil MSI","categoria":"dato","sensible":false},'
           '{"texto":"Prefiere respuestas breves","categoria":"preferencia","sensible":false},'
           '{"texto":"Su sueldo es de 2000","categoria":"dato","sensible":false}]')
    c = M.extract_candidates(lambda m: raw, "uso windows 11 en mi portátil msi", "ok", st, allow_sensitive=False)
    assert [x["text"] for x in c] == ["Usa Windows 11 en un portátil MSI"]
    assert M.parse_candidates("no hay nada") == [] and M.parse_candidates("[]") == []
    assert M.worth_checking("yo siempre prefiero usar el modo oscuro en todo")
    assert not M.worth_checking("hola qué tal")
