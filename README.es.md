# Una recepcionista de voz que agenda citas · ElevenLabs + Python

[English](README.md)

**Hice esto para mostrar cómo usaría la API de ElevenLabs en un negocio real.** Es un proyecto de
portafolio, basado en un pequeño estudio de depilación láser en México.

## Qué hace

1. Un cliente le habla en español, por voz o por texto.
2. Revisa qué horarios están libres de verdad y agenda o cancela la cita.
3. Repite los datos antes de agendar y le da al cliente un folio corto.

## Demo

🎬 **Video: próximamente.** Una grabación de 2 minutos de una llamada real, hecha en mi estudio.

## Dónde se podría usar

- **Un spa o clínica de belleza** que quiere recibir citas por teléfono fuera de horario, cuando
  nadie puede contestar.
- **Un consultorio médico o dental** que quiere que sus pacientes agenden o cancelen su cita por
  voz en lugar de esperar en la línea.
- **Una estética o barbería** que ya no quiere perder llamadas mientras atiende a un cliente.

Cada uno solo necesita su propio archivo de catálogo (servicios, precios, horario); el agente es
el mismo.

## Pruébalo en un minuto (sin llave de API)

```bash
pip install -e .
booking-agent simulate
```

```
Agente: ¡Hola! Gracias por llamar a Estudio Láser Demo, le atiende Sofía. ¿En qué le puedo ayudar?
Cliente: Sí. ¿Tienen lugar el domingo?
   -> check_availability({"service": "axilas", "date": "2026-12-27"})
Agente: Los domingos estamos cerrados. El día más cercano con lugar es el lunes 28 de diciembre.
...
Agente: ¡Listo! Su cita quedó agendada para el lunes 28 de diciembre a las 10:00. Su folio es WALX7Y.
```

---

_Todo lo que sigue es para desarrolladores._

## Cómo funciona

```mermaid
flowchart LR
    caller([Cliente]) -- voz o texto --> sdk
    subgraph local["Tu proceso"]
        sdk["SDK de ElevenLabs<br/>Conversation + ClientTools"]
        tools["tools.py<br/>herramientas validadas"]
        booking["booking.py<br/>horarios, reglas, candado"]
        store[("store.py<br/>archivo JSON / memoria")]
        sdk -- client_tool_call --> tools --> booking --> store
    end
    sdk <-- WebSocket --> platform["Plataforma de agentes de ElevenLabs<br/>voz a texto · LLM · TTS Flash v2.5"]
    config["agent_config.py<br/>prompt y herramientas como código"] -- provision --> platform
```

1. `booking-agent provision` crea las cinco herramientas y el agente en tu cuenta de ElevenLabs a
   partir de `agent_config.py` y `tools.py`.
2. Durante la sesión, la plataforma se encarga del reconocimiento de voz, el LLM y la síntesis de
   voz. Cuando el LLM decide usar una herramienta, el SDK recibe un `client_tool_call` por el
   WebSocket y ejecuta la función de Python correspondiente.
3. La función valida los argumentos, aplica las reglas de citas y regresa un JSON corto que el
   agente convierte en respuesta hablada.

`integration.py` es el único módulo que usa la parte de red del SDK. Todo lo demás es Python
normal con un reloj inyectable, por eso el núcleo es fácil de probar.

## Correrlo en vivo

Necesitas Python 3.10 o más reciente.

```bash
git clone https://github.com/neuroosnexus/elevenlabs-voice-booking-agent.git
cd elevenlabs-voice-booking-agent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

booking-agent simulate             # sin conexión: reproduce una llamada con el despachador real del SDK
```

En Windows usa una carpeta con ruta corta: algunos archivos del SDK de ElevenLabs superan el límite de 260 caracteres.

### En vivo con ElevenLabs

```bash
cp .env.example .env               # agrega ELEVENLABS_API_KEY (y si quieres ELEVENLABS_VOICE_ID)
booking-agent provision            # crea herramientas y agente, imprime ELEVENLABS_AGENT_ID para .env
booking-agent chat                 # escríbele al agente
pip install -e ".[voice]"          # PyAudio para micrófono y bocinas
booking-agent voice                # háblale al agente
booking-agent say "Hola" -o hola.mp3   # texto a voz con tu voz
booking-agent prompt               # muestra el prompt del sistema
```

