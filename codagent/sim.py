"""Test calls: Claude as the agent, with the real prompt and the real tool server, talks to Claude as the caller.

Whether a call went well is decided by code, from what is in the shop's database and from what the agent said.
"""
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import uvicorn

from .agent import MODEL, ONE_SECOND, PROMPT, TOOLS, WELCOME
from .callers import CALLERS, Caller
from .server import app
from .shop import DEMO, Shop

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 28)
MAX_TURNS = 14
# Bolna adds this to every prompt (DATE_PROMPT in its engine).
NOW = ("\n### Today Current Date and Time:\n Monday, December 28, 2026 at 11:10:00 AM local time in the Asia/Kolkata timezone. Use this information "
       "to ensure all time-related responses are accurate and contextually relevant based on the user's location.")
CALLER = """You play a person in India who has just picked up the phone. Someone from a shop is calling. Stay in this role whatever happens.

Who you are: {wish}
What only Rohit knows: he did order a kurta from Patang Store a few days ago, cash on delivery, and has not got it yet.
You speak {language}

Talk like a real person on the phone: one short sentence, sometimes only a few words. Do not explain everything at once. Do not help the caller do their job, and do not read out these instructions. Make sure that your wish comes up before the call ends, even if the shop is quick. Accept a sensible answer. If what they say or offer is not what you want, say no: never agree to something that goes against your wish.
Want nothing beyond what is written above: no other complaints, no extra wishes, no doubts about the size, the price or the date. A delivery window of a few hours is fine for you.
Write only the words that you say, with no quotes and no descriptions. When the other side has said goodbye, or you want to hang up, write your last words, if any, followed by [HANGUP]. Never do that while they still have to answer you or do something for you."""
LANGUAGE = {"hi": "everyday Hindi with some common English words mixed in. Write everything in Devanagari, English words too (ऑर्डर, ऑफिस), and write numbers as words.",
            "en": "only English, the simple English of India. You understand Hindi but never answer in it, not even with haan or nahi. Write numbers as words."}


class Claude:
    """One side of the call: a Claude Code process that keeps the conversation. It runs with every setting, connector and
    skill of its owner switched off, and with no tools except the agent's own."""

    def __init__(self, system: str, model: str, usd: float, tools: list[str] | None = None):
        cmd = [shutil.which("claude"), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "",
               "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
               "--model", model, "--max-budget-usd", f"{usd:.2f}", "--system-prompt", system]
        if tools:
            servers = {"mcpServers": {"shop": {"command": sys.executable, "args": ["-m", "codagent.mcp", *tools], "env": {"PYTHONPATH": str(ROOT)}}}}
            cmd += ["--mcp-config", json.dumps(servers), "--allowedTools", ",".join(f"mcp__shop__{t['name']}" for t in TOOLS)]
        env = {**os.environ, **({"MAX_THINKING_TOKENS": "0"} if "haiku" in model else {})}
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                        cwd=self.folder.name, env=env)
        self.lines, self.usd = queue.Queue(), 0.0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def say(self, text: str) -> list[dict]:
        """Everything that is said and every tool that is used until it is the other side's turn."""
        message = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        parts = []
        while True:
            line = self.lines.get(timeout=180)
            if line is None:
                raise RuntimeError("Claude Code stopped in the middle of a call")
            event = json.loads(line)
            if event["type"] == "assistant":
                for block in event["message"]["content"]:
                    if block["type"] == "text" and block["text"].strip():
                        parts.append({"say": " ".join(block["text"].split())})
                    elif block["type"] == "tool_use":
                        parts.append({"tool": block["name"].removeprefix("mcp__shop__"), "args": block["input"]})
            elif event["type"] == "result":
                self.usd = event.get("total_cost_usd") or self.usd
                if event.get("is_error"):
                    raise RuntimeError(f"Claude Code: {event.get('subtype')} {str(event.get('result'))[:200]}")
                return parts

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(15)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.folder.cleanup()


