# Hoja de ruta de TARS

Principio: **primero estabilidad, después funciones**. Medir antes de optimizar. Una función solo cuenta como hecha cuando tiene prueba automática o una fila marcada en [PRUEBAS_MANUALES.md](PRUEBAS_MANUALES.md).

## Etapa 1 — Cerrar la versión 1.0 con confianza

| Punto | Estado |
|---|---|
| Un único punto de entrada (`tars.py`) que comprueba Python y dependencias; el prototipo de consola con datos fijos ya no existe | ✅ |
| Instalación documentada con dependencias base separadas de voz, micrófono y extras | ✅ |
| Pruebas automáticas: estados, reintentos, cancelación, migración e importación del historial, memoria, luces, cierre de workers, interfaz con Qt real | ✅ 188 pruebas en la 2.0.0 (`tests/`) |
| Pruebas en CI (GitHub Actions, Windows y Linux, Python 3.10–3.12) | ✅ se ejecutan con cada cambio que se sube |
| Clave: protegida con el almacén de Windows; sin él, elección consciente (texto plano o solo esta sesión); el campo nunca se rellena con la guardada | ✅ |
| Límites de privacidad documentados (README → Privacidad) | ✅ |
| Diagnóstico exportable sin claves, URL, modelo, conversaciones, memorias ni capturas | ✅ |
| Matriz manual: medir reposo, chat, voz y juego (`Ctrl+F3`); cada luz real; monitores con escala | ⬜ pendiente en equipos reales |

**Criterio de salida:** instalación reproducible, pruebas pasando en CI, cierre estable y límites de privacidad documentados.

## Etapa 2 — Robustez y mantenimiento

| Punto | Estado |
|---|---|
| Dividir la interfaz en módulos sin cambiar el aspecto | ✅ de 5.700 líneas a 12 módulos; la ventana tiene ~1.000 |
| Límites explícitos: archivos importados, mensajes, conversaciones, cola de peticiones | ✅ |
| Captura de pantalla sin bloquear la interfaz, con vista previa y elección de pantalla o ventana | ✅ |
| Pruebas de desconexión durante el streaming, cancelación repetida y cambio de conversación en vuelo | ✅ |
| Dividir `tars_ajustes.py` (una pestaña por archivo) y `tars_hud.py` (núcleo / controles) | ✅ 1.9.0 |
| Funcionar sin configurar nada: cerebro local (llama.cpp + Qwen3.5) descargado y verificado al primer arranque | ✅ 1.10.0 |
| Luces que dejan de responder a mitad de una orden: tiempo máximo por dispositivo y aviso | ⬜ |

## Etapa 3 — Uso diario

- ✅ Atajo global de voz manos libres (`Ctrl+Alt+T`), que envía tras una pausa.
- ✅ Visión continua de la pantalla: apagada de fábrica, con consentimiento, indicador permanente, pausa inmediata y exclusión de ventanas privadas.
- ✅ Telegram (bot propio, acciones remotas con botones). WhatsApp queda como experimental.
- ✅ Saludo y noticias del día configurables (región, temas, feeds RSS, exclusiones).
- ✅ Acciones en el PC (abrir apps/webs/carpetas, crear archivos, comandos, música, portapapeles) con permisos recordados.
- ✅ Humor, honestidad, perfil, tema y voz configurables desde el chat.
- ✅ Trabajo por su cuenta: puesto, recetas, lectura, calendario, rutinas, equipo, examen y centro de operaciones (2.0.0).
- ✅ Ejecutable para Windows (`build_exe.ps1`), arranque con Windows y una sola instancia. Pendiente: instalador y actualización automática.
- Búsqueda, etiquetas y borrado selectivo en conversaciones y memorias.
- ✅ Estadísticas de partida comparables entre sesiones (solo con lo que TARS mide; sin tocar los juegos). Pendiente: APIs oficiales de cada juego.
- ✅ Centro de privacidad (F7) y modos de actividad.

## Etapa 4 — Experimental

- Nuevos motores de voz detrás de `TTSBackend`, uno cada vez, con pruebas de latencia, memoria y compatibilidad (Piper, XTTS con permiso).
- Más modelos de luces tras validarlos con hardware real; documentar cuáles son experimentales.
- Perfiles y temas nuevos solo cuando haya una necesidad concreta.

## Qué incluye ya la 1.0

**Estados del núcleo.** Una máquina de estados única valida cada transición; una no válida vuelve a `idle`, nunca bloquea el núcleo.

```
idle ──enviar──▶ thinking ──1er fragmento──▶ speaking ──fin de texto y audio──▶ idle
idle/speaking ──mantener F4──▶ listening ──soltar──▶ thinking ──▶ …
cualquiera ──fallo──▶ error ──2.3 s──▶ idle
```

**Conexiones.** Reintentos (1, 2 y 4 s) solo ante errores de red o del servidor y solo antes del primer fragmento; nunca ante 4xx. DETENER por petición (funciona aunque no haya empezado). Solo se guardan respuestas con final confirmado por el servidor.

**Historial.** Varias conversaciones, migración automática del formato anterior, exportar e importar con límites, copia de seguridad si el archivo está dañado.

**Rendimiento.** Núcleo con NumPy y dibujo por lotes, modo juego a 12 FPS, pausa al minimizar, panel F3, medición por modos con `Ctrl+F3`, un solo hilo de telemetría que mide su propio coste.

**Memoria.** Propuestas con permiso, contradicciones detectadas, datos sensibles marcados, secretos nunca guardados, borrado efectivo, reconfirmación a los 90 días.

**Equipo.** Telemetría en cada mensaje; procesos, discos, batería y ventana activa si preguntas; pantalla solo bajo petición y con vista previa.

**Luces.** WiZ, Yeelight, Govee LAN, Hue y Bluetooth (LED LAMP, ELK-BLEDOM, Triones) con detección automática; escenas, órdenes por chat, sincronía que vuelve a tu escena.

## Antes de publicar

- [ ] Copiar `.github/workflows/pruebas.yml` al repositorio (las herramientas remotas no pueden escribir en `.github/`).
- [ ] Borrar de la carpeta las copias antiguas: `voice_engine.py/`, `respaldo_original/` y `nueva_version/`. Están en `.gitignore`, pero contienen datos privados.
- [ ] Comprobar que `config.local.json` **no** está en el repositorio: `git status` no debe listarlo.
- [ ] Buscar restos privados: `git grep -n -i "localhost:"` no debe mostrar tu puerto real.
- [ ] Instalar desde cero en una carpeta limpia siguiendo el README (tabla «Instalación limpia» de PRUEBAS_MANUALES.md).
- [ ] Capturas o GIF de cada tema para el README.