Las citas de las sesiones en vivo se guardan en `data/appointments.json` (cámbialo con
`BOOKING_DB`). Para usar otro negocio, apunta `BOOKING_CATALOG` a tu catálogo; usa de ejemplo
[`catalog.example.json`](src/booking_agent/data/catalog.example.json).

## Estructura

```
src/booking_agent/
  catalog.py        servicios, horario y políticas (validados con Pydantic)
  booking.py        reglas de disponibilidad, citas y cancelaciones
  store.py          protocolo de almacenamiento + archivo JSON y memoria
  tools.py          definición y funciones de las herramientas (una sola fuente para SDK y plataforma)
  agent_config.py   prompt, primer mensaje y cuerpo de la petición del agente
  integration.py    único módulo que llama a ElevenLabs
  simulate.py       reproducción de una llamada sin conexión
  cli.py            comando booking-agent
tests/              51 pruebas, sin red
```

## Decisiones técnicas

- **Herramientas de cliente en esta versión.** Corren donde corre la sesión, así que la demo local
  no necesita servidor público, túnel ni base de datos. En llamadas telefónicas la sesión vive en
  los servidores de ElevenLabs, y las mismas funciones se expondrían como herramientas de servidor
  (webhooks); ver siguientes pasos.
- **Una sola definición por herramienta.** Cada `ToolSpec` tiene nombre, descripción, esquema JSON
  y función. El mismo objeto registra la función en `ClientTools` y arma el cuerpo de
  `POST /v1/convai/tools`, así el código y la plataforma no se desincronizan. Las pruebas validan
  cada cuerpo con los modelos del propio SDK.
- **Agente como código.** Prompt, primer mensaje, LLM, modelo de voz, campos de recolección de
  datos y criterios de evaluación viven versionados en `agent_config.py`, no solo en el panel. Las
  herramientas se ligan por `tool_ids`, porque el SDK marca como obsoleto el campo `tools` en línea.
- **Las herramientas nunca lanzan excepciones al SDK.** Siempre regresan `{"ok": true, ...}` o
  `{"ok": false, "error": "..."}`. Los errores de negocio son frases cortas en español que la agente
  puede decir; los inesperados se registran y se cambian por un mensaje genérico, para que los
  detalles internos nunca lleguen al cliente.
- **Seguro ante reintentos y concurrencia.** El SDK ejecuta las herramientas en un pool de hilos y
  los LLM a veces repiten una llamada. Agendar es revisar y escribir bajo un candado, una petición
  idéntica repetida regresa la misma cita y el archivo JSON se escribe de forma atómica. Una prueba
  lanza diez peticiones en paralelo al mismo horario y espera exactamente una cita.
- **Los detalles del español importan.** Flash v2.5 porque Flash v2 solo habla inglés; las fechas
  llegan al agente en ISO y en palabras ("lunes 21 de diciembre"); los teléfonos aceptan `+52`,
  espacios y guiones; los servicios se encuentran aunque no lleven acentos.
- **La fecha de hoy como variables dinámicas** (`{{today_iso}}`, `{{today_spoken}}`) para que el
  LLM entienda "mañana" o "el viernes", con valores de ejemplo definidos en el agente para que las
  pruebas del panel también funcionen.
- **Privacidad por defecto.** Consultar o cancelar pide folio y teléfono, y "no existe" y
  "teléfono equivocado" reciben la misma respuesta.

## Pruebas

```bash
pytest          # 51 pruebas
ruff check . && ruff format --check .
mypy            # modo estricto
```

La integración continua corre lint, tipos y pruebas en Linux y Windows con Python 3.10 y 3.13,
además de la simulación sin conexión.

## Siguientes pasos

- Servir las mismas funciones como **herramientas de servidor** (FastAPI) y conectar un número
  telefónico con la integración de Twilio o SIP de ElevenLabs.
- Cambiar el archivo JSON por un calendario real (por ejemplo Google Calendar) o el sistema de
  citas del sitio del estudio.
- Verificar los **webhooks de fin de llamada** y mandar al cliente una confirmación por WhatsApp
  con el folio.
- Cobrar un anticipo con Mercado Pago en primeras visitas.
- Agregar inglés como segundo idioma con detección automática.
- Correr las evaluaciones del agente en CI con conversaciones de prueba.

## Licencia

MIT
