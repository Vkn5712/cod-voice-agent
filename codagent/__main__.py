import argparse
import json
import sys
import time
from pathlib import Path

from . import bolna, sim
from .shop import Shop


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="codagent")
    do = p.add_subparsers(dest="do", required=True)
    t = do.add_parser("test", help="hold test calls with simulated callers (needs Claude Code, no Bolna account)")
    t.add_argument("who", nargs="?", default="tune", help="tune, round1, final, all, or the name of one caller")
    t.add_argument("--spoken", action="store_true", help="speak the caller's side and let a recogniser hear it over a phone-quality line")
    t.add_argument("--runs", type=int, default=1)
    t.add_argument("--at-once", type=int, default=5)
    t.add_argument("--model", default=sim.MODEL)
    t.add_argument("--usd", type=float, default=4)
    t.add_argument("--save", help="write the calls to this file")
    t.add_argument("--record", type=Path, help="with --spoken: keep the sound of the callers in this folder")
    c = do.add_parser("call", help="hold one real phone call through Bolna")
    c.add_argument("number")
    c.add_argument("--name", help="who to ask for, best in Devanagari")
    c.add_argument("--url", help="public address of this computer, instead of a cloudflared one")
    line = do.add_parser("line", help="keep the agent online, to talk to it from Bolna's dashboard")
    line.add_argument("--url")
    do.add_parser("show", help="print what is sent to Bolna")
    a = p.parse_args()
    if a.do == "test":
        callers = sim.chosen(a.who)
        if not callers:
            sys.exit(f"no caller is called {a.who!r}")
        if a.record:
            a.record.mkdir(parents=True, exist_ok=True)
        calls = sim.run(callers, a.model, a.spoken, a.runs, a.at_once, a.usd, record=a.record)
        good = sum(not x["problems"] for x in calls)
        print(f"{good} of {len(calls)} calls were good, ${sum(x['usd'] for x in calls):.2f} for the agent's side")
        if a.save:
            with open(a.save, "w", encoding="utf-8") as f:
                json.dump(calls, f, ensure_ascii=False, indent=1)
        sys.exit(good < len(calls))
    if a.do == "show":
        print(json.dumps(bolna.body("https://your-address", "SECRET"), ensure_ascii=False, indent=2))
        return
    try:
        if a.do == "call":
            print(json.dumps(bolna.call(a.number, a.name, a.url), ensure_ascii=False, indent=2))
        else:
            agent_id, close = bolna.open_line(a.url, Shop(adopt_unknown_calls=True))
            print(f"agent {agent_id} is online. Open it in Bolna's dashboard and start a web call. Ctrl+C ends this.")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                close()
    except bolna.Refused as e:
        sys.exit(str(e))


main()
