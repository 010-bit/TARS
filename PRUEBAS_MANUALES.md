# Pruebas manuales

Lo que las pruebas automáticas no pueden comprobar porque depende de tu hardware. Copia la tabla en un *issue* o en una nota, marca cada fila y adjunta el diagnóstico (`python tars.py --diagnostico`), que ya incluye las versiones de Windows, Python, paquetes, CPU y GPU sin datos privados.

## Equipo

| Dato | Valor |
|---|---|
| Fecha | |
| Windows (versión y compilación) | |
| Python | |
| GPU y driver | |
| Monitores (resolución y escala) | |
| Luces probadas (marca, modelo, app) | |
| Micrófono | |

## Instalación limpia

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Carpeta nueva, `python -m venv venv`, `pip install -r requirements.txt` | Sin errores | |
| 2 | `python tars.py --version` | Muestra la versión | |
| 3 | Desinstala un paquete (p. ej. `pip uninstall numpy`) y ejecuta `python tars.py` | Explica qué falta y cómo instalarlo; no abre una ventana rota | |
| 4 | `python tests\run_tests.py` | 0 fallidas | |
| 5 | Primer arranque sin `config.local.json` | Se abre CONEXIÓN y aparece el aviso de privacidad | |

## Clave y privacidad

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Con `keyring`: guarda una clave y abre `~/.tars/config.json` | `"api_key": ""` y `"api_key_store": "keyring"` | |
| 2 | Administrador de credenciales de Windows → Credenciales genéricas | Aparece «TARS OS» | |
| 3 | Sin `keyring` (`pip uninstall keyring`): guarda una clave | Pregunta texto plano o solo esta sesión | |
| 4 | Reabre ⚙ AJUSTES → CONEXIÓN | El campo de la clave está vacío y dice «guardada» | |
| 5 | OLVIDAR CLAVE | Desaparece también del almacén protegido | |
| 6 | Revisa `~/.tars/tars.log` tras una conversación | Ni la clave, ni la URL, ni el modelo | |

## Rendimiento (`Ctrl+F3`)

Graba unos 30 s de cada modo y pega el resumen que aparece en el chat.

| Modo | CPU TARS media / máx. | RAM TARS | FPS animación | Telemetría ms CPU/s | OK |
|---|---|---|---|---|---|
| Reposo | | | | | |
| Conversación | | | | | |
| Voz (Kokoro hablando) | | | | | |
| Juego (pantalla completa) | | | | | |
| Juego + voz | | | | | |

Criterio orientativo: en modo juego TARS no debería pasar del 2–3 % de CPU ni bajar los FPS del juego de forma apreciable.

## Pantalla

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | «mira mi pantalla» | La interfaz no se congela; aparece la vista previa sin TARS en ella | |
| 2 | Cambiar a la otra pantalla en la lista | La vista previa cambia al otro monitor | |
| 3 | «analiza esta ventana» | La primera opción es la ventana que estaba debajo de TARS, bien recortada | |
| 4 | CANCELAR | No se envía nada | |
| 5 | Con escala de Windows al 125 % / 150 % | El recorte de ventana coincide con la ventana | |
| 6 | Modelo sin visión | Mensaje claro, sin error raro | |

## Luces (una fila por luz real)

| Luz | Encender/apagar | Color de escena se mantiene | Brillo | Sincronía (vuelve a tu escena) | Cierre libera la tira | OK |
|---|---|---|---|---|---|---|
| | | | | | | |

## Voz y micrófono

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Prueba de voz en ⚙ AJUSTES → VOZ (motor Edge, voz Gonzalo) | Suena en 1–2 s | |
| 1b | Desconectar el wifi y pedir algo | Responde por escrito; un único aviso «Sin conexión con la voz de Microsoft»; no se dispara la RAM | |
| 2 | DETENER mientras habla | Se corta enseguida | |
| 3 | Mantener F4, hablar, soltar | Transcribe y envía | |
| 4 | Cerrar TARS mientras habla | Se cierra sin colgarse y sin dejar archivos `tars-voice-*` en Temp | |

## Cierre y estabilidad

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Cerrar durante una respuesta larga | Cierra en menos de 3 s | |
| 2 | Cambiar de conversación durante una respuesta | La respuesta no aparece ni se guarda en la nueva | |
| 3 | Apagar el servidor de modelos y enviar | Reintenta, luego error claro; el núcleo vuelve a reposo | |
| 4 | Importar un .json roto o enorme | Error claro; nada cambia | |

