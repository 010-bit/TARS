"""Tarjetas del chat: memoria con permiso, y recordatorios.
"""
from PyQt6.QtWidgets import QInputDialog

import tars_cerebro as cerebro
import tars_memoria as memoria
import tars_estado as estado
from tars_estado import (
    history,
    memory_store,
    section,
    uuid_short,
)
from tars_conversacion import (
    background,
)


class TarjetasMixin:
    """Tarjetas del chat: memoria con permiso, y recordatorios.

    Mezcla de TarsWindow: usa self.* de la ventana."""

    # ---------- memoria con permiso ----------
    def _propose_memory(self, cand, lead=None):
        cid = "m" + uuid_short()
        self.cards[cid] = {"type": "mem", "cand": cand}
        tag = " 🔒" if cand.get("sensitive") else ""
        old = cand.get("replaces") or memory_store.find_conflict(cand["text"])
        if old:                                   # contradice algo guardado: preguntar qué vale
            cand["replaces"] = {"id": old["id"], "text": old["text"]}
            self._card(f"◆ Tengo guardado «{old['text']}», pero ahora parece que «{cand['text']}».{tag} "
                       "¿Cuál es la buena?",
                       [("Reemplazar", f"tars:mem-save:{cid}"), ("Guardar ambas", f"tars:mem-both:{cid}"),
                        ("Dejar la antigua", f"tars:mem-skip:{cid}")])
            return
        text = lead or f"¿Quieres que recuerde: «{cand['text']}»?{tag}"
        if cand.get("reason") and not lead:
            text += f"  ({cand['reason']})"
        self._card("◆ " + text, [("Guardar", f"tars:mem-save:{cid}"), ("Editar", f"tars:mem-edit:{cid}"),
                                 ("Ahora no", f"tars:mem-skip:{cid}"), ("Nunca preguntar esto", f"tars:mem-never:{cid}")])

    def _suggest_memories(self, prompt, reply):
        mem = section("memory")
        if not (mem.get("suggest", True) and memoria.worth_checking(prompt) and cerebro.connection_configured()):
            return
        allow = not mem.get("no_sensitive", False)
        complete = lambda messages: cerebro.complete_text(estado.client, messages)
        epoch = history.epoch
        background("mem_candidates", lambda: (epoch, memoria.extract_candidates(
            complete, prompt, reply, memory_store, allow)))

    def ask_stale_memory(self):
        stale = memory_store.stale()
        if not stale:
            return
        item = stale[0]
        cid = "s" + uuid_short()
        self.cards[cid] = {"type": "stale", "id": item["id"]}
        self._card(f"◆ Hace tiempo que guardé esto: «{item['text']}». ¿Sigue siendo válido?",
                   [("Sí, sigue", f"tars:stale-ok:{cid}"), ("Editar", f"tars:stale-edit:{cid}"),
                    ("Borrar", f"tars:stale-del:{cid}")])

    def on_card_link(self, url):
        target = url.toString()
        if target.startswith(("http://", "https://")):          # titulares de noticias
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
            return
        if target.startswith("tars:act-") and hasattr(self, "on_action_link"):
            self.on_action_link(target)
            return
        if not target.startswith("tars:"):
            return
        action, _, cid = target[5:].partition(":")
        card = self.cards.pop(cid, None)
        if card is None:
            return                                   # ya respondida
        if card["type"] == "mem":
            cand = card["cand"]
            if action in ("mem-save", "mem-both", "mem-edit"):
                text, ok = cand["text"], True
                if action == "mem-edit":
                    text, ok = QInputDialog.getText(self, "Editar antes de guardar", "Texto:", text=cand["text"])
                if not (ok and text.strip()):
                    self.cards[cid] = card               # cancelado: la tarjeta sigue abierta
                    return
                replace = (cand.get("replaces") or {}).get("id") if action == "mem-save" else None
                try:
                    memory_store.add(text, cand["category"], cand.get("sensitive"), replace_id=replace,
                                     force_new=(action == "mem-both"))
                    verb = "Reemplazado" if replace else "Guardado"
                    self._system_line(f"{verb} en la memoria: «{text.strip()}».", self.DIM)
                except ValueError as exc:
                    self._system_line(f"No lo guardé: {exc}", "#ffaa33")
            elif action == "mem-never":
                memory_store.never_ask(cand["text"])
                self._system_line("Entendido: no volveré a proponer eso.", self.DIM)
            else:
                self._system_line("De acuerdo, no lo guardo.", self.DIM)
        elif card["type"] == "stale":
            if action == "stale-ok":
                memory_store.confirm(card["id"])
                self._system_line("Confirmado. Lo mantengo.", self.DIM)
            elif action == "stale-edit":
                item = memory_store.get(card["id"])
                text, ok = QInputDialog.getText(self, "Actualizar memoria", "Texto:", text=item["text"] if item else "")
                if ok and text.strip():
                    memory_store.update(card["id"], text=text)
                    self._system_line("Memoria actualizada.", self.DIM)
            else:
                memory_store.delete(card["id"])
                self._system_line("Memoria borrada.", self.DIM)
        elif card["type"].startswith("ops-"):
            self.ops_card(action, card)
        elif card["type"] == "coach":
            self.coach_consent(action == "coach-yes")
        elif card["type"] == "watch":
            self.watch_consent(action == "watch-yes")
        elif card["type"] == "local-plan-b":
            self.fallback_card(action, card)
        elif card["type"] == "local":
            self.local_card(action, card)
        elif card["type"] == "remind":
            kind = card["kind"]
            if action == "rem-done":
                self.reminders.done(kind)
                self._system_line("Registrado. Bien hecho.", self.DIM)
            else:
                self.reminders.snooze(kind, 10)
                self._system_line("Te lo recuerdo en 10 minutos.", self.DIM)
        self._refresh_settings()

