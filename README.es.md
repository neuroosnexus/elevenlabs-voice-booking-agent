# Agente de voz para agendar citas en una clínica láser · ElevenLabs Agents + Python

[English](README.md)

Una recepcionista de voz en español de México que responde dudas, consulta la disponibilidad real
y agenda o cancela citas. Está hecha con la
[plataforma de agentes de ElevenLabs](https://elevenlabs.io/docs/eleven-agents/overview) y su
[SDK oficial de Python](https://github.com/elevenlabs/elevenlabs-python), con **herramientas de
cliente** (client tools) que ejecutan la lógica de citas en tu propio proceso.

El caso de uso viene de un negocio real: el pequeño estudio de depilación láser de mi familia en
Metepec, México. El repo trae datos de demostración, no los precios ni el horario reales.

> 🎧 **Demo grabada:** _próximamente_

## Qué hace

- Conversa en español de México, por micrófono o por chat de texto.
- Explica servicios, precios y políticas a partir de un catálogo en JSON.
- Consulta disponibilidad según horario, duración del servicio, anticipación mínima y citas ya
  tomadas.
- Agenda solo después de repetir los datos y recibir un "sí" claro, y da un folio corto y fácil
  de dictar (sin 0/O ni 1/I).
- Busca y cancela citas, respetando la política de 24 horas.
- Cuelga con amabilidad y deja en ElevenLabs un resumen estructurado (resultado, servicio) y una
  evaluación de si la agente confirmó antes de agendar.
- Funciona **sin conexión** en modo simulado, para que cualquiera pueda clonarlo y verlo
  funcionar sin llave de API.

## Arquitectura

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

## Inicio rápido

Necesitas Python 3.10 o más reciente.

```bash
git clone <este repo> && cd elevenlabs-voice-booking-agent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

booking-agent simulate             # sin conexión: reproduce una llamada con el despachador real del SDK
```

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
tests/              50 pruebas, sin red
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
pytest          # 50 pruebas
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