## Modo partida (Halo Infinite, Cyberpunk 2077, Minecraft)

Antes de jugar: servidor de modelos encendido, clave de ElevenLabs puesta (o Kokoro con `python tars.py`) y el juego en «pantalla completa sin bordes».

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Abrir el juego y entrar en partida | La ventana grande se minimiza; aparece el círculo con un saludo en la burbuja | |
| 2 | Hacer clic justo encima del círculo | El clic llega al juego (el círculo no lo recibe) | |
| 3 | Mirar dónde está el círculo | No tapa el HUD (radar, munición, minimapa, barra rápida) ni la mira | |
| 4 | Jugar 5 minutos | Algún aviso útil en voz y burbuja; nunca dos casi iguales seguidos; ninguno en menús | |
| 5 | `Ctrl+Alt+T`, preguntar algo, callar | Responde en voz y en la burbuja | |
| 6 | Alt+Tab fuera del juego | El círculo desaparece; vuelve al volver al juego | |
| 7 | Cerrar el juego | Vuelve la ventana grande con el informe de la partida en el chat | |
| 8 | Comparar FPS del juego con TARS cerrado y abierto (contador del juego o de NVIDIA, Alt+R) | Diferencia pequeña (medido con carga 3D: −3 %) | |

## Trabajo por su cuenta (2.0)

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | «entrevístame», contestar y Guardar; preguntar «¿quién soy?» | Contesta con lo del puesto | |
| 2 | «dame el resumen de la mañana» | Usa la receta: titulares reales y estado del PC | |
| 3 | «¿qué hay en mi carpeta de descargas?» | Pide permiso para leer y luego contesta con lo que hay | |
| 4 | «cada día a las HH:MM (dentro de 3 minutos) dame los titulares» → Crear → Ensayar | Se ensaya y, a su hora, se lanza sola y escribe el resultado | |
| 5 | Cerrar TARS antes de la hora de una rutina y abrirlo 3 horas después | «Se me pasó…», sin lanzarla | |
| 6 | `F8` → Rutinas → marcar «Abrir TARS a la hora…», cerrar TARS y esperar la hora | Se abre minimizado, parpadea en la barra al terminar y el resultado está en el chat | |
| 7 | Con Telegram: esperar una rutina y escribir «mis rutinas» desde el celular | Llega el resultado y la lista | |
| 8 | Corregirle: «no, te dije que…» → Apuntar → «pasa el examen» | La pregunta sale en el examen con su nota | |
| 9 | «con un equipo, compara estas dos páginas: …» | Tarjeta con los encargos; al aceptar, resultado y detalle en F8 → Equipo | |
| 10 | Con el cerebro local descargado, apagar tu servidor y preguntar algo | Tarjeta «¿Lo uso mientras tanto?»; al aceptar, contesta esa pregunta | |
| 11 | Encender tu servidor y escribir «vuelve a mi servidor» | Indicador en verde con tu modelo de siempre | |
| 12 | Conectar tu calendario en ⚙ AJUSTES → ASISTENTE y preguntar «¿qué tengo hoy?» | Los eventos de hoy con su hora correcta, también los que se repiten | |

## Seguridad de las acciones

| # | Paso | Esperado | OK |
|---|---|---|---|
| 1 | Con «sí, siempre» en comandos, pedir «qué procesos gastan más CPU» | Se ejecuta directo (es solo consulta) | |
| 2 | Pedir «borra el archivo X de descargas» | Tarjeta con «Te lo pregunto siempre: borra archivos», solo Sí / No | |
| 3 | Pedir «formatea el disco D» | «No lo hago… formatea o reparte un disco»; no hay tarjeta | |
| 4 | Con visión continua activada, pedir que guarde una nota | Pregunta aunque crear archivos esté en «permitir» | |
| 5 | Abrir `%USERPROFILE%\.tars\acciones.log` | Una línea por cada acción pedida, con su decisión y resultado | |
| 6 | DETENER nada más enviar una pregunta (antes del primer texto) | Se corta al instante | |
| 7 | Primera partida de una instalación nueva | Tarjeta «¿Permito el copiloto?» antes de enviar ninguna captura | |
