"""Conversación con el modelo: contexto del equipo, consulta en streaming, worker con cancelación por
petición, comprobación del enlace y máquina de estados del núcleo.
"""
import time
import queue
import threading

import tars_acciones as acciones
import tars_cerebro as cerebro
import tars_sistema as sistema
import tars_estado as estado
from tars_estado import (
    LOGGER,
    STREAM_DEBUG,
    history,
    monitor,
    response_queue,
    stats_lock,
    sys_stats,
)


# ==================== THREADS ====================
def build_context_note(prompt, extras):
    """Capacidades + telemetría en vivo. Se calcula en el hilo del chat (no bloquea la UI)."""
    extras = extras or {}
    try:
        note = sistema.system_context(monitor.snapshot(), detailed=sistema.wants_system_detail(prompt),
                                      lights=extras.get("lights"),
                                      screen_attached=bool(extras.get("image")),
                                      screen_declined=bool(extras.get("screen_declined")),
                                      watching=bool(extras.get("watching")),
                                      screen_allowed=bool(extras.get("screen_allowed")))
        if extras.get("actions_note"):
            # Lo fijo primero y lo que cambia en cada mensaje (hora, CPU…) al final: así el servidor de
            # modelos reutiliza lo ya procesado. En el cerebro local se nota mucho.
            note = extras["actions_note"] + "\n" + note
        return note
    except Exception:
        LOGGER.exception("No se pudo construir el contexto del equipo")
        return None


def query_model(req_id, prompt, config, cancel_event=None, memories=None, extras=None):
    """Consulta en streaming. Todos los eventos llevan req_id para que la UI los asigne
    al bloque correcto: (tipo, req_id, datos)."""
    start_time = time.perf_counter()
    extras = extras or {}
    with history.lock:
        past = history.messages()
        epoch = history.epoch
    # Solo turnos completos y como máximo MAX_CONTEXT_MESSAGES (ver tars_cerebro.trim_to_turns).
    messages = cerebro.build_messages(past, prompt, config, memories=memories,
                                      context_note=build_context_note(prompt, extras),
                                      image_b64=extras.get("image"))
    chunks = [0]
    blocks = acciones.BlockFilter()          # los bloques [[ACCION …]] no se ven en el chat

    def on_start():
        response_queue.put(("stream_start", req_id, ""))

    def on_chunk(content):
        chunks[0] += 1
        if STREAM_DEBUG:
            LOGGER.info("#%s fragmento %s: %r", req_id, chunks[0], content)
        visible = blocks.feed(content)
        if visible:
            response_queue.put(("stream_chunk", req_id, visible))

    def on_retry(attempt, delay):
        response_queue.put(("stream_retry", req_id, (attempt, delay)))

    try:
        reply, finish = cerebro.stream_reply(estado.client, messages, on_chunk=on_chunk, on_start=on_start,
                                             cancel_event=cancel_event, on_retry=on_retry)
        with stats_lock:
            sys_stats["latency"] = int((time.perf_counter() - start_time) * 1000)
        tail = blocks.flush()
        if tail:
            response_queue.put(("stream_chunk", req_id, tail))
        reply, actions = acciones.extract(reply)
        if finish == "length":                   # respuesta cortada: sus acciones podrían ir a medias
            actions = []
        stored = reply + ("\n[pedí: " + "; ".join(acciones.describe(a) for a in actions) + "]" if actions else "")
        # Respuestas vacías, truncadas, filtradas o detenidas no se guardan como turno completo.
        saved = cerebro.is_complete_reply(stored, finish) and history.add_turn(prompt, stored.strip(), epoch)
        LOGGER.info("Respuesta #%s recibida: %s fragmentos, %s caracteres, fin=%s, guardada=%s",
                    req_id, chunks[0], len(reply), finish, saved)
        response_queue.put(("stream_end", req_id, {"reply": reply, "finish": finish, "actions": actions,
                                                   "chunks": chunks[0], "prompt": prompt}))
    except cerebro.NotConfigured as e:
        response_queue.put(("error", req_id, str(e)))
    except Exception as e:
        LOGGER.exception("Falló la consulta #%s al modelo (%s fragmentos recibidos)", req_id, chunks[0])
        msg = f"{type(e).__name__}: {str(e)[:220]}"
        low = str(e).lower()
        if extras.get("image") and chunks[0] == 0 and any(w in low for w in (
                "image", "vision", "multimodal", "content type", "image_url", "unsupported", "400")):
            response_queue.put(("vision_unsupported", None, msg))
            msg = ("Este modelo no acepta imágenes, así que no puede ver la pantalla. Elige un modelo "
                   "con visión en ⚙ AJUSTES → CONEXIÓN o pregúntame sin pedir la pantalla. (" + msg[:120] + ")")
        response_queue.put(("error", req_id, msg))


