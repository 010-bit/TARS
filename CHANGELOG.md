# Cambios

## 2.0.0 — de asistente a compañero de trabajo

### Nuevo
- **Puesto** (`~/.tars/puesto.md`): quién eres, qué hace por ti y sus reglas; acompaña a cada mensaje. Entrevista de ocho preguntas por chat («entrevístame») y reglas sueltas («regla: …»). No admite contraseñas y guarda la versión anterior.
- **Recetas** (`~/.tars/recetas/`): procedimientos que se lanzan con `/nombre`, por su nombre en una frase o a criterio del modelo. Pueden marcarse como «solo cuando yo la lance». Tres ejemplos incluidos.
- **Lectura**: TARS lee archivos (texto, código, CSV, .docx, .xlsx), carpetas y webs públicas, busca archivos por nombre y encadena hasta 8 pasos. Todos los resultados de una respuesta vuelven juntos en una sola consulta.
- **Rutinas**: por días y hora o cada cierto tiempo (mínimo 15 min), dichas en lenguaje normal. Ensayo al crearlas, permisos propios de cada rutina, resultado en el chat y por Telegram, registro, y aviso «se me pasó» en vez de hacerlas a destiempo. Esperan mientras juegas y en modo Privacidad.
- **Rutinas con TARS cerrado** (casilla en `F8` → Rutinas, apagada de fábrica): Windows abre TARS minimizado a la hora de cada rutina, también con batería. Si no toca nada, o estás en modo Privacidad, no llega a abrirse. Las de «cada N horas» no cuentan, para que TARS no se reabra todo el día.
- **Calendario** de solo lectura con el enlace privado iCal (Google, Outlook, iCloud), sin iniciar sesión: hasta cuatro, con repeticiones, cambios y zonas horarias. En el chat, en Telegram, en el saludo y en «resumen de la mañana».
- **Equipo**: de dos a cuatro ayudantes en paralelo, solo de lectura (de uno en uno con el cerebro local).
- **Aprender de los errores**: cuaderno de incidencias, examen con examinador aparte que debe citar la respuesta (si la cita no existe, la nota no vale) y aviso solo de lo que antes aprobaba y ahora suspende.
- **Centro de operaciones** (`F8`, botón OPERACIONES u «operaciones»).
- **Telegram** también lee y encadena pasos antes de contestar, y entiende «mis rutinas», «lanza la rutina …», «mis recetas» y «pasa el examen».
- **Plan B con el cerebro local**: si tu servidor no responde (apagado, sin tiempo, clave o cuenta caducada) y tienes el cerebro local descargado, TARS ofrece usarlo y repite la pregunta. Puedes elegir «siempre que pase» o «no preguntes más». Dura hasta «vuelve a mi servidor» o hasta reabrir TARS. Si ya había hecho algún paso del encargo, no lo repite solo.
- **Las claves ya no se pierden solas**: si `config.json` faltaba o estaba dañado, al guardar ajustes TARS borraba también las claves del Administrador de credenciales. Ahora solo se borran si tú lo pides. Y si Telegram estaba vinculado y falta su token, lo dice al abrir.
- **Aviso de «ya lo hice» falso**: si el modelo afirma que hizo algo sin pedir ninguna acción, TARS lo dice y ofrece exigírselo.

### Seguridad
- Cambiar sus propias instrucciones (regla, receta o rutina propuesta por el modelo) se firma siempre, una a una y con el texto completo, aunque tengas todo en «permitir».
- Lo leído cuenta como contenido ajeno durante varios mensajes: después de leer, las acciones delicadas se confirman, y también cualquier dirección o búsqueda que no aparezca tal cual en lo que escribiste o leíste (así una web no puede sacar tus datos en una dirección).
- También se confirman, después de leer algo ajeno, repartir trabajo entre ayudantes y los comandos que consultan otro equipo (`ping`, `nslookup`, rutas `\\servidor`). Por Telegram la precaución dura lo mismo que la conversación recordada.
- Si el modelo se cae a mitad de un encargo, TARS cuenta lo que llegó a hacer y no lo repite solo.
- Bloqueado siempre: los datos de TARS, carpetas de credenciales y archivos de claves. Las webs se comprueban contra la IP real de la conexión, también tras una redirección: nada de tu red local.
- El enlace del calendario se guarda como una clave y, si lo pegas en el chat, no llega al modelo ni al historial. Del calendario solo salen título, hora y lugar. Una repetición malintencionada en una invitación no puede bloquear TARS.
- El Centro de privacidad suma cinco filas: puesto y recetas, archivos, webs, calendario y rutinas.

