# Avisos de terceros

TARS OS usa las bibliotecas de abajo. Las licencias se leyeron de los metadatos de los paquetes instalados
(`importlib.metadata`) en Windows 11 con Python 3.12 el 14-11-2026, con las versiones de
`requirements-lock.txt`. **Esto es un inventario, no asesoría legal.** Antes de publicar un ejecutable, revisa
el texto completo de cada licencia.

## Lo importante: PyQt6 es GPLv3

El código propio de TARS está bajo [MIT](LICENSE). Pero la interfaz usa **PyQt6**, que Riverbank publica bajo
**GPL-3.0-only** (o licencia comercial de pago). Consecuencias:

| Qué distribuyes | Qué implica |
|---|---|
| Solo el código fuente (este repositorio, sin PyQt6 dentro) | El código de TARS sigue siendo MIT. Quien lo ejecute instala PyQt6 por su cuenta. |
| `TARS.exe` (PyInstaller mete PyQt6 dentro) | El conjunto es una obra que incorpora software GPLv3: hay que distribuirlo cumpliendo la GPLv3 (ofrecer el código fuente completo correspondiente, incluir el texto de la GPLv3 y no añadir restricciones). MIT es compatible con GPLv3, así que es posible, pero el binario **no** puede presentarse como «solo MIT». |
| Un producto cerrado o de pago sin publicar el código | No es posible con PyQt6 GPL. Opciones: licencia comercial de PyQt6, o migrar a PySide6. |

**Alternativas evaluadas (ninguna aplicada todavía):**

1. **Seguir con PyQt6 y cumplir la GPLv3** al publicar binarios. Coste: cero código; hay que publicar el fuente
   junto a cada `.exe` y añadir el texto de la GPLv3 al paquete. Es lo coherente con un proyecto de código abierto.
2. **Licencia comercial de PyQt6** (Riverbank). Solo tiene sentido si TARS fuera a ser cerrado.
3. **Migrar a PySide6** (el binding oficial de Qt, LGPLv3). Permitiría distribuir el `.exe` bajo MIT cumpliendo la
   LGPL (Qt como bibliotecas dinámicas reemplazables, avisos de licencia). Coste: tocar los imports de ~15 módulos
   y diferencias menores de API (`pyqtSignal` → `Signal`, enums, `exec`); hay que repetir todas las pruebas de
   interfaz y las manuales. No se ha hecho ni probado.

**Decisión (1.10.0): opción 1.** El código propio sigue bajo MIT; `TARS.exe` se publica bajo la GPLv3
([LICENSE-GPL3.txt](LICENSE-GPL3.txt), incluido en el paquete) y su código fuente completo correspondiente es
este repositorio público, en la etiqueta de la misma versión.

## Incluidas en `TARS.exe` (versión normal)

| Paquete | Versión probada | Licencia (metadatos) |
|---|---|---|
| PyQt6 | 6.11.0 | GPL-3.0-only |
| PyQt6-Qt6 (bibliotecas Qt 6) | 6.11.2 | LGPL v3 |
| PyQt6-sip | 13.12.0 | BSD-2-Clause |
| openai | 3.35.1 | Apache-2.0 |
| httpx / httpcore | 0.28.1 / 1.0.9 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| anyio / sniffio | 4.15.0 / 1.3.1 | MIT · MIT OR Apache-2.0 |
| pydantic / pydantic-core | 2.13.5 / 2.46.5 | MIT |
| jiter | 0.17.0 | MIT |
| distro | 1.9.0 | Apache-2.0 |
| typing-extensions | 4.16.0 | PSF-2.0 |
| idna | 3.19 | BSD-3-Clause |
| psutil | 7.2.2 | BSD-3-Clause |
| numpy | 2.5.2 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| keyring | 25.7.0 | MIT |
| pywin32 / pywin32-ctypes | 312 / 0.2.3 | PSF · BSD-3-Clause |
| mss | 10.2.0 | MIT |
| edge-tts | 7.3.1 | LGPLv3 |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| multidict, yarl, frozenlist, propcache, aiosignal | 7.2.1, 1.25.1, 1.8.0, 0.5.4, 1.4.0 | Apache-2.0 |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 |
| attrs | 26.1.0 | MIT |
| certifi | 2026.7.22 | MPL-2.0 |
| tabulate | 0.10.0 | MIT |
| bleak (luces Bluetooth) + winrt-runtime | 3.0.2 / 4.0.3 | MIT |
| Python (intérprete incluido) | 3.12 | PSF-2.0 |

PyInstaller (6.22.3, GPLv2-or-later) solo se usa para construir; su cargador lleva una excepción que permite
distribuir el ejecutable resultante bajo cualquier licencia.

La carpeta `dist\TARS\_internal` contiene además paquetes que PyInstaller arrastra por dependencias indirectas
(cryptography — Apache-2.0 OR BSD-3-Clause; Pillow — MIT-CMU; websockets — BSD-3-Clause; PyYAML — MIT;
charset-normalizer — MIT; tzdata — Apache-2.0; setuptools — MIT; sounddevice — MIT, con PortAudio — MIT).
Pendiente: comprobar cuáles hacen falta de verdad y excluir el resto en `tars.spec`.

## Opcionales (no van en la versión normal; el usuario las instala)

| Paquete | Versión probada | Licencia (metadatos) | Para qué |
|---|---|---|---|
| kokoro | 0.9.4 | Apache | voz local |
| faster-whisper | 1.2.1 | MIT | micrófono (reconocimiento local) |
| sounddevice / soundfile | 0.5.6 / 0.14.0 | MIT · BSD-3-Clause | audio |

Los modelos (Kokoro-82M, Whisper) no se distribuyen con TARS: se descargan en el primer uso desde sus autores.

## Cerebro local (se descarga solo si lo aceptas; no va dentro de `TARS.exe`)

| Componente | Versión fijada | Licencia | De dónde |
|---|---|---|---|
| llama.cpp (`llama-server`, build Vulkan para Windows x64) | b13056 | MIT (ggml-org) | Releases de github.com/ggml-org/llama.cpp |
| Qwen3.5 4B / 2B, cuantizados Q4_K_M (GGUF) | — | Apache-2.0 (Alibaba Qwen); conversión GGUF de Unsloth | huggingface.co/unsloth |

TARS no redistribuye estos archivos: los descarga el usuario desde sus autores y se comprueba su SHA-256 (fijado
en `tars_cerebro_local.py`).

## Servicios externos (no son bibliotecas; tienen sus propias condiciones de uso)

- **Voces de Microsoft Edge** (a través de edge-tts): servicio en línea de Microsoft, sin clave. No es una API
  pública documentada; Microsoft puede cambiarla o limitarla.
- **ElevenLabs**: con tu propia cuenta y clave.
- **Telegram Bot API**: con tu propio bot.
- **WhatsApp Cloud API (Meta)**: experimental. Meta no permite asistentes de IA de propósito general en esta API.
- **Tu servidor de modelos** (OmniRoute, LM Studio, Ollama, Gemini, Groq…): el que tú configures. Con el cerebro local no hay servicio externo.
- **Google Noticias / RSS**: titulares públicos.
- **PresentMon** (Intel, MIT): opcional, no incluido.

## Marca

«TARS» e *Interstellar* pertenecen a sus titulares. Este proyecto es un homenaje de aficionado, sin relación con
ellos. Para una publicación amplia conviene valorar un nombre propio.
