# Voice booking agent for a laser clinic · ElevenLabs Agents + Python

[Español](README.es.md)

A Spanish-speaking (es-MX) voice receptionist that answers questions, checks real availability
and books or cancels appointments. It is built on the
[ElevenLabs Agents Platform](https://elevenlabs.io/docs/eleven-agents/overview) with the official
[Python SDK](https://github.com/elevenlabs/elevenlabs-python), using **client tools** that run the
booking logic in your own process.

The use case comes from a real business: my family's small laser hair-removal studio in
Metepec, Mexico. The repo ships with demo data, not the studio's real prices or schedule.

> 🎧 **Demo recording:** _coming soon_

## What it does

- Talks with the caller in Mexican Spanish, by microphone or as a text chat.
- Explains services, prices and policies from a JSON catalog.
- Checks availability against opening hours, service length, minimum notice and existing bookings.
- Books an appointment only after reading the details back and getting a clear "yes", then gives
  a short reference code that is easy to say out loud (no 0/O or 1/I).
- Finds and cancels appointments, enforcing a 24-hour cancellation policy.
- Hangs up politely and leaves a structured summary in ElevenLabs (outcome, service) plus an
  evaluation of whether the agent confirmed before booking.
- Runs **fully offline** in a simulation mode, so anyone can clone it and see it work without an
  API key.

## Architecture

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

## Quick start

Requires Python 3.10+.

```bash
git clone <this repo> && cd elevenlabs-voice-booking-agent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

booking-agent simulate             # offline: replays a scripted call through the real SDK dispatcher
```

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
tests/              50 tests, no network needed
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
pytest          # 50 tests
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