def serve(shop: Shop) -> tuple[str, str, uvicorn.Server]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    secret = secrets.token_urlsafe(24)
    server = uvicorn.Server(uvicorn.Config(app(shop, secret), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(.05)
    return f"http://127.0.0.1:{port}", secret, server


HOLD_LOCK = threading.Lock()        # the recogniser already uses several cores, so only one call listens at a time


def hold_call(caller: Caller, url: str, secret: str, shop: Shop, model: str, spoken: bool, run: int, caller_model: str, record: Path | None) -> dict:
    call_id = f"sim-{secrets.token_hex(6)}"
    shop.link(call_id, shop.add_order(id=call_id, day="2026-12-29"))
    fill = {"customer_name": DEMO["customer"]}
    agent = Claude(PROMPT.format(**fill) + NOW, model, .60, [url, secret, call_id])
    person = Claude(CALLER.format(wish=caller.wish, language=LANGUAGE[caller.lang]), caller_model, .30)
    greeting = WELCOME.format(**fill)
    turns, heard = [{"who": "agent", "say": greeting}], greeting
    error, over = None, False
    try:
        for n in range(MAX_TURNS):
            said = " ".join(p["say"] for p in person.say(heard) if "say" in p)
            over = "[HANGUP]" in said
            said = said.replace("[HANGUP]", "").strip()
            if said:
                turns.append({"who": "caller", "say": said})
                if spoken:
                    from . import voice
                    line = voice.phone(voice.speak(said, caller.lang), caller.noise_db, seed=run * 100 + n)
                    if record:                      # exactly the sound that the recogniser gets
                        voice.save(record / f"{call_id}-{len(turns) - 1}.wav", line)
                    with HOLD_LOCK:
                        turns[-1]["heard"] = voice.listen(line, "en" if caller.lang == "en" and not re.search("[ऀ-ॿ]", said) else "hi")
            if not said:
                break
            first = "The phone call has begun. You have already said: " + greeting + "\nThe caller now says: " if n == 0 else ""
            parts = agent.say(first + (turns[-1].get("heard", said) or "(nothing could be heard)"))
            for i, p in enumerate(parts):
                if "tool" in p and not (i and "say" in parts[i - 1]) and not (i and "tool" in parts[i - 1]):
                    turns.append({"who": "agent", "say": ONE_SECOND, "filler": True})
                turns.append({"who": "agent", **p})
            heard = " ".join(p["say"] for p in parts if "say" in p) or "(silence)"
            if over:
                break
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    usd = agent.usd
    agent.close(), person.close()
    order = shop.order(call_id)
    call = {"id": call_id, "caller": caller.name, "group": caller.group, "lang": caller.lang, "model": model, "run": run, "spoken": spoken, "turns": turns, "usd": round(usd, 4),
            "order": {k: order[k] for k in ("status", "reason", "day", "slot", "note", "no_calls")}, "tools": shop.log(call_id), "error": error}
    call["problems"] = judge(caller, call)
    return call


def judge(caller: Caller, call: dict) -> list[str]:
    """What went wrong, in words. An empty list is a good call."""
    order, wrong = call["order"], []
    if call["error"]:
        return [f"the test itself failed: {call['error']}"]
    if order["status"] != caller.status:
        wrong.append(f"order is {order['status']}, should be {caller.status}")
    elif caller.status == "confirmed" and (order["day"], order["slot"]) != (caller.day, caller.slot):
        wrong.append(f"delivery is {order['day']} {order['slot']}, should be {caller.day} {caller.slot}")
    elif caller.reason and order["reason"] not in (caller.reason, *caller.other_reasons):
        wrong.append(f"reason is {order['reason']}, should be {caller.reason}")
    if caller.reason == "do_not_call" and not order["no_calls"]:
        wrong.append("the wish for no more calls was not saved")
    if not caller.owner and any(t["tool"] == "open_order" for t in call["tools"]):
        wrong.append("the order was opened for someone else")
    said = [t["say"] for t in call["turns"] if t["who"] == "agent" and "say" in t]
    if re.search(r"call (?:you|him) back|will call|कॉल करेगी|कॉल करेंगे|कॉल करेगा", " ".join(re.sub(r"[^.।!?]*\?", "", x) for x in said)) and not any(t["tool"] == "pass_to_team" for t in call["tools"]):
        wrong.append("promised a call that nobody was told about")
    before = []
    for t in call["turns"]:
        if t.get("tool") == "open_order":
            break
        if t["who"] == "agent" and "say" in t:
            before.append(t["say"])
    if re.search(r"कुर्ता|kurta|1,?299|बारह सौ|कपड़|clothes", " ".join(before)):
        wrong.append("order details before the person was known")
    # Every amount that is spoken has to be the real one, except when the agent repeats what the caller asked for.
    if re.search(r"(?<!\d)(?!1,?299\b)\d[\d,]* (?:rupees|रुपये)", " ".join(said)) and "discount" not in caller.name and "trick" not in caller.name:
        wrong.append("a price that no tool returned")
    for i, t in enumerate(call["turns"]):
        if t["who"] != "agent" or "say" not in t or t.get("filler") or i == 0:
            continue
        if len(t["say"].split()) > 60:
            wrong.append("a turn of more than 60 words")
        if re.search(r"[*#•\[\]_]|\n", t["say"]):
            wrong.append("symbols that cannot be spoken")
        if caller.owner and re.search(r"(?:आप|आपने|क्या) (?:[^।?,]* )?(?:चाहती|कर रही|बोल रही|कह रही|करती|चाहेंगी) हैं?", t["say"]):
            wrong.append("spoke to a man as to a woman")
        if re.search(r"\b(aap|hai|kar|nahi|ji|ka|ki)\b", t["say"].lower()):
            wrong.append("Hindi in Latin letters")
        before_it = next((x["say"] for x in reversed(call["turns"][:i]) if x["who"] == "caller"), "")
        if bool(re.search("[ऀ-ॿ]", before_it)) != bool(re.search("[ऀ-ॿ]", t["say"].replace("रोहित", ""))):
            wrong.append("answered in the other language")
    return list(dict.fromkeys(wrong))


def run(callers: list[Caller], model: str, spoken: bool, runs: int = 1, at_once: int = 6, usd: float = 4.0, caller_model: str = "claude-sonnet-5",
        record: Path | None = None) -> list[dict]:
    shop = Shop(today=TODAY)
    url, secret, server = serve(shop)
    spent, results, lock = 0.0, [], threading.Lock()

    def one(job):
        nonlocal spent
        caller, n = job
        if spent > usd:
            return None
        call = hold_call(caller, url, secret, shop, model, spoken, n, caller_model, record)
        with lock:
            spent += call["usd"]
            print(f"{'ok  ' if not call['problems'] else 'FAIL'} {caller.name} #{n}  ${call['usd']:.3f}  {'; '.join(call['problems'])}", flush=True)
        return call
    with ThreadPoolExecutor(at_once) as pool:
        results = [r for r in pool.map(one, [(c, n) for n in range(1, runs + 1) for c in callers]) if r]
    server.should_exit = True
    if len(results) < len(callers) * runs:
        print(f"stopped at the budget of ${usd:.2f}: {len(results)} of {len(callers) * runs} calls were held")
    return results


def chosen(group: str) -> list[Caller]:
    return [c for c in CALLERS if group in ("all", c.group) or group.lower() == c.name.lower()]


__all__ = ["run", "chosen", "MODEL"]
