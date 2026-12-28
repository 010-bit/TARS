# TARS OS

Asistente de escritorio con personalidad, inspirado en el robot TARS. Interfaz HUD cinematográfica en PyQt6, chat en streaming con cualquier servidor compatible con la API de OpenAI (por ejemplo [OmniRoute](https://github.com/diegosouzapw/OmniRoute), LM Studio u Ollama), voz gratis con las voces neuronales de Microsoft Edge (o [ElevenLabs](https://elevenlabs.io), o voz local con [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)) y micrófono para hablarle.

> Proyecto de fans, sin afiliación con los creadores, estudios ni distribuidores de la película *Interstellar*.

## Qué hace

**Conversación**
- Chat en streaming con botón **DETENER**. Reintenta solo si se cae la conexión y nunca guarda respuestas incompletas.
- **Varias conversaciones** con nombre, exportables a Markdown o JSON e importables.
- **Perfiles con personalidad y voz propias**: TARS (calmado y sarcástico), Control (breve y serio), Neural (natural). También puedes crear los tuyos. Humor y honestidad se traducen en instrucciones concretas, y la regla de no inventar datos vale para todos.
- **Se configura hablando**: «humor al 30», «sé más serio», «sé brutalmente honesto», «usa el perfil Control», «cambia al tema cyberpunk», «cállate», «modo foco»… Se resuelve en tu PC, sin gastar tokens.
- **Saluda al arrancar** según la hora y te da las **noticias del día** a tu gusto: región, temas («fórmula 1», «IA»…), tus propios feeds RSS y palabras que no quieres ver. Escribe «noticias» o «noticias de videojuegos» cuando quieras.
- **Hace cosas en tu PC**: abrir cualquier app, web o carpeta, crear archivos (informes, notas, código), ejecutar comandos de PowerShell, cerrar apps, controlar la música, copiar al portapapeles, recordatorios y luces. **Todo pide confirmación** (Sí / Sí, siempre / No / Nunca); lo que permitas o bloquees se recuerda y se cambia desde el chat («puedes abrir apps sin preguntar», «pregúntame antes de ejecutar comandos») o en ⚙ AJUSTES → ASISTENTE.
- **Memoria que pide permiso**: TARS propone qué recordar («¿Quieres que recuerde que prefieres…?») y tú decides. Todo se puede revisar, editar y borrar, y cada 90 días te pregunta si sigue siendo válido.

**Voz**
- **Edge, gratis** (por defecto): voces neuronales de Microsoft (las de «Leer en voz alta» de Edge) a través de [edge-tts](https://github.com/rany2/edge-tts). Sin clave, sin límite mensual y casi sin RAM. Voz recomendada: Gonzalo (Colombia); hay más acentos en ⚙ AJUSTES → VOZ, con velocidad y tono. Necesita internet: si se cae la conexión, TARS solo escribe (no carga nada pesado de respaldo).
- **ElevenLabs**: pega tu clave en ⚙ AJUSTES → VOZ, pulsa CARGAR MIS VOCES y elige voz y modelo (Flash v2.5 es el más rápido y gasta la mitad de créditos). La clave se guarda protegida igual que la del servidor. Si se acaban los créditos o no hay internet, TARS sigue hablando con Kokoro (si está instalado).
- **Voz local con Kokoro**: 28 voces, 3 de ellas en español, sin internet tras la primera descarga. El motor está separado del resto: se puede cambiar por otro sin tocar TARS.
- **Pulsar para hablar** (F4 o botón MIC) o **manos libres** con `Ctrl+Alt+T` desde cualquier app: empieza a escuchar y envía solo tras una pausa. Transcribe en tu PC con faster-whisper y no hay escucha permanente.

**Trabaja contigo (nuevo en la 2.0)**
- **Puesto**: un documento corto con quién eres, qué hace por ti y qué no debe hacer nunca. Lo lee antes de cada mensaje. Escribe «entrevístame» y sale de ocho preguntas, o añade reglas sueltas: «regla: los precios, siempre con IVA».
- **Recetas**: lo que le explicas una vez para no repetirlo. Se lanzan con `/nombre`, diciendo su nombre («dame el resumen de la mañana») o las elige TARS por su descripción. Trae tres de ejemplo y puedes pedirle «crea una receta para…».
- **Lee antes de contestar**: archivos (texto, código, CSV, Word y Excel), carpetas y páginas web, y encadena hasta 8 pasos para terminar un encargo. Nunca abre archivos de claves, tapa las contraseñas que encuentre y no puede leer direcciones de tu red local.
- **Rutinas**: «cada lunes a las 7:30 prepárame…», «cada 2 horas…». Se lanzan solas mientras TARS está abierto y, si marcas la casilla en `F8` → Rutinas, también cerrado: Windows lo abre a la hora. Van con su propio permiso si lo necesitan, y te cuentan el resultado en el chat y por Telegram. Si a su hora el PC estaba apagado, quedan como «se me pasó»: no se hacen a destiempo.
- **Calendario**: pega el enlace privado de Google Calendar, Outlook o iCloud (⚙ AJUSTES → ASISTENTE → CALENDARIO) y pregunta «¿qué tengo hoy?» o «agenda de la semana». Sale también en el saludo y en el resumen de la mañana. Sin iniciar sesión y solo de lectura.
- **Equipo**: reparte un trabajo grande entre dos y cuatro ayudantes a la vez. Solo pueden leer.
- **Aprende de sus errores**: si le corriges, propone apuntarlo en su cuaderno. Cada incidencia se vuelve una pregunta de examen («pasa el examen», o cada domingo), que corrige otra consulta aparte citando su respuesta. A la segunda vez, propone hacerlo regla.
- **Centro de operaciones** (`F8` o botón OPERACIONES): lo que espera tu firma con su texto completo, la línea del día, y puesto, recetas, rutinas, permisos, equipo y examen en un solo sitio.
- **Plan B si tu servidor cae**: si tienes descargado el cerebro local, TARS ofrece usarlo en ese momento y repite tu pregunta. Es temporal: «vuelve a mi servidor», o al reabrir TARS, y todo queda como estaba.
- **No cuela un «ya lo hice»**: si dice que hizo algo y no pidió ninguna acción, TARS te avisa de que en tu PC no ha cambiado nada.

**Núcleo e interfaz**
- **Cinco estados visibles**: reposo, escuchando, pensando, hablando y error, con transiciones validadas. El núcleo nunca se queda colgado.
- **Cuatro temas animados**: Liquid Glass, Carbono Forjado, Cyberpunk (megaciudad de neón) y Simbionte (segunda piel negra viva). Colores, fuentes, tamaño de texto y estilo del núcleo personalizables.
- **Interfaz despejada**: los paneles se pliegan con un clic en su título (▾/▸) y se recuerda cómo los dejaste. `F1` es el modo foco (solo núcleo y chat).
- **Más personalización** en ⚙ AJUSTES → APARIENCIA → EFECTOS Y NÚCLEO: velocidad y oscurecido del fondo, partículas, brillo, tamaño del núcleo, opacidad de los paneles, enlaces, retícula y cabecera.
- **Núcleo 3D interactivo**: se gira con el ratón (con inercia), la rueda acerca y el doble clic lo restablece.

**Tu equipo**
- **TARS sabe cómo está tu PC**: cada mensaje lleva la CPU, RAM, GPU, juego y FPS en vivo. Si preguntas por el equipo, también recibe los procesos que más consumen, los discos, la batería y la ventana activa.
- **Visión continua (apagada de fábrica)**: si la activas (botón **◉ VISIÓN**, «vigila mi pantalla» o ⚙ AJUSTES → ASISTENTE), TARS te explica primero qué envía y a dónde, y solo empieza cuando aceptas. Mientras esté activa verás «◉ VIENDO TU PANTALLA» y se apaga al instante con el mismo botón. Adjuntar la pantalla a cada mensaje y comentar por su cuenta son dos casillas aparte, también apagadas de fábrica. TARS no sale en sus propias capturas, no mira mientras juegas, no mira si hay una ventana privada visible en ese monitor (gestores de contraseñas, banca, 2FA, incógnito, inicios de sesión…) ni las que excluyas, y las capturas nunca se guardan. Necesita un modelo con visión: si el tuyo no la tiene, se apaga sola y te avisa.
- **Modos de actividad**: Trabajo (serio y breve), Estudio (sin voz, poco humor), Juego (con chispa y copiloto), Descanso (tranquilo) y Privacidad (sin ver ni enviar la pantalla). Cada uno cambia humor, personalidad, voz, animación del núcleo y comentarios; al salir todo vuelve EXACTAMENTE a como estaba. Si lo dejas activado, cambia solo: Juego al detectar un juego, Descanso de 23:00 a 06:00 y Privacidad mientras haya una ventana privada visible. Si quitas a mano un modo automático, no vuelve a entrar hasta que cambie la situación. Se editan en ⚙ AJUSTES → ASISTENTE → MODOS DE ACTIVIDAD.
- **Estadísticas de partidas**: al cerrar un juego (más de 1 minuto), el informe se compara con tus partidas anteriores de ese juego (duración, muertes por hora, victorias, FPS del juego con PresentMon, temperatura de la GPU, coste de TARS) y, si tienes Telegram vinculado, te llega el resumen al celular. «mis estadísticas» abre una página con gráficas por juego (`~/.tars/partidas/estadisticas.html`). Las partidas de versiones anteriores se importan solas. Todo con lo que TARS ya mide, sin tocar los juegos.
- **Centro de privacidad** (`F7`): tabla de todo lo que puede salir del PC (modelo, memorias, capturas, voz, Telegram, WhatsApp, noticias), a dónde va, cuándo y **cuándo fue la última vez**, con un interruptor para cada cosa y un botón para el modo Privacidad. Abajo, lo que se queda siempre en tu PC.
- **Telegram**: habla con TARS desde el celular con un bot propio (gratis, sin túnel). Se vincula con un código de 6 cifras y solo responde a tu chat privado. Opcionalmente puede hacer tareas en el PC: lo que tienes en «preguntar» llega con botones Sí/No, lo de riesgo alto solo se confirma delante del PC y lo bloqueado no se hace nunca. «captura» te manda la pantalla (respeta las ventanas privadas).
- **WhatsApp (experimental)**: usa la API oficial de Meta y depende de condiciones ajenas a TARS: cuenta de empresa, método de pago, posible verificación del negocio, y una política de Meta que no permite asistentes de IA generales. En las pruebas reales Meta aceptó los mensajes pero no los entregó («Business Account locked»). No lo des por garantizado.
- **«Mira mi pantalla»** con la visión apagada: captura solo cuando lo pides, sin congelar la interfaz, con vista previa y elección de pantalla o ventana (ENVIAR CAPTURA / ENVIAR SIN IMAGEN / CANCELAR).
- **Modo partida (nuevo)**: al jugar, TARS se reduce a **un círculo flotante** encima del juego: no recibe clics ni teclas (pasan al juego), no roba el foco, no sale en capturas ni directos y **se coloca solo** donde no tapa el HUD (conoce el de Halo Infinite, Cyberpunk 2077 y Minecraft y, además, aprende qué zonas de la pantalla se comportan como HUD) y lejos de la mira. La ventana grande se minimiza y deja de dibujarse.
- **Copiloto de partida**: cada ~5 s mira la pantalla y, si ve una oportunidad o un peligro concreto (escudo roto, munición baja, RAM para hackear, creeper cerca, se hace de noche…), lo dice en una frase con su humor, en voz y en una burbuja junto al círculo. Como mucho un aviso cada ~10 s, sin repetirse; calla en menús y pausas. Pregúntale lo que quieras con `Ctrl+Alt+T` y la respuesta sale también en la burbuja. «desactiva el copiloto» / «activa el copiloto» por chat. Solo mira la pantalla (como OBS o Discord): no lee ni toca el juego, así que no choca con los anti-trampas.
- **Museo de victorias y funeral de partidas**: los logros y victorias que ve el copiloto se guardan como capturas en `~/.tars/museo` («abre el museo» crea la galería); si pierdes, TARS redacta el parte de defunción de la partida.
- **Bobadas**: «roastea mi escritorio», «modo Bruce Wayne», «sala de control» (`F6`), «activa el avatar», una docena de frases secretas y el código Konami.
- **Informe de partida real**: al cerrar el juego, TARS escribe en el chat lo que costó (CPU, RAM, FPS del círculo, captura y respuesta del modelo) y guarda el detalle segundo a segundo en `~/.tars/partidas/`.
- **Modo juego automático**: detecta juegos o pantalla completa (una ventana maximizada no cuenta) y baja la animación de TARS a 12 FPS. Minimizado no consume en pintado. Panel de rendimiento con F3.
- **Fluido**: el núcleo y los fondos se dibujan con la **GPU (OpenGL)** y TARS pide a Windows la **gráfica dedicada** (NVIDIA/AMD) en portátiles con dos. El fondo animado se guarda en una textura a sus propios FPS, los paneles se componen en la GPU y su marco solo repinta los reflejos (no el contenido). **En reposo ahorra CPU**: si no lo tocas unos segundos baja a 30 FPS (gira tan despacio que se ve igual), a 12 si nadie usa el PC en 5 minutos, y vuelve a 60 al instante cuando mueves el ratón, escribes o le hablas. En segundo plano baja a 24 FPS y, si el equipo no llega, ajusta los FPS solo. Calidad MÁXIMA / EQUILIBRADA / LIGERA y GPU en ⚙ AJUSTES → RENDIMIENTO.
- **Telemetría de juegos** (opcional, con PresentMon): FPS, mínimo del 1 % y tirones. Avisa de caídas con la causa probable (CPU, GPU, VRAM o temperatura), sin tocar el juego.
- **Recordatorios de autocuidado** configurables: agua, vista, moverse y hora de dormir, con la personalidad del perfil. Se aplazan mientras juegas.
- **Control de luces**: WiZ, Yeelight, Govee y Philips Hue por red local, y tiras Bluetooth de las apps «LED LAMP», «Lotus Lantern» (ELK-BLEDOM) y «Happy Lighting» (Triones), con detección automática del protocolo. Escenas, órdenes por chat («TARS, activa el modo Noche») y sincronía con los estados del núcleo.

## Requisitos

| | |
|---|---|
| Sistema | Windows 10/11 (probado). Linux y macOS deberían funcionar, salvo el modo juego y la detección de inactividad, que son específicos de Windows. |
| Python | **3.10, 3.11 o 3.12**. Probado de verdad en Windows 11 con Python 3.12 (versiones exactas en `requirements-lock.txt`); 3.10 y 3.11 se prueban en GitHub. Kokoro y faster-whisper no son compatibles con 3.13 todavía. |
| Modelo de chat | Cualquier servidor compatible con OpenAI (`/v1/chat/completions`): OmniRoute, LM Studio, Ollama, etc. |

## Instalación

```powershell
git clone https://github.com/010-bit/TARS.git
cd TARS
python -m venv venv
.\venv\Scripts\activate
python -m pip install -r requirements.txt
python tars.py --version        # comprueba Python y dependencias
```

`requirements.txt` incluye `keyring`, que guarda la clave protegida en el Administrador de credenciales de Windows.

Opcionales (instala solo lo que vayas a usar):

```powershell
python -m pip install -r requirements-voz.txt         # voz local Kokoro (~330 MB la primera vez)
python -m pip install -r requirements-microfono.txt   # hablarle a TARS (faster-whisper)
python -m pip install -r requirements-extras.txt      # GPU NVIDIA y luces Bluetooth
```

## TARS.exe y arranque con Windows

```powershell
.\build_exe.ps1              # crea dist\TARS\TARS.exe y accesos directos en el escritorio y el menú Inicio
.\build_exe.ps1 -Completa    # incluye la voz local Kokoro y el micrófono (PyTorch: varios GB)
.\build_exe.ps1 -Inicio      # además, arranca con Windows
```

- La versión normal no incluye Kokoro ni el micrófono (pesan varios GB); la voz gratis de Edge y ElevenLabs sí funcionan. Para voz local usa `-Completa` o sigue con `python tars.py`.
- **Arrancar con Windows**: ⚙ AJUSTES → ASISTENTE → INICIO (también «iniciar minimizado»). No necesita permisos de administrador.
- **Rutinas con TARS cerrado** (apagado de fábrica): `F8` → Rutinas → «Abrir TARS a la hora de cada rutina». Crea una tarea en el Programador de tareas de Windows («TARS OS rutinas …») que lo abre minimizado, sin saludo ni quitarte el foco, y lo deja abierto. El PC tiene que estar encendido y con tu sesión iniciada: no lo despierta si está suspendido, pero si vuelve dentro del margen (2 horas), la rutina se hace. Las de «cada N horas» solo corren con TARS abierto. Al desmarcar la casilla se borra la tarea; **desmárcala antes de borrar TARS**.
- Solo hay una copia abierta: si TARS ya está en marcha, abrirlo otra vez trae la ventana al frente.
- El .exe no lleva nada privado: tus ajustes, memoria y conversaciones siguen en `~/.tars/`. `config.local.json`, si lo usas, va **junto** a `TARS.exe` (el script lo copia ahí solo en tu PC).
- Si PowerShell no deja ejecutar el script: `powershell -ExecutionPolicy Bypass -File .\build_exe.ps1`.
- `TARS.exe` no tiene consola; para `--consola` o `--diagnostico` usa `python tars.py`.

## Primer arranque

```powershell
python tars.py
```

`tars.py` es el **único lanzador**: comprueba la versión de Python y las dependencias antes de abrir nada y dice qué instalar si falta algo.

TARS no trae ningún servidor configurado. Al abrirlo por primera vez:

- **Lo más fácil: el cerebro local.** Una tarjeta en el chat ofrece **«Descargar y usar»**: TARS baja (una sola vez, ~2,8 GB) el motor [llama.cpp](https://github.com/ggml-org/llama.cpp) y el modelo Qwen3.5 4B (o el 2B si tu PC tiene menos de 7 GB de RAM), comprueba sus huellas SHA-256 y lo arranca. Sin cuentas, sin claves y, después, sin internet; nada de lo que hablas sale del PC. Con gráfica dedicada va rápido (~30 palabras/s en una RTX 3050); solo con el procesador, más despacio (~8). No ve imágenes. Se guarda en `~/.tars/cerebro` (bórrala para quitarlo). También en CONEXIÓN → Conexión rápida → «TARS local» o diciendo «descarga el cerebro local».
- Si prefieres tu propio servidor, se abre **⚙ AJUSTES → CONEXIÓN**: escribe la URL de tu servidor (por ejemplo `http://localhost:PUERTO/v1`), el modelo y la clave si la pide. El indicador de la cabecera se pone verde cuando conecta. Lo que sale de tu equipo está en la sección [Privacidad](#privacidad).
- **¿No tienes servidor?** Usa **Conexión rápida** en esa misma pestaña: Google Gemini o Groq (gratis, con tu propia clave y límites de uso), OpenRouter, o LM Studio / Ollama en tu PC (sin clave ni internet). TARS rellena la dirección, abre la página de la clave y elige el modelo solo al guardar.

La clave se guarda protegida si `keyring` está instalado. Si no lo está, TARS te pregunta: **texto plano** (en `~/.tars/config.json`) o **solo esta sesión** (no se escribe en ningún sitio). Lo puedes cambiar en «Guardar la clave». El campo de la clave nunca se rellena con la guardada: déjalo vacío para conservarla.

Otras formas de configurarlo, de mayor a menor prioridad:

1. Variables de entorno: `TARS_BASE_URL`, `TARS_MODEL`, `TARS_API_KEY`.
2. ⚙ AJUSTES (se guarda en `~/.tars/config.json`).
3. Un archivo `config.local.json` junto a TARS, con `base_url`, `model` y `api_key`. Git lo ignora, así que nunca se sube.

## Uso

```powershell
python tars.py                    # interfaz completa
python tars.py --consola          # chat en la terminal (mismo cerebro y ajustes)
python tars.py --voz "texto"      # prueba rápida de la voz
python tars.py --diagnostico      # informe para reportar fallos (sin claves ni chats)
```

| Acción | Cómo |
|---|---|
| Enviar / detener | `Enter` o **ENVIAR** · **DETENER** mientras responde |
| Hablar | Mantener `F4` o el botón **MIC** |
| Hablar sin tocar TARS (manos libres) | `Ctrl+Alt+T` desde cualquier app |
| Ajustes | **⚙ AJUSTES** o `Ctrl+,` |
| Plegar / desplegar un panel | Clic en su título |
| Modo foco (solo núcleo y chat) | `F1` o «modo foco» |
| Ver la pantalla siempre / dejar de verla | **◉ VISIÓN** o «vigila mi pantalla» / «deja de mirar mi pantalla» |
| Humor, honestidad, perfil, tema, voz | Por chat: «humor al 30», «sé brutalmente honesto», «usa el perfil Control», «tema cyberpunk», «cállate» |
| Noticias / saludo | «noticias», «noticias de fórmula 1», «salúdame» |
| Permisos de acciones | «puedes abrir apps sin preguntar», «nunca ejecutes comandos», «pregúntame antes de cerrar apps» |
| Vista cómoda / cine | **VISTA** o `F2` |
| Panel de rendimiento | `F3` |
| Medir rendimiento por modos (reposo, conversación, voz, juego) | `Ctrl+F3` para empezar y para terminar |
| Girar / zoom / restablecer el núcleo | Arrastrar / rueda / doble clic |
| Humor y honestidad | Clic, arrastre, rueda o flechas sobre las barras |
| Luces | «TARS, activa el modo Noche», «apaga las luces» (si una escena se llama como un modo, manda la escena) |
| Modos de actividad | «modo estudio», «modo trabajo», «modo descanso», «modo privado», «sal del modo», «qué modos hay» (también por Telegram) |
| Centro de privacidad | `F7` o «centro de privacidad» |
| Centro de operaciones | `F8`, botón **OPERACIONES** u «operaciones» |
| Puesto | «entrevístame», «tu puesto», «regla: …» |
| Recetas | `/nombre`, `/` para verlas, «crea una receta para…» |
| Calendario | «¿qué tengo hoy?», «¿qué tengo mañana?», «agenda de la semana» |
| Rutinas | «cada viernes a las 18:00 …», «mis rutinas», «lanza / pausa / borra la rutina …», «detén la rutina» |
| Cambiar de cerebro | «usa el cerebro local», «vuelve a mi servidor» |
| Errores y examen | «apunta una incidencia: …», «mis incidencias», «pasa el examen» |
| Estadísticas de partidas | «mis estadísticas» (resumen + página con gráficas) |
| Salir | `Esc` |

## Privacidad

TARS guarda sus datos en tu equipo, pero **no todo se queda en él**: para funcionar envía cosas a los servicios que tú configuras. Esto es lo que sale del PC y cuándo:

| Qué sale | A dónde | Cuándo | Cómo se apaga |
|---|---|---|---|
| Tu mensaje, los últimos 6 intercambios, hasta 5 memorias relevantes y un resumen del estado del PC | Tu servidor de modelos (el que pongas en CONEXIÓN; puede ser local o remoto, y ese servidor puede reenviarlo a un proveedor) | En cada mensaje | Con el **cerebro local** no sale nada: el modelo corre en tu PC. |
| La descarga del cerebro local (motor y modelo) | GitHub (llama.cpp) y Hugging Face (modelo) | Una sola vez, si aceptas «Descargar y usar» | No aceptarlo |
| Capturas de pantalla | Tu servidor de modelos | Solo si pides «mira mi pantalla» (se te enseña antes), con la visión continua activada, o con el copiloto de partida aceptado | CONEXIÓN → «Permitir que TARS vea la pantalla» / «Permitir enviar imágenes al modelo»; botón VISIÓN |
| El texto de cada respuesta hablada | Microsoft (voz Edge) o ElevenLabs | Cuando TARS habla con esos motores | Voz Kokoro (local) o voz apagada |
| Tus mensajes de Telegram/WhatsApp, las respuestas de TARS y las capturas que pidas por ahí | Telegram o Meta | Solo si activas esa integración | ASISTENTE → Telegram / WhatsApp |
| Peticiones de titulares | Google Noticias y los RSS que añadas | Al saludar o pedir noticias | ASISTENTE → Noticias |
| Tu puesto y los títulos de tus recetas | Tu servidor de modelos | En cada mensaje | Vaciar el puesto o borrar recetas (`F8`) |
| El texto de los archivos y carpetas que lea para ti (con las claves tapadas) | Tu servidor de modelos | Cuando un encargo lo necesita; de fábrica pregunta antes | `F7` o `F8` → Permisos |
| La dirección de cada web que lea | Esa web; su texto va a tu servidor de modelos | Cuando un encargo lo necesita; de fábrica pregunta antes | `F7` o `F8` → Permisos |
| Título, hora y lugar de tus eventos (nunca la descripción ni los invitados) | Tu servidor de modelos | Solo si conectas tu calendario: al preguntar, en el saludo y en las rutinas que lo usen | `F7`, o ASISTENTE → CALENDARIO → Desconectar |
| Los encargos de tus rutinas y lo que lean | Tu servidor de modelos | A su hora, con TARS abierto (o cerrado, si marcaste que Windows lo abra) | `F8` → Rutinas → Pausar |
| Lo que hagan los comandos o webs que TARS abra por orden tuya | Donde vayan | Al confirmar la acción | Permisos de acciones |

Tu voz (micrófono) se transcribe en local con faster-whisper; el audio no sale del PC. TARS no tiene telemetría propia ni envía nada a su autor.

En tu equipo, en `~/.tars/`, queda:

| Archivo | Contenido |
|---|---|
| `conversation.json` | Conversaciones (máx. 200 mensajes cada una). |
| `memoria.json` | Solo lo que aprobaste guardar. |
| `puesto.md`, `recetas/` | Tu puesto y tus recetas, en texto que puedes editar. Se guarda la versión anterior de cada uno. |
| `rutinas.json`, `rutinas-registro.jsonl` | Tus rutinas y lo que contestó cada una (el registro se renueva al llegar a 1 MB). |
| `aprendizaje.json` | Cuaderno de incidencias y preguntas de examen con sus notas. |
| `noticias.json` | Últimos titulares descargados (caché de 30 minutos). |
| `error.log` | Solo si TARS no pudo arrancar (sin claves ni conversaciones). |
| `config.json` | Ajustes. La clave del servidor **no** va aquí: se guarda en el Administrador de credenciales de Windows (paquete `keyring`). Sin `keyring`, solo se escribe en texto plano si tú lo eliges. |
| `acciones.log` | Registro de cada acción que TARS pidió hacer en el PC: qué, cuándo, si la confirmaste, la rechazaste o se bloqueó, y cómo acabó. No guarda el contenido de los archivos ni del portapapeles. |
| `museo/` | Capturas de tus mejores momentos de juego (máx. 300) y su galería. Solo en tu PC; se desactiva en ⚙ AJUSTES → ASISTENTE → MODO PARTIDA. |
| `partidas/*.csv` | Informe de cada partida (consumo de TARS, tiempos del copiloto). Las capturas no se guardan. |
| `rendimiento-*.csv` | Mediciones que grabes con `Ctrl+F3`. |
| `diagnostico-*.txt` | Informes de ⚙ AJUSTES → RENDIMIENTO → EXPORTAR DIAGNÓSTICO o `python tars.py --diagnostico`. Llevan versiones, hardware y funciones activas; nunca la clave, la dirección del servidor, el modelo, conversaciones, memorias, capturas ni direcciones de tus luces. |
| `tars.log` | Registro técnico (tiempos, errores). Nunca incluye la clave, la URL del servidor, tokens ni capturas; los avisos de diagnóstico pueden citar un fragmento corto de una respuesta. |

- **Voz**: con Edge, el texto de cada respuesta hablada se envía al servicio de voz de Microsoft para convertirlo en audio (sin cuenta ni clave). Con ElevenLabs, se envía a ElevenLabs para convertirlo en audio (gasta créditos de tu plan). Kokoro y el micrófono (faster-whisper) son 100 % locales.
- `config.local.json` (opcional, junto a TARS) sí guarda la clave en texto plano: es para desarrollo y git lo ignora.
- Las memorias nunca guardan contraseñas, claves, números de tarjeta, IBAN ni de documentos, aunque lo apruebes. Borrar una memoria la elimina del archivo; «Borrar todo» elimina también la lista «nunca preguntar» y las copias antiguas.
- Al modelo solo se envían los últimos 6 intercambios, como mucho 5 memorias relevantes y un resumen del estado del PC (uso de CPU/RAM/GPU y, si preguntas por el equipo, nombres de procesos y título de la ventana activa).
- **Pantalla**: la visión continua viene apagada y exige aceptar una tarjeta que explica qué se envía. Activada, TARS captura cada pocos segundos pero solo envía la imagen al modelo si marcaste «enviar la pantalla con cada mensaje» o «comentar por su cuenta» (nunca se guarda en disco). No se captura durante los juegos, ni si hay una ventana privada o excluida visible en ese monitor. Con la visión apagada, solo se captura cuando la pides y se te enseña antes. «Permitir enviar imágenes al modelo» apaga de golpe todo envío de capturas.
- **Telegram**: el token del bot se guarda protegido. Solo se atiende a tu chat privado, vinculado con un código de un solo uso (8 intentos fallidos cierran la vinculación). Las acciones remotas están apagadas de fábrica; activadas, siguen las mismas reglas que en el PC y las de riesgo alto solo se confirman delante del equipo. Los mensajes viajan cifrados hasta Telegram (HTTPS), pero Telegram puede leerlos: no es cifrado de extremo a extremo.
- **Noticias**: se descargan de Google Noticias y de los feeds RSS que añadas, sin cuenta ni clave; los titulares se guardan 30 minutos en `~/.tars/noticias.json`.
- **Acciones en el PC**: nada se ejecuta sin tu confirmación salvo lo que hayas marcado como «permitir», y aun así TARS (no el modelo) valora el riesgo de cada acción antes de ejecutarla. **Bloqueado siempre**: formatear discos, cambiar el arranque, borrar una unidad o tu carpeta personal, desactivar el antivirus, crear usuarios, comandos ofuscados y cualquier cosa que toque los datos, los permisos o el programa de TARS. **Confirmación siempre** (aunque esté en «permitir»): borrar, modificar, descargar, instalar, apagar, sobrescribir archivos, escribir fuera de tus carpetas, crear scripts y abrir programas por su ruta. Con «permitir» solo van directos los comandos de pura consulta. Si la respuesta se generó viendo tu pantalla o la salida de un comando, lo delicado se vuelve a confirmar: lo que TARS lee ahí son datos, no órdenes. Los archivos que crea van a `Documentos\TARS` y no sobrescriben otros. Los procesos del sistema (explorer, winlogon…) no se pueden cerrar. Todo queda en `acciones.log`.
- **Copiloto de partida**: la primera vez pregunta antes de enviar capturas del juego a tu servidor de modelos, y deja de enviarlas si desactivas «Permitir ver la pantalla». El círculo solo mira en local para colocarse y funciona sin ese permiso.
- Importar conversaciones tiene límites: 5 MB por archivo, 50 conversaciones por archivo, 200 mensajes por conversación y 20.000 caracteres por mensaje. Un archivo malformado da un error claro y no cambia nada.
- La interfaz nunca muestra la dirección ni el puerto de tu servidor: el pie dice solo LOCAL o REMOTO.

## Estructura

```
tars.py                       Lanzador: comprueba el entorno; --consola, --voz, --diagnostico, --inicio, --rutinas, --datos
tars.spec, build_exe.ps1      Empaquetado como TARS.exe (PyInstaller)
assets/tars.ico               Icono (agujero negro); se regenera con python assets/generar_icono.py --salida assets/tars.ico
tars_interface.py             Ventana principal: chat, eventos, bucle de animación

  Interfaz, por responsabilidades
  tars_estado.py              Estado compartido: ajustes, historial, memoria, tema, cola de eventos
  tars_conversacion.py        Consulta al modelo, worker con DETENER por petición, estados del núcleo
  tars_ajustes.py             Diálogos: ajustes (9 pestañas) y compartir pantalla
  tars_hud.py                 Paneles, barras, botones y núcleo 3D
  tars_escenas.py             Fondos y escenas animadas de cada tema
  tars_pintura.py             Utilidades de dibujo y material «segunda piel»
  tars_reproductor.py         Audio de la voz
  tars_ventana_voz.py         Voz y micrófono de la ventana
  tars_ventana_dispositivos.py  Rendimiento, modo juego, pantalla, luces, recordatorios
  tars_ventana_ajustes.py     Tema, apariencia, conexión y clave
  tars_ventana_tarjetas.py    Tarjetas de memoria, recordatorios y acciones
  tars_ventana_asistente.py   Visión continua, saludo, noticias, acciones, manos libres, inicio
  tars_ventana_operaciones.py Puesto, recetas, rutinas, equipo y examen en el chat y en Telegram
  tars_operaciones.py         Centro de operaciones (F8)
  tars_ventana_juego.py       Modo partida: círculo, copiloto, informe
  tars_overlay.py             El círculo flotante (siempre encima, transparente al ratón)

  Núcleo (sin interfaz)
  tars_cerebro.py             Configuración, personalidad, conversaciones, consulta con reintentos
  tars_voz.py                 Motores de voz (TTSBackend: Edge / ElevenLabs / Kokoro / OmniRoute), cola, micrófono
  tars_memoria.py             Memoria con permiso: propuestas, contradicciones, caducidad
  tars_sistema.py             Telemetría, modo juego, PresentMon, autocuidado, diagnóstico
  tars_luces.py               Luces: WiZ, Yeelight, Govee, Hue, BLE; escenas y órdenes por chat
  tars_comandos.py            Órdenes de configuración por chat (humor, honestidad, perfil, tema…)
  tars_noticias.py            Noticias por RSS/Atom y saludo
  tars_acciones.py            Acciones en el PC con permisos (abrir, crear archivos, comandos…)
  tars_lectura.py             Lectura segura de archivos, carpetas y webs (solo lectura)
  tars_agente.py              Encargos de varios pasos sin nadie delante: rutinas, ayudantes y Telegram
  tars_puesto.py              El puesto: documento, reglas y entrevista
  tars_recetas.py             Recetas: guardar, elegir y abrir
  tars_calendario.py          Calendario de solo lectura (enlace iCal), repeticiones y zonas horarias
  tars_rutinas.py             Rutinas: entender horarios, cuándo toca y registro
  tars_aprendizaje.py         Cuaderno de incidencias y examen
  tars_bobadas.py             Easter eggs, Konami, roaster, museo de victorias y funeral de partidas
  tars_sala.py                Sala de control (F6): los sistemas de TARS en vivo
  tars_privacidad.py          Centro de privacidad (F7): qué sale del PC, a dónde, cuándo y sus interruptores
  tars_salidas.py             Registro en memoria de cuándo salió algo del PC (sin contenido)
  tars_modos.py               Modos de actividad (Trabajo, Estudio, Juego, Descanso, Privacidad) y su cambio automático
  tars_ventana_modos.py       Aplicar y deshacer modos en la ventana y la etiqueta del HUD
  tars_cerebro_local.py       Cerebro local: descarga verificada de llama.cpp + Qwen3.5 y servidor en 127.0.0.1
  tars_ventana_cerebro_local.py  Tarjeta de primera vez, progreso de descarga, arranque y apagado
  tars_proveedores.py         Conexión rápida: Gemini, Groq, OpenRouter, LM Studio y Ollama listos para usar
  tars_estadisticas.py        Historial de partidas comparable, análisis por juego y página con gráficas
  tars_ajustes_*.py           Una pestaña de ⚙ AJUSTES por archivo (antes todo estaba en tars_ajustes.py)
  tars_hud_controles.py       Paneles, barras y botones del HUD (el núcleo 3D sigue en tars_hud.py)
  tars_whatsapp.py            WhatsApp (experimental; API oficial de Meta): servidor local con firma, solo tu número
  tars_telegram.py            Telegram: bot propio, vinculación con código, botones de confirmación, capturas
  tars_inicio.py              Arrancar con Windows y abrir TARS a la hora de una rutina
  tars_juegos.py              Perfiles de juego, avisos, sitio inteligente del círculo e informe
  tars_captura.py             Captura de la partida en un hilo (mss), sin congelar TARS ni el juego

tests/                        Pruebas automáticas (python tests/run_tests.py)
```

## Pruebas

```powershell
python tests\run_tests.py            # todas (no necesita pytest)
python tests\run_tests.py memoria    # solo un grupo
python -m pytest tests               # también vale, si tienes pytest
```

Las pruebas no tocan tus datos, tu servidor, tu clave ni tus luces: usan una carpeta temporal, un servidor de modelos falso, un almacén de claves en memoria y tiras Bluetooth simuladas. La interfaz se prueba con Qt real sin abrir ventanas. En GitHub, `.github/workflows/pruebas.yml` las ejecuta en Windows y Linux con Python 3.10, 3.11 y 3.12 con cada cambio que se sube.

Lo que no se puede automatizar (luces reales, micrófono, juegos, monitores) está en [PRUEBAS_MANUALES.md](PRUEBAS_MANUALES.md).

**Pruebas reales de rendimiento** (en tu PC, con pantalla y GPU de verdad):

```powershell
python tests\prueba_partida_real.py      # carga 3D a pantalla completa sola, con TARS en modo partida y como antes
python tests\prueba_captura_real.py      # cuánto molesta cada forma de capturar la pantalla
python tests\perfil_render.py 1536 864 --pantalla --ritmo   # FPS de la ventana grande
```

Medido en un MSI GF63 (i5-11400H, RTX 3050, 1080p al 125 %) con una carga 3D a ~131 FPS:

| | FPS de la carga | 1 % más lento | CPU de TARS | RAM de TARS |
|---|---|---|---|---|
| Sin TARS | 136,0 | 77,8 | — | — |
| TARS.exe en modo partida (círculo + copiloto) | 131,6 (−3 %) | 63,1 | 1,2 % | 430 MB |
| TARS.exe como antes (ventana detrás) | 123,3 (−9 %) | 46,7 | 2,6 % | 426 MB |
| Modo partida antes de los arreglos (cargaba Kokoro en plena partida) | 130,4 | 28,0 (79 tirones) | 6,6 % | 1.953 MB |

Voz, medida en el mismo PC con el reproductor de TARS (misma frase de ~155 caracteres):

| Motor | Primer audio | RAM que añade | Coste |
|---|---|---|---|
| Edge (Gonzalo) | 1,0–2,2 s | ~28 MB | gratis, necesita internet |
| Kokoro (em_alex), arranque en frío | 66,8 s | ~1.216 MB | gratis, local |


La captura de la partida tarda 32–50 ms en un hilo aparte (no congela TARS) y, medida a una por segundo, no cambia los FPS de la carga.

## Solución de problemas

- **Indicador rojo o «sin enlace»**: revisa URL, modelo y clave en ⚙ AJUSTES → CONEXIÓN y que tu servidor esté en marcha.
- **HTTP 401**: TARS distingue dos casos. Si dice que *la clave fue rechazada*, la clave es incorrecta (puedes listar claves alternativas en `config.local.json`, `"api_key_candidates": [...]`, y TARS las probará). Si dice que *una cuenta ha caducado dentro del servidor* (p. ej. «grok-cli»), tu clave está bien: vuelve a conectar esa cuenta en el panel de OmniRoute.
- **OmniRoute abre el navegador (y gasta RAM)**: el servidor no necesita el navegador; solo abre su panel al arrancar. Arráncalo con `omniroute --no-open` (o `omniroute autostart enable` para que arranque solo con Windows, sin abrir nada). El navegador solo hace falta un momento para reconectar una cuenta caducada.
- **Los cambios no aparecen**: si tenías los `.py` abiertos en un editor, guardar una pestaña vieja sobrescribe la versión nueva. Cierra esas pestañas sin guardar.
- **«Kokoro no está instalado»**: `python -m pip install -r requirements-voz.txt` y reinicia TARS. Si menciona `espeak`: `python -m pip install espeakng-loader phonemizer-fork`.
- **Micrófono**: `python -m pip install -r requirements-microfono.txt`; actívalo en ⚙ AJUSTES → VOZ.
- **La luz cambia y vuelve a su color**: actualiza a esta versión; si persiste, desactiva «sincronía con estados» en ⚙ AJUSTES → LUCES para ver si es el efecto de «hablando».
- **Algo falla y quieres reportarlo**: ⚙ AJUSTES → RENDIMIENTO → EXPORTAR DIAGNÓSTICO (o `python tars.py --diagnostico`). Revisa el archivo antes de compartirlo.
- **«Este modelo no acepta imágenes»**: tu modelo no tiene visión; elige uno que la tenga para la visión continua o «mira mi pantalla» y escribe «vigila mi pantalla». La CPU, RAM y demás funcionan con cualquier modelo.
- **Tira Bluetooth no responde**: cierra la app del móvil (estas tiras solo aceptan una conexión a la vez) y usa ⚙ AJUSTES → LUCES → BUSCAR. Instala `bleak` con `requirements-extras.txt`.
- **TARS.exe no abre**: mira `~/.tars/error.log`. Si falta la voz local, es la versión normal: usa `.\build_exe.ps1 -Completa`.
- **TARS comenta demasiado (o nada)**: ⚙ AJUSTES → ASISTENTE → «Como mucho un comentario cada…», o desactiva «Comentar por su cuenta».
- **La voz gratis (Edge) no habla**: comprueba la conexión a internet; si el mensaje dice que Microsoft rechazó la conexión, actualiza: `python -m pip install -U edge-tts` (y vuelve a generar TARS.exe).
- **ElevenLabs no habla**: revisa la clave en ⚙ AJUSTES → VOZ (necesita permiso de «Text to Speech»). Los mensajes dicen si faltan créditos, si la voz no existe o si el plan gratuito está bloqueado por usar VPN.
- **TARS pide permiso y no hace la acción**: pulsa una opción de la tarjeta o escribe «sí», «sí, siempre», «no» o «nunca».
- **El círculo no aparece en el juego**: pon el juego en «pantalla completa sin bordes» o «ventana sin bordes» (en pantalla completa exclusiva Windows no deja dibujar encima). Halo Infinite: Vídeo → Modo de ventana → Sin bordes. Cyberpunk 2077: Gráficos → Modo de ventana → Pantalla completa sin bordes. Minecraft: déjalo en ventana maximizada (F11 sale de pantalla completa).
- **El copiloto no dice nada**: necesita el servidor de modelos encendido y un modelo con visión. Si no llega al servidor, lo dice en la burbuja y espera (15 s, 30 s, 1 min…) en vez de insistir.
- **Va lento**: comprueba en ⚙ AJUSTES → RENDIMIENTO que «Dibujar con la GPU» esté activado y qué gráfica usa (se ve en la nota). En portátiles, activa «Usar la tarjeta gráfica dedicada» y vuelve a abrir TARS. Pulsa `F3` para ver qué capa consume, o `Ctrl+F3` para grabar una medición comparando reposo, conversación, voz y juego (resumen en el chat y CSV en `~/.tars/`). También puedes elegir calidad LIGERA en ⚙ AJUSTES → RENDIMIENTO o plegar los paneles.
- **FPS de juegos**: descarga [PresentMon](https://github.com/GameTechDev/PresentMon), indica su ruta en ⚙ AJUSTES → RENDIMIENTO y ejecuta TARS como administrador.

## Hoja de ruta

Ver [ROADMAP.md](ROADMAP.md) y [CHANGELOG.md](CHANGELOG.md).

## Créditos

- Voz: [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0; usa el servicio de voz en línea de Microsoft Edge), [ElevenLabs](https://elevenlabs.io) (servicio de pago/gratuito con tu propia cuenta) y [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) de hexgrad (Apache 2.0). Reconocimiento de voz: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT). Los modelos no se distribuyen con este repositorio; se descargan en la primera ejecución.
- FPS de juegos: [PresentMon](https://github.com/GameTechDev/PresentMon) de Intel (MIT), opcional y no incluido.

## Licencia

El código de TARS está bajo [MIT](LICENSE). La interfaz usa PyQt6, que es **GPLv3**, así que el `TARS.exe` publicado (que incluye PyQt6) se distribuye bajo la [GPLv3](LICENSE-GPL3.txt): su código fuente completo es este repositorio. Detalle y licencias de todas las dependencias en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
