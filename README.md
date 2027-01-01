# A voice receptionist that books appointments · ElevenLabs + Python

[Español](README.es.md)

**I built this to show how I would use the ElevenLabs API for a real business.** It is a
portfolio project, based on a small laser hair-removal studio in Mexico.

## What it does

1. A customer talks to it in Spanish, by voice or by text.
2. It checks which times are really free and books or cancels the appointment.
3. It repeats the details before booking and gives the customer a short reference code.

## Demo

🎬 **Video: coming soon.** A 2-minute recording of a real call, made in my own studio.

## Where this could be used

- **A spa or beauty clinic** that wants to take bookings after hours, when nobody can pick up.
- **A doctor's or dentist's office** that wants patients to book or cancel by voice instead of
  waiting on hold.
- **A salon or barbershop** that wants to stop losing calls while the staff is with a client.

Each one only needs its own catalog file (services, prices, hours); the agent stays the same.

## Try it in one minute (no API key needed)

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

_Everything below is for developers._

## How it works

```mermaid
flowchart LR
    caller([Caller]) -- voice or text --> sdk
    subgraph local["Your process"]
        sdk["ElevenLabs SDK<br/>Conversation + ClientTools"]
        tools["tools.py<br/>validated tool handlers"]
        booking["booking.py<br/>slots, rules, locking"]
        store[("store.py<br/>JSON file / memory")]
        sdk -- client_tool_call --> tools --> booking --> store
    end
    sdk <-- WebSocket --> platform["ElevenLabs Agents Platform<br/>speech-to-text · LLM · TTS Flash v2.5"]
    config["agent_config.py<br/>prompt + tool definitions as code"] -- provision --> platform
```

1. `booking-agent provision` creates the five client tools and the agent in your ElevenLabs
   workspace from `agent_config.py` and `tools.py`.
2. During a session the platform handles speech recognition, the LLM and speech synthesis. When
   the LLM decides to call a tool, the SDK receives a `client_tool_call` over the WebSocket and
   runs the matching Python handler.
3. The handler validates the arguments, calls the booking rules and returns a small JSON result
   that the agent turns into a spoken answer.

`integration.py` is the only module that imports the network parts of the SDK. Everything else
is plain Python with an injectable clock, which is why the core is easy to test.

## Run it live

Requires Python 3.10+.

```bash
git clone https://github.com/neuroosnexus/elevenlabs-voice-booking-agent.git
cd elevenlabs-voice-booking-agent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

booking-agent simulate             # offline: replays a scripted call through the real SDK dispatcher
```

On Windows, use a short folder path: some ElevenLabs SDK files exceed the 260-character path limit.

### Live with ElevenLabs

```bash
cp .env.example .env               # add ELEVENLABS_API_KEY (and optionally ELEVENLABS_VOICE_ID)
booking-agent provision            # creates tools + agent, prints ELEVENLABS_AGENT_ID for .env
booking-agent chat                 # type to the agent
pip install -e ".[voice]"          # PyAudio for microphone and speakers
booking-agent voice                # talk to the agent
booking-agent say "Hola" -o hola.mp3   # plain text-to-speech with your voice
booking-agent prompt               # print the system prompt
```

Appointments made in live sessions are saved to `data/appointments.json` (configurable with
`BOOKING_DB`). Use your own business with `BOOKING_CATALOG=path/to/catalog.json`; see
[`catalog.example.json`](src/booking_agent/data/catalog.example.json).

## Project layout

```
src/booking_agent/
  catalog.py        services, hours and policies (validated with Pydantic)
  booking.py        availability, booking, cancellation rules
  store.py          storage protocol + JSON file and in-memory stores
  tools.py          tool definitions and handlers (one source for SDK and platform)
  agent_config.py   system prompt, first message, agent request body
  integration.py    the only module that calls ElevenLabs
  simulate.py       offline scripted replay
  cli.py            booking-agent command
tests/              51 tests, no network needed
```

## Technical decisions

- **Client tools for this version.** They run where the session runs, so a local demo needs no
  public server, tunnel or database. For phone calls the session lives on ElevenLabs' servers, so
  the same handlers would be exposed as server (webhook) tools instead; see next steps.
- **One definition per tool.** Each `ToolSpec` holds the name, description, JSON schema and
  handler. The same object registers the handler with `ClientTools` and builds the
  `POST /v1/convai/tools` body, so the code and the platform cannot drift apart. Tests validate
  every body against the SDK's own request models.
- **Agent as code.** The prompt, first message, LLM, voice model, data-collection fields and
  evaluation criteria are versioned in `agent_config.py` instead of living only in the dashboard.
  Tools are attached by `tool_ids`, since the SDK marks the inline `tools` field as deprecated.
- **Tools never raise into the SDK.** Every handler returns `{"ok": true, ...}` or
  `{"ok": false, "error": "..."}`. Business errors are short Spanish sentences the agent can say;
  unexpected errors are logged and replaced by a generic message, so internals never reach the
  caller.
- **Safe under retries and concurrency.** The SDK runs sync tools on a thread pool and LLMs
  sometimes repeat a call. Booking is check-and-write under a lock, a repeated identical request
  returns the same appointment, and the JSON store writes atomically. A test fires ten parallel
  requests at one slot and expects exactly one booking.
- **Spanish details matter.** Flash v2.5 because the English-only Flash v2 can't speak Spanish;
  dates are given to the agent both as ISO and as words ("lunes 21 de diciembre"); phone numbers
  accept `+52`, spaces and dashes; service names match without accents.
- **Today's date as dynamic variables** (`{{today_iso}}`, `{{today_spoken}}`) so the LLM can
  resolve "mañana" or "el viernes" correctly, with placeholders defined on the agent so dashboard
  tests work too.
- **Privacy by default.** Looking up or cancelling needs both the reference code and the phone
  number, and "not found" and "wrong phone" get the same answer.

## Testing

```bash
pytest          # 51 tests
ruff check . && ruff format --check .
mypy            # strict
```

CI runs lint, types and tests on Linux and Windows with Python 3.10 and 3.13, plus the offline
simulation.

## Next steps

- Serve the same handlers as **server tools** (FastAPI) and connect a phone number through
  ElevenLabs' Twilio or SIP integration.
- Replace the JSON store with a real calendar (for example Google Calendar) or the studio's
  website booking system.
- Verify **post-call webhooks** and send the customer a WhatsApp confirmation with the reference
  code.
- Take a deposit with Mercado Pago for first visits.
- Add English as a second language with automatic language detection.
- Run the agent's own evaluations in CI with scripted test conversations.

## License

MIT