### Rendimiento (medido en un portátil i5-11400H con la gráfica Intel, 1920×1080, media de los cinco temas)
- **Modo reposo**: sin tocarlo, TARS baja solo a 30 FPS a los 6 segundos, y a 12 si nadie usa el PC en 5 minutos. Vuelve a sus FPS al instante con el ratón, el teclado, la voz o una respuesta. Se puede apagar en ⚙ AJUSTES → RENDIMIENTO.
- **Reflejos en la GPU**: un brillo en un botón hacía repintar la ventana entera unas 20 veces por segundo. Ahora van en una capa propia de la gráfica, con el mismo aspecto. Sin OpenGL todo sigue como antes.
- CPU con la ventana delante, en % de un núcleo: de 115 a 87 mientras lo usas, 44 en reposo y 23 si no hay nadie.

### Mejorado
- La parte fija del prompt va primero y el servidor de modelos puede reutilizarla.
- Los bloques de acción se leen como JSON de verdad: un `]]` o un salto de línea dentro de un archivo ya no los rompe. Una respuesta cortada a medias no ejecuta nada.
- El código con dobles corchetes (`[[1, 2], [3, 4]]`) ya no desaparece de las respuestas.
- El pie ya no dice «ENLACE SEGURO // AES-256», que no era cierto con cualquier servidor: dice si el modelo es LOCAL o REMOTO.
- La cabecera muestra la versión real (antes, un «v9.0» fijo) y no pisa el reloj en la ventana mínima.
- Si TARS está minimizado y lo abres otra vez, vuelve a pantalla completa en vez de a una ventana pequeña.
- Las pruebas corren en paralelo, un proceso por archivo: de 47 s a unos 25 s con más pruebas.

## 1.10.0 — cerebro local: descargar y usar, sin configurar nada