class ChatWorker:
    """Worker único para serializar consultas y evitar crear hilos por envío.

    Cada petición lleva SU propio evento de cancelación, creado al encolarla: así DETENER
    funciona aunque se pulse antes de que el hilo empiece la petición, y cancelar nunca
    afecta a una petición posterior."""
    def __init__(self, runner=None):
        self.runner = runner                    # por defecto query_model (las pruebas lo sustituyen)
        self.jobs = queue.Queue(maxsize=8)
        self.lock = threading.Lock()
        self.pending = {}                       # req_id → Event (encoladas o en curso)
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="tars-chat", daemon=True)
        self.thread.start()

    @property
    def cancel_event(self):                     # compatibilidad: evento de la petición en curso
        with self.lock:
            return next(iter(self.pending.values()), threading.Event())

    def submit(self, req_id, prompt, config, memories=None, extras=None):
        if self.stopping.is_set():
            return False
        ev = threading.Event()
        try:
            with self.lock:
                self.pending[req_id] = ev
            self.jobs.put_nowait((req_id, prompt, dict(config), memories, extras, ev))
            return True
        except queue.Full:
            with self.lock:
                self.pending.pop(req_id, None)
            return False

    def cancel(self, req_id=None):
        """Detiene la petición indicada, o todas las encoladas y la que está en curso.
        Ningún turno cancelado se guarda."""
        with self.lock:
            events = [self.pending[req_id]] if req_id in self.pending else list(self.pending.values())
        for ev in events:
            ev.set()

    def busy(self):
        with self.lock:
            return bool(self.pending)

    def shutdown(self, wait=2.0):
        """Cierre ordenado: cancela todo, no acepta más y espera un poco a que el hilo suelte."""
        self.stopping.set()
        self.cancel()
        try:
            self.jobs.put_nowait(None)               # despierta al hilo si está esperando
        except queue.Full:
            pass                                     # cola llena: el hilo ve «stopping» igualmente
        self.thread.join(timeout=wait)
        return not self.thread.is_alive()

    def _run(self):
        while True:
            # Nunca se bloquea para siempre: aunque el centinela no quepa en una cola llena,
            # el hilo comprueba «stopping» cada medio segundo y termina.
            try:
                job = self.jobs.get(timeout=0.5)
            except queue.Empty:
                if self.stopping.is_set():
                    return
                continue
            try:
                if job is None:
                    if self.stopping.is_set():
                        return
                    continue
                req_id, prompt, config, memories, extras, ev = job
                if ev.is_set() or self.stopping.is_set():       # cancelada antes de empezar
                    response_queue.put(("stream_end", req_id, {"reply": "", "finish": "cancelled",
                                                               "chunks": 0, "prompt": prompt}))
                    continue
                (self.runner or query_model)(req_id, prompt, config, ev, memories, extras)
            except Exception:                        # un fallo de una petición no mata el worker
                LOGGER.exception("El worker del chat falló con la petición %s", job and job[0])
            finally:
                if job is not None:
                    with self.lock:
                        self.pending.pop(job[0], None)
                self.jobs.task_done()


chat_worker = ChatWorker()


def check_link_async():
    """Verifica el enlace y mide la latencia sin bloquear la interfaz. Si la clave es rechazada,
    el cerebro prueba las claves alternativas de config.local.json (si existen)."""
    def run():
        new_client, ok, msg, new_key, latency = cerebro.auto_connect()
        response_queue.put(("link_status", None, (ok, msg, new_client, new_key, latency)))
    threading.Thread(target=run, name="tars-link", daemon=True).start()


BACKGROUND_MAX = 12                       # tareas en segundo plano a la vez, como mucho
_background_slots = threading.BoundedSemaphore(BACKGROUND_MAX)


def background(kind, fn, *args):
    """Ejecuta fn en un hilo y entrega el resultado a la UI como evento (kind, None, resultado).
    Nunca hay más de BACKGROUND_MAX a la vez: si se llega al tope, la tarea se rechaza con un
    evento de error en vez de seguir creando hilos."""
    if not _background_slots.acquire(blocking=False):
        LOGGER.warning("Tarea en segundo plano %s rechazada: hay %s en curso", kind, BACKGROUND_MAX)
        response_queue.put((kind + "_error", None, "Busy: TARS tiene demasiadas tareas a la vez; inténtalo en un momento."))
        return False

    def run():
        try:
            response_queue.put((kind, None, fn(*args)))
        except Exception as exc:
            name = type(exc).__name__
            if "Connection" in name or "Timeout" in name:          # servidor apagado: una línea basta
                LOGGER.warning("Tarea en segundo plano %s sin conexión (%s)", kind, name)
            else:
                LOGGER.exception("Tarea en segundo plano %s falló", kind)
            response_queue.put((kind + "_error", None, f"{name}: {str(exc)[:200]}"))
        finally:
            _background_slots.release()
    threading.Thread(target=run, name=f"tars-{kind}", daemon=True).start()
    return True

# ==================== ESTADOS DEL NÚCLEO ====================
class CoreStateMachine:
    """Única fuente de verdad del estado de TARS. Valida transiciones y las registra.

        idle ──enviar──▶ thinking ──1er fragmento──▶ speaking ──fin de texto y audio──▶ idle
        idle/speaking ──mantener F4──▶ listening ──soltar──▶ thinking (o idle si no se oyó nada)
        cualquiera ──fallo──▶ error ──2.3 s──▶ idle
    Una transición no permitida se registra y deja el núcleo en idle (nunca se queda colgado)."""
    STATES = ("idle", "listening", "thinking", "speaking", "error")
    ALLOWED = {
        "idle": {"listening", "thinking", "speaking", "error"},
        "listening": {"idle", "thinking", "error"},
        "thinking": {"speaking", "idle", "error"},
        "speaking": {"idle", "thinking", "listening", "error"},
        "error": {"idle", "listening", "thinking"},
    }

    def __init__(self, on_change=None):
        self.state = "idle"
        self.on_change = on_change or (lambda old, new: None)
        self.since = time.monotonic()

    def set(self, new, reason=""):
        if new == self.state:
            return True
        if new not in self.STATES or new not in self.ALLOWED[self.state]:
            LOGGER.warning("Transición no válida %s → %s (%s); se vuelve a idle", self.state, new, reason)
            new = "idle"
            if self.state == "idle":
                return False
        old, self.state = self.state, new
        self.since = time.monotonic()
        LOGGER.info("Estado %s → %s%s", old, new, f" ({reason})" if reason else "")
        self.on_change(old, new)
        return True
