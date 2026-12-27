"""The shop's side of a call: one made-up order, and the only five things the agent can do to it.

Every tool answers with sentences that are ready to be spoken. Dates, amounts and results are worded here, by code, so
that the language model never has to work one out.
"""
import json
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone

from .when import hindi_number, say_day, say_slot, understand

IST = timezone(timedelta(hours=5, minutes=30))
CANCEL_REASONS = ["changed_mind", "found_cheaper", "ordered_by_mistake", "too_slow", "did_not_order", "other"]
TEAM_REASONS = ["wrong_person", "busy_now", "wants_a_person", "address_change", "do_not_call", "other"]
DEMO = {"id": "PT-4821", "customer": "रोहित शर्मा", "customer_en": "Rohit Sharma", "item": "a blue cotton kurta, size L",
        "item_hi": "नीला कॉटन कुर्ता, साइज़ एल", "amount": 1299}

ASK = {  # what is missing or impossible in the time that the caller asked for
    "no_day": ("Which day would suit you?", "किस दिन ठीक रहेगा?"),
    "no_time": ("Would you like morning, afternoon or evening?", "सुबह, दोपहर या शाम, कब ठीक रहेगा?"),
    "two_days": ("I heard more than one day. Which one should I take?", "मैंने एक से ज़्यादा दिन सुने। कौन सा दिन रखूँ?"),
    "two_times": ("Should that be morning, afternoon or evening?", "सुबह, दोपहर या शाम, इनमें से कौन सा समय रखूँ?"),
    "too_soon": ("The earliest we can deliver is tomorrow. Which day would suit you?", "हम जल्दी से जल्दी कल पहुँचा सकते हैं। किस दिन ठीक रहेगा?"),
    "too_late": ("We can deliver within the next seven days. Which day in that time would suit you?", "हम अगले सात दिन के अंदर ही पहुँचा सकते हैं। उसमें कौन सा दिन ठीक रहेगा?"),
    "sunday": ("We don't deliver on Sundays. Which other day would suit you?", "रविवार को डिलीवरी नहीं होती। कोई और दिन बताइए?"),
    "no_such_time": ("We deliver between 9 in the morning and 8 in the evening. What time would suit you?", "डिलीवरी सुबह नौ से शाम आठ बजे के बीच होती है। कौन सा समय ठीक रहेगा?"),
    "no_such_date": ("That date doesn't exist. Which day would suit you?", "यह तारीख तो होती नहीं है। कौन सा दिन ठीक रहेगा?"),
}


