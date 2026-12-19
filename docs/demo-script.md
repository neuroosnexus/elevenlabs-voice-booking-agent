# Demo recording script (2–3 minutes)

Goal: show a working voice agent end to end, then the engineering behind it.

1. **Intro (20 s, English, on camera or voice-over).** Who you are, the problem: a small clinic
   that takes bookings by phone. "I built a Spanish voice receptionist on the ElevenLabs Agents
   Platform."
2. **Live call (60–90 s, Spanish).** Run `booking-agent voice` and book an appointment as a
   customer. Include one realistic hiccup: ask for a Sunday (closed) or say your phone number with
   "+52" so the agent recovers. Interrupt the agent once to show barge-in.
3. **Proof (20 s).** Show `data/appointments.json` with the new booking and the conversation in
   the ElevenLabs dashboard with the data-collection fields filled in.
4. **Code tour (30 s).** `tools.py` (one definition per tool), `booking.py` (lock and idempotent
   booking), the green CI run.
5. **Close (10 s).** Next step: the same handlers as server tools on a phone number.

Recording tips: record the call audio from the system output, not the room microphone, so the
agent's voice is clean; keep the terminal font large; cut silences in editing.
