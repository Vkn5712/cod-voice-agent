"""Puts the agent on Bolna and holds one real phone call with it.

The tool server runs on this computer for as long as the call lasts, behind a temporary cloudflared address with a new
secret for every run. Bolna does not sign its webhooks, so the result is read from its API and nothing has to trust an
incoming message.
"""
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

import httpx

from .agent import body
from .shop import DEMO, Shop
from .sim import ROOT, serve

API = os.environ.get("BOLNA_API", "https://api.bolna.ai")
SAVED = ROOT / ".bolna.json"
DONE = {"completed", "no-answer", "busy", "failed", "canceled", "stopped", "error", "balance-low"}


class Refused(RuntimeError):
    pass


def ask(method: str, path: str, sent: dict | None = None) -> dict:
    key = os.environ.get("BOLNA_API_KEY")
    if not key:
        raise Refused("set BOLNA_API_KEY first (Bolna dashboard, Developers, API keys)")
    r = httpx.request(method, API + path, json=sent, headers={"Authorization": f"Bearer {key}"}, timeout=30)
    if r.status_code >= 400:
        raise Refused(f"Bolna answered {r.status_code} to {method} {path}: {r.text[:300]}")
    return r.json()


def publish(url: str, secret: str) -> str:
    """Creates the agent the first time and updates that same agent afterwards."""
    saved = json.loads(SAVED.read_text()) if SAVED.exists() else {}
    if saved.get("api") == API:
        ask("PUT", f"/v2/agent/{saved['agent_id']}", body(url, secret))
        return saved["agent_id"]
    agent_id = ask("POST", "/v2/agent", body(url, secret))["agent_id"]
    SAVED.write_text(json.dumps({"api": API, "agent_id": agent_id}))
    return agent_id


class Tunnel:
    """A temporary public https address for a port of this computer."""

    def __init__(self, local: str):
        program = shutil.which("cloudflared")
        if not program:
            raise Refused("install cloudflared first (Windows: winget install Cloudflare.cloudflared), or pass --url with an address of your own")
        for _ in range(2):              # these free addresses now and then fail to come up
            self.url, words = self._start(program, local)
            if self.url:
                return
            self.close()
        raise Refused("cloudflared gave no address. Its last words:\n" + "\n".join(words[-6:]))

    def _start(self, program: str, local: str) -> tuple[str | None, list[str]]:
        self.process = subprocess.Popen([program, "tunnel", "--no-autoupdate", "--url", local], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                        text=True, encoding="utf-8", errors="replace")
        lines, seen, end = queue.Queue(), [], time.time() + 40
        threading.Thread(target=lambda: [lines.put(x) for x in self.process.stderr], daemon=True).start()
        while time.time() < end:
            try:
                seen.append(lines.get(timeout=1).strip())
            except queue.Empty:
                if self.process.poll() is not None:
                    break
                continue
            # Its error messages name api.trycloudflare.com, which is not our address.
            if found := re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", seen[-1]):
                return found[0], seen
        return None, seen

    def wait(self):
        """A new address takes a few seconds until the world can find it."""
        for _ in range(40):
            try:
                if httpx.get(self.url + "/health", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1.5)
        raise Refused(f"{self.url} never became reachable")

    def close(self):
        self.process.terminate()


def open_line(own_url: str | None, shop: Shop):
    """Tool server, public address, agent. Returns the agent's id and a function that closes everything."""
    local, secret, server = serve(shop)
    tunnel = None
    try:
        if not own_url:
            tunnel = Tunnel(local)
            tunnel.wait()
        agent_id = publish((own_url or tunnel.url).rstrip("/"), secret)
    except BaseException:
        server.should_exit = True
        if tunnel:
            tunnel.close()
        raise

    def close():
        server.should_exit = True
        if tunnel:
            tunnel.close()
    return agent_id, close


def call(number: str, name: str | None = None, own_url: str | None = None, every: float = 3, say=print) -> dict:
    if not re.fullmatch(r"\+[1-9]\d{7,14}", number):
        raise Refused("give the number with its country code, like +91 and ten digits, without spaces")
    shop = Shop()
    order_id = shop.add_order(**({"customer": name, "customer_en": name} if name else {}))
    agent_id, close = open_line(own_url, shop)
    try:
        # The agent takes no part in linking: this program knows which order the call is about.
        call_id = ask("POST", "/call", {"agent_id": agent_id, "recipient_phone_number": number,
                                        "user_data": {"customer_name": shop.order(order_id)["customer"]}})["execution_id"]
        shop.link(call_id, order_id)
        say(f"calling, id {call_id}")
        last, end = None, time.time() + 600
        while time.time() < end:
            seen = ask("GET", f"/executions/{call_id}")
            if seen["status"] != last:
                last = seen["status"]
                say(f"  {last}")
            if last in DONE:
                break
            time.sleep(every)
    finally:
        close()
    order = shop.order(order_id)
    result = {"status": last, "why_it_ended": seen.get("termination_reason"), "seconds": seen.get("conversation_duration"), "cost_cents": seen.get("total_cost"),
              "latency": seen.get("latency_data"), "order": {k: order[k] for k in ("status", "reason", "day", "slot", "note")},
              "tools": shop.log(call_id), "transcript": seen.get("transcript") or ""}
    folder = ROOT / "calls"                 # never committed: a real person speaks in it
    folder.mkdir(exist_ok=True)
    Path(folder / f"{secrets.token_hex(4)}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
