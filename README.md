# COD voice agent

A phone agent in Hindi and English for a small Indian online shop. It calls a customer about a cash-on-delivery order and confirms it, moves the delivery, or cancels it. It is built for [Bolna](https://www.bolna.ai).

**[Listen to its test calls](https://vkn5712.github.io/cod-voice-agent/)**

> **No real phone call has been made yet.** The calls on that page are tests: Claude plays the customer, and free synthetic voices and a free recogniser stand in for the phone line. The shop, the customer and the order are made up.

## How it did

Each test caller has a wish that the agent is not told. Twelve callers were kept unused until its instructions were final.

| | Good calls |
|---|---|
| Unseen callers, spoken over a simulated phone line, two runs | **23 of 24** |
| The same callers, typed, three runs | **34 of 36** |
| First exam, before two faults were fixed (12 other callers, typed) | 27 of 36 |

The marks are given by code and I have not adjusted them. In the missed spoken call the agent asked an English-speaking stranger a question in Hindi. In the two missed typed calls it did nothing wrong that a caller would notice: it wrote the customer's name in Hindi letters inside an English sentence, and in the other call it said the word "kurta" to a stranger who had just said it first.

In the first exam, two of the nine missed calls were the agent's fault: it could not take back a cancellation. In the other seven the simulated caller left its script, for example by confirming the order that it was told to cancel. Reading the calls that had passed turned up more faults, listed below. Those callers then no longer counted as unseen, so I wrote twelve new ones.

## What it does on a call

1. Asks whether it is speaking to the customer. Until then it says nothing about the order. "हाँ, बोलिए" does not count as a yes, because people answer any call that way.
2. Reads out the order and asks whether to confirm it.
3. Confirms it, finds another delivery slot, cancels it with a reason, or leaves a message for the team (busy, wrong number, new address, wants a person, no more calls).

It never asks for an OTP, a card or a payment, and tells people who offer an OTP to keep it to themselves.

## What the language model may not do

| Risk | What prevents it |
|---|---|
| Working out a wrong date from "कल नहीं, परसों शाम साढ़े पाँच" | [`when.py`](codagent/when.py) reads the words and returns one slot, or a question to ask |
| Saying a wrong price or result | The tools return the exact sentence to say, already worded |
| Opening somebody else's order | The call is tied to one order by the call's id. Bolna fills the id in, and the model cannot choose it |
| Telling a stranger about the order | The model only gets the order's details from `open_order`, after the question of who is speaking |
| Answering in the wrong language | Every tool requires the caller's language and returns only that sentence |

One of these still depends on the model: it has to judge whether the person speaking is the customer. That is why several test callers are someone else.

## What the test calls found

- **An order read out to a stranger.** A cheaper model, Claude Haiku 4.5, took "हाँ, बोलिए" for "yes, I am Rohit". The prompt now asks a second time, and the agent uses Claude Sonnet 5.
- **Promises that nobody would keep.** "Our team will call you back", without telling the team. The marker now looks for this in every call.
- **A cancelled order that could not be saved.** The shop's code allowed it, but the agent did not know.
- **A mother treated as a wrong number,** with a promise never to call again.
- **English waiting sentences on Hindi calls.** Bolna's engine says "Just give me a moment, I'll be back with you" during a tool call unless the tool sets `pre_call_message`. I found this in its [source code](https://github.com/bolna-ai/bolna).

## Run it

Needs Python 3.11 or newer. The test calls also need [Claude Code](https://code.claude.com/docs), signed in, and cost about $0.02 each for the agent's side.

```
pip install -e .[test]
python -m pytest                       # no account needed
python -m codagent test tune           # ten typed test calls
python -m codagent show                # exactly what is sent to Bolna
```

For spoken test calls, `pip install -e .[spoken]`, put three [Piper voices](https://huggingface.co/rhasspy/piper-voices) and a [faster-whisper](https://github.com/SYSTRAN/faster-whisper) model into `models/` (names in [`voice.py`](codagent/voice.py)), and add `--spoken`.

### One real call

1. Make a Bolna account and an API key, and verify your own phone number there. Trial accounts can only call verified numbers.
2. Install [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/). Bolna has to reach the tools on your computer, and this gives them a temporary public address for as long as the call lasts. Every request needs a secret that is new for each run.
3. Set `BOLNA_API_KEY` and run:

```
python -m codagent call +91XXXXXXXXXX --name "आपका नाम"
```

It calls between 10:00 and 19:00 only. The transcript, the cost, Bolna's own latency figures and the order's final state are saved in `calls/`, which git ignores. To talk to it from Bolna's dashboard instead, run `python -m codagent line`.

## How it is tested

- **Unit tests** for the date reader, the shop and the tool server.
- **Bolna's engine.** CI loads the agent into Bolna's own open-source engine at a fixed commit and builds a tool request with it.
- **Bolna's API spec.** CI downloads the docs page for creating an agent and validates the agent against the spec in it.
- **A real tunnel.** CI runs the whole `call` command against a stand-in for Bolna's API, which calls the tools back over a real cloudflared address.
- **Test calls**, marked by [code](codagent/sim.py) and not by a model: the order in the database must match what the caller wanted. It also fails a call for telling a stranger, promising something untrue, or answering in the other language. How the simulated callers behave is also in [code](codagent/callers.py).

## Limits

- On a real call Sarvam's voice and recogniser would be used. How well they do with this agent, and how fast it answers, has not been measured.
- The synthetic callers speak clearly, one at a time, and never interrupt. Real people do not.
- The line "एक सेकंड" during a tool call is in Hindi in these tests, also for English callers. The agent has an English version, added after the tests. Bolna uses it only when its own language detection reports English, and I have not seen that happen.
- One order, one shop, slots within seven days, no Sundays.
- India's telecom regulator, TRAI, has rules for business calls. This project does not implement them, so call only yourself with it.

## Licences

The code is MIT. The recordings in `web/audio` are not: the agent's Hindi voice is hi_IN-priyamvada (CC BY-NC-SA 4.0, so no commercial use), the Hindi caller is hi_IN-rohan (Indic TTS, IIT Madras), and the English voices are VCTK speakers (CC BY 4.0). All were made with [Piper](https://github.com/OHF-Voice/piper1-gpl).