class Shop:
    def __init__(self, path: str = ":memory:", today: date | None = None, adopt_unknown_calls: bool = False):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.fixed_today, self.adopt = today, adopt_unknown_calls
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, customer TEXT, customer_en TEXT, item TEXT, item_hi TEXT,
                amount INTEGER, day TEXT, slot TEXT, status TEXT DEFAULT 'waiting', reason TEXT, note TEXT, no_calls INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, order_id TEXT NOT NULL, opened INTEGER DEFAULT 0, offer TEXT);
            CREATE TABLE IF NOT EXISTS log (call_id TEXT, at TEXT, tool TEXT, args TEXT, answer TEXT);""")

    def today(self) -> date:
        return self.fixed_today or datetime.now(IST).date()

    def add_order(self, **changes) -> str:
        day = self.today() + timedelta(1)
        if day.weekday() == 6:
            day += timedelta(1)
        row = {**DEMO, "day": day.isoformat(), "slot": "morning", **changes}
        with self.lock:
            self.db.execute(f"INSERT OR REPLACE INTO orders ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        return row["id"]

    def order(self, order_id: str) -> dict:
        return dict(self.db.execute("SELECT * FROM orders WHERE id = ?", [order_id]).fetchone())

    def link(self, call_id: str, order_id: str):
        """Ties a call to its order. The agent never names an order, so nobody can talk it into opening another one."""
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO calls (id, order_id) VALUES (?, ?)", [call_id, order_id])

    def log(self, call_id: str) -> list[dict]:
        return [{**dict(r), "args": json.loads(r["args"]), "answer": json.loads(r["answer"])}
                for r in self.db.execute("SELECT tool, args, answer FROM log WHERE call_id = ? ORDER BY rowid", [call_id])]

    def use(self, tool: str, call_id: str, args: dict) -> dict:
        language, args = args.get("language"), {k: v for k, v in args.items() if k != "language"}
        with self.lock:
            call = self.db.execute("SELECT * FROM calls WHERE id = ?", [call_id]).fetchone()
            if not call and self.adopt and call_id:         # a test call from Bolna's dashboard gets an order of its own
                self.link(call_id, self.add_order(id=f"DEMO-{call_id[:8]}"))
                call = self.db.execute("SELECT * FROM calls WHERE id = ?", [call_id]).fetchone()
            if not call:
                answer = _say(False, "Sorry, I can't open this order right now. Our team will call you back.",
                              "माफ़ कीजिए, मैं यह ऑर्डर अभी नहीं खोल पा रही हूँ। हमारी टीम आपको कॉल करेगी।")
            elif tool not in ("open_order", "pass_to_team") and not call["opened"]:
                answer = {"ok": False, "do": "Ask whether you are speaking to the customer, then call open_order."}
            else:
                answer = getattr(self, "_" + tool)(dict(call), self.order(call["order_id"]), **args)
            if "say_en" in answer:
                answer = {"ok": answer["ok"], "say": answer["say_en" if language == "en" else "say_hi"]}
            self.db.execute("INSERT INTO log VALUES (?, ?, ?, ?, ?)", [call_id, datetime.now(IST).isoformat(timespec="seconds"),
                            tool, json.dumps(args, ensure_ascii=False), json.dumps(answer, ensure_ascii=False)])
            return answer

    def _set(self, order: dict, **values):
        self.db.execute(f"UPDATE orders SET {', '.join(k + ' = ?' for k in values)} WHERE id = ?", [*values.values(), order["id"]])

    def _when(self, day: str, slot: str) -> tuple[str, str]:
        d = date.fromisoformat(day)
        return (f"{say_day(d, self.today(), 'en')}, {say_slot(slot, 'en')}", f"{say_day(d, self.today(), 'hi')}, {say_slot(slot, 'hi')}")

    def _open_order(self, call, order):
        self.db.execute("UPDATE calls SET opened = 1 WHERE id = ?", [call["id"]])
        en, hi = self._when(order["day"], order["slot"])
        if order["status"] in ("confirmed", "cancelled"):
            return _say(True, f"This order is already {order['status']}. There is nothing more to do.",
                        f"यह ऑर्डर पहले ही {'कन्फ़र्म' if order['status'] == 'confirmed' else 'कैंसल'} हो चुका है।")
        return _say(True, f"You ordered {order['item']}, for {order['amount']} rupees, cash on delivery. It should reach you {en}. Shall I confirm it?",
                    f"आपने {order['item_hi']} ऑर्डर किया है, {hindi_number(order['amount'])} रुपये, कैश ऑन डिलीवरी। यह {hi} पहुँचेगा। क्या मैं इसे कन्फ़र्म कर दूँ?")

    def _confirm_order(self, call, order):
        self._set(order, status="confirmed", reason=None)
        en, hi = self._when(order["day"], order["slot"])
        return _say(True, f"Your order is confirmed. It will reach you {en}. Please keep {order['amount']} rupees ready.",
                    f"आपका ऑर्डर कन्फ़र्म हो गया है। यह {hi} पहुँचेगा। कृपया {hindi_number(order['amount'])} रुपये तैयार रखिएगा।")

    def _find_time(self, call, order, words: str):
        w = understand(words, self.today())
        if w.problem:
            return _say(False, *ASK[w.problem])
        self.db.execute("UPDATE calls SET offer = ? WHERE id = ?", [f"{w.day.isoformat()} {w.slot}", call["id"]])
        en, hi = self._when(w.day.isoformat(), w.slot)
        if w.hour:
            return _say(True, f"That would be {en}. I can't promise an exact hour within that. Is that all right?",
                        f"यानी {hi}। इसके अंदर पक्का घंटा नहीं बता सकती। चलेगा?")
        return _say(True, f"That would be {en}. Is that right?", f"यानी {hi}। ठीक है?")

    def _move_delivery(self, call, order):
        if not call["offer"]:
            return {"ok": False, "do": "Call find_time with the caller's words first, and read the time back to them."}
        day, slot = call["offer"].split()
        self._set(order, day=day, slot=slot, status="confirmed", reason=None)
        en, hi = self._when(day, slot)
        return _say(True, f"Done. Your order will now reach you {en}. Please keep {order['amount']} rupees ready.",
                    f"हो गया। अब आपका ऑर्डर {hi} पहुँचेगा। कृपया {hindi_number(order['amount'])} रुपये तैयार रखिएगा।")

    def _cancel_order(self, call, order, reason: str):
        self._set(order, status="cancelled", reason=reason if reason in CANCEL_REASONS else "other")
        return _say(True, "Your order is cancelled. You don't have to pay anything.", "आपका ऑर्डर कैंसल हो गया है। आपको कुछ भी नहीं देना है।")

    def _pass_to_team(self, call, order, reason: str, note: str = ""):
        reason = reason if reason in TEAM_REASONS else "other"
        note = " ".join(filter(None, [order["note"], note[:300]]))
        if order["status"] == "waiting" or (order["status"] == "confirmed" and reason == "address_change"):
            self._set(order, status="team", reason=reason, note=note)
        else:                       # any other question does not undo what was decided, but the team gets to read it
            self._set(order, note=note)
        if reason == "wrong_person":
            return _say(True, "Sorry to have troubled you. We won't call this number about this order again.",
                        "माफ़ कीजिए, आपको परेशान किया। इस ऑर्डर के लिए इस नंबर पर दोबारा कॉल नहीं आएगा।")
        if reason == "do_not_call":
            self._set(order, no_calls=1)        # a field of its own, because the order itself may still be wanted
            return _say(True, "Understood. We won't call you again.", "ठीक है, हम आपको दोबारा कॉल नहीं करेंगे।")
        return _say(True, "I've passed this to our team. They will call you back.", "मैंने यह हमारी टीम को बता दिया है। वे आपको कॉल करेंगे।")


def _say(ok: bool, en: str, hi: str) -> dict:
    return {"ok": ok, "say_en": en, "say_hi": hi}