### Nuevo
- **Cerebro local**: TARS puede pensar en tu propio PC, sin cuentas, sin claves y, tras una descarga única, sin internet. La primera vez que lo abres sin servidor configurado, una tarjeta ofrece «Descargar y usar» (o «Prefiero uno en la nube», que abre la Conexión rápida). También en ⚙ AJUSTES → CONEXIÓN → Conexión rápida → «TARS local», o diciendo «descarga el cerebro local».
  - Motor: [llama.cpp](https://github.com/ggml-org/llama.cpp) b13056 (Vulkan, MIT). Modelo: Qwen3.5 4B Q4_K_M (2,7 GB, Apache 2.0); con menos de 7 GB de RAM, Qwen3.5 2B (1,3 GB). Se descargan de sus sitios oficiales y se comprueba la huella SHA-256 de cada archivo; nada se ejecuta si no coincide.
  - La descarga sigue donde iba si se corta o la cancelas («cancela la descarga») y no bloquea TARS: avisa cada 10 %.
  - Usa la gráfica dedicada (NVIDIA, AMD o Intel Arc, por Vulkan) y, si falla o no hay, el procesador. Evita las gráficas integradas (más lentas que el procesador). Medido en un portátil con RTX 3050: arranque en 7–18 s y ~25–37 palabras por segundo; solo procesador, ~8.
  - Escucha solo en `127.0.0.1` (nadie de tu red puede usarlo) y se apaga al cerrar TARS. Si eliges otro servidor en CONEXIÓN, el local se apaga y deja de arrancar.
  - No ve imágenes: «mira mi pantalla», la visión continua y el copiloto necesitan un servidor con visión (p. ej. Gemini en la Conexión rápida).

### Arreglado
- **Los modos de actividad no se guardaban**: al reiniciar TARS se perdían el modo activo, el cambio automático y los modos editados. Ahora se guardan como el resto de ajustes.

## 1.9.0 — privacidad visible, modos, estadísticas y limpieza

### Nuevo
- **Centro de privacidad** (`F7` o «centro de privacidad»): qué sale del PC, a dónde, cuándo y cuándo fue la última vez (registro solo en memoria, sin contenido), con un interruptor por fila y botón de modo Privacidad. Por Telegram, «centro de privacidad» devuelve el mismo resumen en texto.
- **Modos de actividad**: Trabajo, Estudio, Juego, Descanso y Privacidad. Cambian humor, personalidad, voz, animación del núcleo, comentarios espontáneos, copiloto o pantalla, y al salir devuelven exactamente lo que había. Cambio automático (Juego al jugar, Descanso de noche, Privacidad con ventanas privadas), con prioridades y respetando lo que quites a mano. Etiqueta del modo en el HUD, sección en ⚙ AJUSTES → ASISTENTE y órdenes por chat, voz y Telegram. Privacidad = sin ver ni enviar la pantalla (lo elegido).
- **Estadísticas de partidas**: historial comparable (`~/.tars/partidas/historial.jsonl`, con importación de los CSV antiguos), comparación con tu media al terminar cada partida, récords, análisis por juego, resumen por Telegram y página con gráficas («mis estadísticas»). El informe ahora incluye FPS del juego (con PresentMon), uso y temperatura de la GPU.

- **Conexión rápida** (⚙ AJUSTES → CONEXIÓN): Google Gemini (gratis, ve imágenes), Groq (gratis), OpenRouter, LM Studio y Ollama. Rellena la dirección, abre la página donde se saca la clave y, al guardar, pregunta al servicio qué modelos tiene tu cuenta y elige el mejor solo. Para usar TARS sin OmniRoute.

### Arreglado
- **Falsos «modo juego»**: herramientas de captura (Sleekshot, Recortes, ShareX…) y `dwm.exe` activaban el modo juego unos segundos y dejaban decenas de «partidas» de 0 minutos. Ahora la pantalla completa solo cuenta como juego si dura 6 s y no es una de esas apps, y las partidas de menos de 1 minuto no se guardan.
- Si una escena de luces se llama como un modo («modo Noche»), manda la escena.

### Interno
- `tars_ajustes.py` (1.800 líneas) dividido en una pestaña por archivo (`tars_ajustes_*.py`) y `tars_hud.py` (2.240) en núcleo 3D + `tars_hud_controles.py`. Sin cambios de aspecto ni de comportamiento: mismos 92 métodos del diálogo, comprobado automáticamente.
- **Memoria**: nuevo perfil reproducible (`tests/perfil_memoria.py`). Resultado: la memoria propia de TARS es estable (≈600 MB tras 60 mensajes, 40 capturas de vigilancia, 80 de partida, 30 mensajes con imagen y voz; vuelve a la base en reposo) y no carga módulos pesados. Unos 250 MB de memoria privada son del controlador de NVIDIA (TARS.exe usa la gráfica dedicada). Los picos de ~1,2 GB vistos en partidas no se reproducen en la prueba: un vigía nuevo deja en `tars.log` qué estaba pasando si la RAM sube más de 250 MB en un minuto.

## 1.8.1 — auditoría: privacidad, rutas y licencias

### Privacidad
- **La visión continua viene apagada.** También «enviar la pantalla con cada mensaje» y «comentar por su cuenta». Activarla exige aceptar una tarjeta que explica qué se captura, a dónde se envía y cómo pararla. Si la tenías activa de una versión anterior sin haberla aceptado, se apaga y TARS te avisa.
- Control aparte **«Permitir enviar imágenes de la pantalla al modelo»** (CONEXIÓN): apagado, no sale ninguna captura hacia el modelo (ni visión continua, ni copiloto, ni «mira mi pantalla»).
- Ventanas privadas reforzadas: más gestores de contraseñas, banca, 2FA, cripto e inicios de sesión; y ya no basta con que la ventana activa sea inocente: si hay una privada visible en ese monitor, no se captura.

### Seguridad de acciones
- Las rutas se valoran por donde **acaban de verdad**: enlaces simbólicos, uniones de carpetas y `..` resueltos. Una carpeta «normal» que apunta a Windows o a los datos de TARS queda bloqueada, y escribir a través de cualquier enlace pide confirmación siempre.
- Bloqueado escribir en carpetas de credenciales o que se ejecutan solas: `.ssh`, `.aws`, `.gnupg`, `.kube`, perfiles de PowerShell, perfiles de navegador, `.git/hooks`, almacén de credenciales de Windows.
- Bloqueados los nombres que Windows convierte en otra cosa: flujos alternativos (`nota.txt:x.exe`), puntos finales (`script.ps1.`) y dispositivos (`NUL`, `COM1`…). La extensión real decide si algo es ejecutable.

### Distribución
- Nuevo `THIRD_PARTY_NOTICES.md` con las licencias leídas de los paquetes instalados. **PyQt6 es GPLv3**: publicar `TARS.exe` exige cumplirla, migrar a PySide6 o licencia comercial (decisión pendiente).
- `requirements-lock.txt` con las versiones exactas probadas. `tars.spec` localiza sus recursos desde cualquier carpeta y avisa si falta el icono. El flujo de pruebas de GitHub faltaba en la carpeta del proyecto: restaurado (aún sin ejecutar: el repositorio no es público).
- README: tabla de qué sale del PC, a dónde y cuándo; WhatsApp marcado como experimental; Telegram documentado.

## 1.8.1 — tareas en el PC desde Telegram

### Nuevo
- **Pídele cosas al PC desde Telegram** (casilla «Dejar que haga cosas en el PC desde Telegram»). Siguen los mismos permisos que en el PC: las normales que tengas en «permitir» se hacen solas, las de riesgo alto o en «preguntar» te llegan con botones **Sí / No** (caducan a los 10 min y no se repiten si pulsas dos veces) y las bloqueadas por seguridad nunca se hacen. El resultado (y la salida de los comandos) te llega por Telegram. Todo queda en ~/.tars/acciones.log.

## 1.8.0 — Telegram

### Nuevo
- **Hablar con TARS por Telegram** con un bot propio (⚙ AJUSTES → ASISTENTE → TELEGRAM). Se crea en 2 minutos con @BotFather, es gratis y no necesita empresa, túnel ni puertos: TARS pregunta a Telegram si hay mensajes nuevos.
- Vinculación con un código de 6 cifras: el chat que lo envía queda como dueño y TARS solo le responde a él (en privado). Tras 8 códigos fallidos deja de aceptar vinculaciones hasta reiniciar. «Desvincular» genera un código nuevo.
- Igual que WhatsApp: no ejecuta acciones en el PC por ese canal, recuerda las últimas 8 idas y vueltas (solo en memoria) y el token se guarda protegido. Los mensajes que llegan con TARS apagado más de 10 minutos no se contestan tarde.

- **Tareas en el PC desde Telegram** (casilla «Dejar que haga cosas en el PC desde Telegram»): pídele abrir programas, crear archivos, ejecutar comandos… Valen las mismas reglas que en el chat: lo que tienes en «permitir» se hace y te llega el resultado; lo que está en «preguntar» te llega con botones Sí/No (caducan a los 10 minutos); lo de riesgo alto (borrar, cambiar el sistema, descargar) solo se confirma delante del PC; lo bloqueado por seguridad no se hace nunca. Todo queda en `acciones.log`.
- **Capturas por Telegram**: escribe «captura» o «pantallazo» y te manda la foto del monitor que estás usando. Respeta «Permitir que TARS vea la pantalla» y las ventanas que marcaste como privadas.

### Arreglado
- WhatsApp: si Meta no puede entregar un mensaje (cuenta bloqueada, número sin WhatsApp…), TARS ahora lo dice con el motivo en vez de quedarse callado.

## 1.7.0 — WhatsApp (prueba)

### Nuevo
- **Hablar con TARS por WhatsApp** con la API oficial de Meta (⚙ AJUSTES → ASISTENTE → WHATSAPP). Solo responde a tu número, comprueba que cada mensaje lo firmó Meta, no contesta dos veces al mismo mensaje y no ejecuta acciones en el PC por ese canal. Recuerda las últimas 8 idas y vueltas de la charla (solo en memoria). El token y el App secret se guardan protegidos como las demás claves. Si configuras un dominio fijo de ngrok, TARS abre y cierra el túnel solo.
- Límites de WhatsApp: TARS solo puede contestar dentro de las 24 h siguientes a tu último mensaje, y por ahora solo entiende texto. Meta no permite asistentes de IA generales en su API: el número podría ser bloqueado.

## 1.6.0 — bobadas con oficio

### Nuevo
- **Roaster del escritorio**: «roastea mi escritorio» y TARS se burla con cariño de lo que tienes abierto (ventanas, iconos del escritorio, Descargas, RAM). Las apps que excluiste de la visión no salen.
- **Easter eggs y código Konami**: una docena de frases secretas con respuesta local (sin gastar tokens) y ↑ ↑ ↓ ↓ ← → ← → B A en la ventana.
- **Museo de victorias**: cuando el copiloto ve un logro o una victoria guarda esa captura en tu PC con su frase (máx. 300). «abre el museo» crea una galería local y la abre.
- **Funeral de partidas**: si pierdes, un parte solemne y ridículo en el chat con los datos de la partida. El informe final cuenta además muertes, momentos de gloria, victorias y derrotas.
- **Modo Bruce Wayne**: «modo Bruce Wayne» pone un tema nuevo (negro, acero y oro viejo), calla la voz y calma las animaciones; «sal del modo Bruce Wayne» lo deja todo como estaba. El tema también está en el selector.
- **Sala de control** (`F6` o «sala de control»): los doce sistemas de TARS como paneles de una nave, con su estado en vivo. Solo lectura; no muestra el servidor, el modelo ni las claves.
- **Avatar**: un estilo nuevo del núcleo, una cara robótica que parpadea, escucha, piensa, habla con la voz y pone mala cara en los errores. «activa el avatar» / «vuelve al círculo», o ⚙ AJUSTES → APARIENCIA → Núcleo.

### Corregido
- Cambiar de tema por chat («cambia al tema cyberpunk») respondía «Tema led» y no cambiaba nada: ahora cambia de verdad.

## 1.5.0 — estabilidad y seguridad (fases 1 y 2 del plan maestro)

### Estabilidad
- **DETENER corta de verdad**: si el servidor tarda en contestar o se queda callado a mitad de respuesta, la petición se cancela al instante (antes esperaba a que la red respondiera).
- **Cierre sin hilos colgados**: el hilo del chat termina aunque la cola esté llena; los hilos de la voz y del micrófono terminan al cerrar o al cambiar sus ajustes (antes quedaba uno huérfano en cada cambio, reteniendo el modelo en memoria).
- Tareas en segundo plano con tope (12 a la vez), cola del micrófono acotada y un máximo de eventos por fotograma: la interfaz no se queda atrás.

### Seguridad de las acciones
- **Comandos bloqueados**: TARS nunca ejecuta, ni con permiso ni con confirmación, lo que formatea discos, cambia el arranque, borra una unidad o tu carpeta personal, desactiva el antivirus, crea usuarios, viene ofuscado o toca sus propios datos y permisos.
- **Confirmación obligatoria**: lo que borra, modifica, descarga, apaga o instala se pregunta siempre, aunque tengas «sí, siempre» para los comandos. Con «sí, siempre» solo van directos los comandos de pura consulta.
- **Archivos**: no escribe en el arranque de Windows, en carpetas del sistema ni en sus propios datos o programa; sobrescribir, escribir fuera de tus carpetas o crear scripts se confirma. Abrir un programa o script por su ruta también.
- **Instrucciones ajenas**: si la respuesta se generó viendo tu pantalla o leyendo la salida de un comando, lo delicado se confirma aunque esté permitido, y el modelo sabe que ese contenido son datos, no órdenes.
- **Registro**: todas las acciones (pedidas, confirmadas, rechazadas, bloqueadas y su resultado) quedan en `~/.tars/acciones.log`, sin el contenido de los archivos.
- El tiempo máximo de un comando lo fija TARS (5–120 s), no el modelo.

### Privacidad
- **El copiloto pide permiso una vez** antes de enviar capturas de la partida al servidor de modelos, y respeta «Permitir ver la pantalla». El círculo sigue funcionando sin enviar nada.

## 1.4.0 — voz gratis

### Nuevo
- **Voz gratis por defecto (Edge)**: voces neuronales de Microsoft vía edge-tts, sin clave ni límite mensual. Voz Gonzalo (Colombia) y otros 11 acentos en ⚙ AJUSTES → VOZ, con velocidad y tono. Medido en tu PC: primer audio en 1–2 s y ~28 MB de RAM, frente a ~1,2 GB y 67 s del primer arranque de Kokoro.
- Sin internet no carga Kokoro de respaldo: falla rápido (no vuelve a intentarlo durante 30 s), lo dice una vez y TARS sigue con texto.
- La primera frase de cada respuesta se sintetiza sola para que empiece a sonar antes.
- TARS.exe incluye edge-tts: la versión normal (sin Kokoro) ya habla sin clave.
- **Icono nuevo**: un agujero negro con su disco de acreción, calculado con la física real de la luz alrededor de un agujero negro (`assets/generar_icono.py`). Cambia en TARS.exe, la ventana y la barra de tareas.

- **Modelo del copiloto** (⚙ AJUSTES → ASISTENTE → MODO PARTIDA): el copiloto puede usar un modelo distinto del chat. Medido en una partida real: un modelo sin visión necesitaba que el servidor describiera cada captura y tardaba 10-25 s; uno rápido con visión responde en ~3 s.
- **Copiloto con humor**: cuando mueres se burla con cariño (con un consejo corto), celebra bajas, medallas y rachas y te consuela si pierdes; sigue avisando oportunidades. En partida el humor nunca baja del 75 %.
- Con ElevenLabs, si se acaban los créditos del plan gratis o no hay clave, TARS sigue hablando con la voz gratis de Edge (antes: Kokoro, ~1,2 GB de RAM).

### Corregido
- **Copiloto mudo en combate**: con 20 s de límite se cortaban justo las consultas con acción. Ahora espera hasta 45 s, pide al modelo que piense menos, descarta los avisos que llegan con más de 30 s de retraso, dice en la burbuja el motivo real (servidor apagado, modelo lento, límite de uso) y avisa cuando vuelve la conexión.
- **Enlace con OmniRoute**: si el servidor no deja listar modelos con tu clave pero el chat sí funciona, TARS ya no dice «clave rechazada»: lo comprueba con una consulta mínima (que recuerda 30 min para no gastar cuota).
- **Cuenta caducada en el servidor**: cuando OmniRoute responde que la sesión de un proveedor ha caducado (p. ej. «grok-cli … expired — please reconnect»), TARS lo explica así en el chat, en ⚙ AJUSTES → CONEXIÓN y en la burbuja del modo partida, en vez de pedirte revisar la clave; el copiloto espera 2 min antes de volver a intentarlo.

## 1.3.0 — modo partida

### Nuevo
- **Modo partida**: al jugar, TARS se reduce a un círculo flotante encima del juego (no recibe clics, no roba el foco, no sale en capturas) que se coloca solo donde no tapa el HUD y se aparta de la mira. La ventana grande se minimiza y vuelve al cerrar el juego.
- **Copiloto** para Halo Infinite, Cyberpunk 2077 y Minecraft (y genérico para el resto): mira la partida cada ~5 s y avisa de oportunidades y peligros en una frase, con voz y burbuja; como mucho un aviso cada ~10 s, sin repetirse; calla en menús. Minecraft se reconoce aunque se abra desde Prism Launcher (javaw.exe). Ajustes en ⚙ AJUSTES → ASISTENTE → MODO PARTIDA y por chat («desactiva el copiloto»).
- **Informe de partida** medido en tu PC (CPU, RAM, FPS del círculo, captura, respuesta del modelo) en el chat y en `~/.tars/partidas/`.
- **Pruebas reales**: `tests/prueba_partida_real.py` (carga 3D a pantalla completa + TARS) y `tests/prueba_captura_real.py`.

### Rendimiento (medido en tu PC con una carga 3D a ~136 FPS)
- En partida (TARS.exe), TARS pasa de 2,6 % a 1,2 % de CPU y la carga pierde un 3 % de FPS en vez de un 9 %; su 1 % más lento sube de 46,7 a 63,1 FPS.
- Kokoro ya no se carga mientras juegas ni con la voz apagada: cargarlo en plena partida costaba ~1,5 GB de RAM y ráfagas del 40 % de CPU, y hundía el 1 % más lento de 66 a 28 FPS (79 tirones).
- La captura de la partida va en otro hilo con mss (~44 ms incluidos miniatura y JPEG) en lugar de congelar la interfaz 40–100 ms; medido: no baja los FPS de la carga.
- Sin conexión con el modelo, el copiloto espera 15 s, 30 s, 1 min… en lugar de preguntar cada 5 s; los fallos de conexión ya no llenan el registro con trazas.
- Con la ventana minimizada, el manos libres (`Ctrl+Alt+T`) sigue funcionando.
- Sin copiloto ni círculo, el modo partida no captura nada; solo con el círculo, una vez cada 15 s para recolocarlo.

## 1.2.0

### Corregido
- **Acciones**: escribir «sí, siempre» (o «sí», «no», «nunca») en el chat ya responde a la confirmación pendiente; antes el mensaje iba al modelo, este volvía a pedir la acción y salían tarjetas nuevas sin abrir nunca la app. Si el modelo repite la misma acción no sale otra tarjeta, y el modelo sabe qué acciones están pendientes, hechas o rechazadas.
- La línea de estado de la cabecera ya no se monta sobre el indicador del enlace ni el reloj en pantallas estrechas.

### Voz con ElevenLabs
- Nuevo motor por defecto: ElevenLabs, con lista de tus voces, modelo (Flash v2.5, v4 Turbo, Multilingual v2, v3, v4), estabilidad, parecido, estilo y velocidad. Clave protegida como la del servidor. Entonación continua entre frases. Errores claros (créditos, clave, voz, VPN). Respaldo automático con Kokoro.

### Rendimiento (medido en un portátil i5-11400H, 1920×1080 al 125 %)
- Núcleo y fondos con la **GPU (OpenGL)**; el fondo animado se dibuja en una textura a «FPS de la escena».
- Los paneles ya no son hijos del núcleo: repintar el núcleo no repinta los paneles ni el chat.
- Marco de los paneles en dos capas: base en caché y reflejos/escáner baratos encima, solo en el borde.
- Botones, entrada y barras solo se repintan cuando cambian.
- Ascuas del carbono, gotas del simbionte, ventanas y reflejos del cyberpunk en lotes (una llamada en vez de cientos).
- **Gráfica dedicada**: TARS.exe pide a Windows la NVIDIA/AMD en portátiles con dos gráficas.
- Resultado con la gráfica dedicada: Liquid Glass de 18 a ~60 FPS, Carbono de 19 a ~45, Cyberpunk de 18 a ~51, Simbionte de 15 a ~35.

## 1.1.0

### Asistente
- **Visión continua**: TARS ve la pantalla mientras esté activada (botón ◉ VISIÓN, «vigila mi pantalla» / «deja de mirar mi pantalla» o ⚙ AJUSTES → ASISTENTE). Cada mensaje lleva la pantalla actual y comenta por su cuenta si ve algo útil o gracioso, con un límite de frecuencia. No sale en sus propias capturas, se pausa en juegos y con apps privadas o excluidas, y se apaga sola si el modelo no tiene visión.
- **Saludo y noticias del día**: saluda al arrancar según la hora; noticias por RSS (Google Noticias por región y temas, feeds propios, palabras excluidas, número de titulares). «noticias», «noticias de fórmula 1», «salúdame».
- **Acciones en el PC**: abrir apps, webs y carpetas, crear archivos, ejecutar PowerShell, cerrar apps, música, portapapeles, recordatorios y luces. Todo con confirmación (Sí / Sí, siempre / No / Nunca); los permisos se recuerdan y se cambian por chat o en ajustes. Si una acción devuelve datos (p. ej. un comando), TARS los lee y sigue.
- **Órdenes por chat sin gastar tokens**: humor, honestidad, perfil, tema, voz, visión, modo foco y permisos.
- **Manos libres** con `Ctrl+Alt+T` desde cualquier app.
- **Más personalidad**: respuestas más cortas, con opinión y sin muletillas de asistente.

### Interfaz y personalización
- Paneles plegables (clic en el título) que se recuerdan; modo foco con `F1`. Por defecto, estadísticas y ajustes rápidos empiezan plegados.
- ⚙ AJUSTES → APARIENCIA → EFECTOS Y NÚCLEO: velocidad y oscurecido del fondo, partículas, brillo, tamaño del núcleo, opacidad de paneles, enlaces, retícula y cabecera.
- Nueva pestaña ASISTENTE (9 pestañas).
- Quitado el aviso de privacidad del primer inicio y de CONEXIÓN (sigue documentado en el README).
- Los fondos recuperan su vida: la vista cómoda ya no los oscurece ni los calma, y una ventana maximizada ya no activa el modo juego por error.

### Rendimiento
- Paneles en caché, fondo y escena a sus propios FPS, repintado solo de lo que cambia, partículas y halos con sprites, lluvia y niebla de Cyberpunk vectorizadas.
- Temporizador preciso en Windows (antes se quedaba en ~32 FPS), FPS adaptativos y 24 FPS cuando TARS está en segundo plano. Calidad MÁXIMA / EQUILIBRADA / LIGERA.

### Windows
- **TARS.exe** con `build_exe.ps1` (PyInstaller, sin consola, icono, accesos directos). `-Completa` incluye la voz local.
- **Arrancar con Windows** (⚙ AJUSTES → ASISTENTE → INICIO), opcionalmente minimizado. Una sola instancia: abrir TARS otra vez trae la ventana al frente.
- Si TARS no puede arrancar sin consola, lo explica en una ventana y lo guarda en `~/.tars/error.log`.

### Corregido
- Los ajustes nuevos (visión, noticias, saludo, permisos, paneles, inicio minimizado) no se guardaban al cerrar.

## 1.0.0 — candidata

### Etapa 1: cierre de la versión
- **Un solo lanzador**: `python tars.py`. Comprueba Python y dependencias antes de abrir nada y tiene `--consola`, `--voz`, `--diagnostico` y `--version`. El prototipo de consola que había en `tars.py` (con servidor, modelo y clave escritos en el código) ya no existe.
- **Clave**: el campo nunca se rellena con la clave guardada (vacío = conservarla) y hay un botón OLVIDAR CLAVE. Sin `keyring`, TARS pregunta si guardarla en texto plano o solo durante la sesión; nunca la escribe en claro sin permiso.
- **Privacidad visible**: aviso en el primer inicio y resumen «Qué sale de tu equipo» en ⚙ AJUSTES → CONEXIÓN.
- **Pantalla**: la captura ya no congela la interfaz (antes había una pausa con `sleep`). Se enseña una vista previa y se elige pantalla o ventana antes de enviar; también se puede enviar sin imagen o cancelar. Funciona con varios monitores y con escalado de Windows.
- **Importación**: límites de tamaño (5 MB), conversaciones (50 por archivo, 300 en total), mensajes (200) y longitud (20.000 caracteres); errores claros con JSON malformado, no UTF-8, estructuras raras o anidadas; admite copias completas.
- **Diagnóstico exportable** (⚙ AJUSTES → RENDIMIENTO o `--diagnostico`), sin claves, URL, modelo, conversaciones, memorias, capturas ni direcciones de luces.
- **Pruebas automáticas** en `tests/` (46, también con Qt real sin ventanas) y flujo de GitHub Actions para Windows y Linux. Matriz de pruebas manuales en `PRUEBAS_MANUALES.md`.
- **Interfaz dividida** en 12 módulos por responsabilidad (estado, conversación, ajustes, HUD, escenas, dibujo, audio y partes de la ventana) sin cambiar su aspecto.
- Corregido: en Linux y macOS faltaba una función de la detección de juegos (error al activar el modo juego).

### Revisión de fiabilidad
- Respuestas: solo se guardan si el servidor confirma un final normal (`stop` y equivalentes). Si el flujo termina sin motivo, se muestra con un aviso y no pasa al historial.
- Clave: se guarda en el Administrador de credenciales de Windows (`keyring`) y las claves antiguas en texto plano se migran solas. El log oculta la clave, la URL del servidor, los tokens y las capturas.
- Cancelación: cada petición tiene su propio DETENER (funciona aunque aún no haya empezado y nunca afecta a la siguiente). Las propuestas de memoria de otra conversación se descartan. Al cerrar, el chat, la voz, el micrófono, las luces (se liberan las tiras Bluetooth) y la telemetría se detienen en orden.
- Memoria: detecta más datos sensibles (salud, dinero, contacto, dirección, terceros, también en tercera persona). Nunca guarda secretos aunque se apruebe. Las contradicciones («usa Linux» frente a «usa Windows», «sin azúcar» frente a «con azúcar») preguntan cuál vale en vez de sobrescribir. El borrado es efectivo.
- Rendimiento: `Ctrl+F3` graba una medición por modos (reposo, conversación, voz, juego) con resumen y CSV; la telemetría mide su propio coste.

### Corregido (última revisión)
- Luces Bluetooth: la tira volvía a su color de siempre. Ahora se enciende, se espera, el color va al final y se repite; en LED LAMP el brillo se aplica en el color.
- Sincronía con estados: al volver a reposo la luz regresa a la escena que elegiste; si apagaste las luces, TARS no las enciende; los efectos atrasados se descartan.
- El modelo ya recibe en cada mensaje la telemetría real (CPU, RAM, GPU, TARS, juego, FPS, luces y hora) y no vuelve a decir que no está conectado. Si preguntas por el equipo, también le llegan los procesos que más consumen, los discos, la batería y la ventana activa.
- «Mira mi pantalla»: captura bajo petición (TARS se oculta, la imagen no se guarda). Necesita un modelo con visión y se puede desactivar en ⚙ AJUSTES → CONEXIÓN.

### Nuevo
- Máquina de estados del núcleo: reposo, escuchando, pensando, hablando y error.
- Micrófono para pulsar y hablar (F4 o botón MIC), con transcripción local mediante faster-whisper.
- Botón DETENER, reintentos de conexión con espera creciente e indicador de enlace con la latencia.
- Varias conversaciones con nombre; exportar (Markdown/JSON) e importar.
- Perfiles con personalidad y voz propias; perfiles personalizados.
- Interfaz `TTSBackend` para cambiar de motor de voz sin tocar el resto.
- Memoria que pide permiso, con revisión, edición, borrado y reconfirmación cada 90 días.
- Recordatorios de autocuidado configurables (se aplazan durante los juegos).
- Control de luces: WiZ, Yeelight, Govee, Hue y Bluetooth genérico (experimental); escenas y órdenes por chat.
- Modo juego automático, panel de rendimiento (F3) y telemetría de juegos con PresentMon.
- Ajustes en 8 pestañas: apariencia, conexión, voz, memoria, conversaciones, bienestar, luces y rendimiento.

### Mejorado
- Núcleo calculado con NumPy y dibujado por lotes: muchas menos llamadas de dibujo por fotograma.
- Pausa total de la animación al minimizar.
- Un único hilo de telemetría en lugar de varios.
- El historial antiguo migra solo al formato nuevo; si un archivo está dañado, se guarda una copia y TARS arranca igual.

### Privacidad
- El código ya no incluye ninguna URL, modelo ni clave: cada usuario configura los suyos.
- El pie de pantalla ya no muestra la dirección ni el puerto del servidor.
