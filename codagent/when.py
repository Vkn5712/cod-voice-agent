"""Turns what a caller says about time ("परसों शाम को", "Saturday morning", "साढ़े पाँच बजे") into one delivery slot.

This is code and not the language model's job because a wrong date is the most expensive mistake this agent can make,
and code can be tested. When the words allow more than one reading it asks, it never guesses.
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

SLOTS = {  # name: (first hour, last hour, English, Hindi)
    "morning": (9, 12, "between 9 and 12 in the morning", "सुबह नौ से बारह बजे के बीच"),
    "afternoon": (12, 16, "between 12 and 4 in the afternoon", "दोपहर बारह से चार बजे के बीच"),
    "evening": (16, 20, "between 4 and 8 in the evening", "शाम चार से आठ बजे के बीच"),
}
DAYS_AHEAD = 7
WEEKDAYS = [("monday", "सोमवार"), ("tuesday", "मंगलवार"), ("wednesday", "बुधवार"), ("thursday", "गुरुवार"),
            ("friday", "शुक्रवार"), ("saturday", "शनिवार"), ("sunday", "रविवार")]
MONTHS = [("january", "जनवरी"), ("february", "फ़रवरी"), ("march", "मार्च"), ("april", "अप्रैल"), ("may", "मई"),
          ("june", "जून"), ("july", "जुलाई"), ("august", "अगस्त"), ("september", "सितंबर"), ("october", "अक्टूबर"),
          ("november", "नवंबर"), ("december", "दिसंबर")]
# Hindi numbers are irregular up to 99, so they are a list. Dates and hours need the first 31, prices need them all.
HINDI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस "
         "चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस "
         "इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन "
         "सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर "
         "पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे "
         "इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()
assert len(HINDI) == 100


def plain(text: str) -> str:
    """One spelling for each word: nukta, chandrabindu, case and punctuation differ between speech recognisers."""
    text = unicodedata.normalize("NFD", text.lower()).replace("\u093c", "")
    text = text.replace("ँ", "ं").replace("\u200d", "").replace("\u200c", "")
    text = text.translate({0x966 + i: str(i) for i in range(10)})
    text = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"(\d)\s*(?:a\.?m\.?)(?![a-z])", r"\1 am", re.sub(r"(\d)\s*(?:p\.?m\.?)(?![a-z])", r"\1 pm", text))
    text = re.sub(r"(\d)[:.](\d\d)\b", r"\1:\2", text)
    text = re.sub(r"[-–]", " ", text)
    return " " + " ".join(re.sub(r"[^\w\u0900-\u097f: ]", " ", text).split()) + " "


def _any(*words: str) -> str:
    return "(?:" + "|".join(sorted((re.escape(plain(w).strip()) for w in words), key=len, reverse=True)) + ")"


def _number_words() -> dict[str, int]:
    words = {plain(w).strip(): i for i, w in enumerate(HINDI[:32])}
    words |= {plain(w).strip(): n for w, n in {
        "पांच": 5, "छः": 6, "छै": 6, "छे": 6, "पन्द्रह": 15, "पंद्रा": 15, "अट्ठारह": 18, "अठाईस": 28, "ek": 1, "do": 2, "teen": 3, "char": 4,
        "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11,
        "barah": 12, "pandrah": 15, "bees": 20}.items()}
    english = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
               "eighteen nineteen twenty").split()
    words |= {w: i + 1 for i, w in enumerate(english)}
    ordinals = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
                "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
    words |= {w: i + 1 for i, w in enumerate(ordinals)}
    for i, (a, b) in enumerate(zip(english[:9], ordinals[:9])):
        words |= {f"twenty {a}": 21 + i, f"twenty {b}": 21 + i}
    return words | {"thirty": 30, "thirtieth": 30, "thirty one": 31, "thirty first": 31}


NUMBERS = _number_words()
NUM = r"(\d{1,2}|" + "|".join(sorted(map(re.escape, NUMBERS), key=len, reverse=True)) + ")"
TODAY = _any("today", "tonight", "आज", "aaj")
TOMORROW = _any("tomorrow", "कल", "kal", "टुमारो", "टुमॉरो")
DAY_AFTER = _any("day after tomorrow", "परसों", "परसो", "parson", "parso", "डे आफ्टर टुमारो")
IN_THREE = _any("नरसों", "तरसों", "narson", "tarson")
NEXT = _any("next", "अगले", "अगला", "agle", "agla", "नेक्स्ट")
WEEK = _any("week", "हफ्ते", "हफ़्ते", "हफ्ता", "सप्ताह", "hafte", "वीक")
DAY_NAMES = [_any(*names) for names in (
    ("monday", "सोमवार", "somvar", "somwar", "मंडे"), ("tuesday", "मंगलवार", "मंगल", "mangalvar", "mangalwar", "ट्यूसडे", "ट्यूज़डे"),
    ("wednesday", "बुधवार", "budhvar", "budhwar", "वेडनेसडे", "वेडनसडे"),
    ("thursday", "गुरुवार", "गुरूवार", "बृहस्पतिवार", "वीरवार", "guruvar", "guruwar", "थर्सडे"),
    ("friday", "शुक्रवार", "shukravar", "shukrawar", "फ्राइडे", "फ़्राईडे"), ("saturday", "शनिवार", "shanivar", "shaniwar", "सैटरडे", "सेटरडे"),
    ("sunday", "रविवार", "इतवार", "ravivar", "raviwar", "itvar", "itwar", "संडे", "सन्डे"))]
MONTH_NAMES = [_any(en, hi, en[:3]) if en != "may" else _any(en, hi) for en, hi in MONTHS]
PARTS = {
    "morning": _any("morning", "forenoon", "सुबह", "सवेरे", "subah", "मॉर्निंग"),
    "afternoon": _any("afternoon", "noon", "दोपहर", "dopahar", "dopehar", "आफ्टरनून"),
    "evening": _any("evening", "शाम", "shaam", "sham", "इवनिंग"),
    "night": _any("night", "tonight", "रात", "raat", "नाइट"),
}
NOT = _any("नहीं", "नही", "मत", "nahi", "nahin", "नो")
OCLOCK = _any("o clock", "oclock", "बजे", "baje", "am", "pm")
W, E = r"(?<=\s)", r"(?=\s)"


@dataclass(frozen=True)
class When:
    """Either a day and slot, or the reason there is none."""
    day: date | None = None
    slot: str | None = None
    hour: bool = False              # the caller named an hour, which is narrower than a slot
    problem: str | None = None      # no_day, no_time, two_days, two_times, too_soon, too_late, sunday, no_such_time, no_such_date


def _value(word: str) -> int:
    return int(word) if word.isdigit() else NUMBERS[word]


def _drop_refused(text: str) -> str:
    """"कल नहीं, परसों" and "not tomorrow, Friday": what is refused must not be read as what is wanted."""
    thing = "|".join([DAY_AFTER, TOMORROW, TODAY, IN_THREE, *DAY_NAMES, *PARTS.values()])
    text = re.sub(rf"{W}(?:{thing})(?: (?:को|ko|तो|to))? {NOT}{E}", " ", text)
    return " " + " ".join(re.sub(rf"{W}not (?:on |in the )?(?:{thing}){E}", " ", text).split()) + " "


def _days(text: str, today: date) -> tuple[set[date], str, bool]:
    """Every day that is named, the text without them, and whether a date was named that does not exist."""
    found, impossible = set(), False

    def take(pattern, day):
        nonlocal text, impossible

        def one(m):
            nonlocal impossible
            try:
                found.add(day(m))
            except ValueError:
                impossible = True
            return " "
        text = re.sub(rf"{W}{pattern}{E}", one, text)

    def dated(day_of_month: int, month: int | None = None) -> date:
        year, m = today.year, month or today.month
        if month is None and day_of_month < today.day:
            year, m = (year + 1, 1) if m == 12 else (year, m + 1)
        elif month is not None and date(year, m, day_of_month) < today:
            year += 1
        return date(year, m, day_of_month)

    for i, name in enumerate(MONTH_NAMES, 1):
        take(rf"{NUM}(?: of)? {name}", lambda m, i=i: dated(_value(m[1]), i))
        take(rf"{name}(?: the)? {NUM}", lambda m, i=i: dated(_value(m[1]), i))
    take(rf"{NUM} {_any('तारीख', 'tareekh', 'tarikh')}", lambda m: dated(_value(m[1])))
    take(rf"(?:on )?the {NUM}", lambda m: dated(_value(m[1])))
    take(rf"(?:in |after )?{NUM} {_any('days', 'day', 'दिन', 'din')}(?: {_any('later', 'बाद', 'baad', 'में', 'mein', 'के बाद', 'ke baad')})?",
         lambda m: today + timedelta(_value(m[1])))
    take(rf"(?:{NEXT} {WEEK}) (?:on )?(?:{'|'.join(DAY_NAMES)})", lambda m: _in_next_week(m[0], today))
    take(rf"(?:{'|'.join(DAY_NAMES)}) {NEXT} {WEEK}", lambda m: _in_next_week(m[0], today))
    take(DAY_AFTER, lambda m: today + timedelta(2))
    take(IN_THREE, lambda m: today + timedelta(3))
    take(TOMORROW, lambda m: today + timedelta(1))
    take(TODAY, lambda m: today)
    for i, name in enumerate(DAY_NAMES):
        take(rf"(?:{_any('next', 'this', 'coming', 'इस', 'is', 'अगले', 'agle', 'आने वाले')} )?{name}",
             lambda m, i=i: today + timedelta((i - today.weekday() - 1) % 7 + 1))
    return found, text, impossible


def _in_next_week(words: str, today: date) -> date:
    i = next(i for i, name in enumerate(DAY_NAMES) if re.search(rf"(?:^|\s){name}(?:\s|$)", words))
    return today - timedelta(today.weekday()) + timedelta(7 + i)


def _hours(text: str) -> list[float]:
    """Clock times, with Hindi's fractions: ढाई 2:30, डेढ़ 1:30, साढ़े पाँच 5:30, पौने छह 5:45, सवा छह 6:15."""
    hours = []

    def add(pattern, hour):
        nonlocal text
        text = re.sub(pattern, lambda m: (hours.append(hour(m)), " ")[1], text)

    add(rf"{W}{_any('साढ़े', 'साडे', 'sadhe', 'saadhe', 'half past')} {NUM}(?: {OCLOCK})?{E}", lambda m: _value(m[1]) + .5)
    add(rf"{W}{_any('पौने', 'paune', 'quarter to')} {NUM}(?: {OCLOCK})?{E}", lambda m: _value(m[1]) - .25)
    add(rf"{W}{_any('सवा', 'sava', 'quarter past')} {NUM}(?: {OCLOCK})?{E}", lambda m: _value(m[1]) + .25)
    add(rf"{W}{_any('ढाई', 'dhai')}(?: {OCLOCK})?{E}", lambda m: 2.5)
    add(rf"{W}{_any('डेढ़', 'dedh')}(?: {OCLOCK})?{E}", lambda m: 1.5)
    add(rf"{W}(\d{{1,2}}):(\d\d)(?: {OCLOCK})?{E}", lambda m: int(m[1]) + int(m[2]) / 60)
    add(rf"{W}{NUM} (?:से|se|to|and) {NUM}(?: {OCLOCK})?{E}", lambda m: (_value(m[1]) + _late(_value(m[2]), _value(m[1]))) / 2)
    add(rf"{W}{NUM} {OCLOCK}{E}", lambda m: _value(m[1]))
    add(rf"{W}(?:at|by|after|around|before) {NUM}{E}", lambda m: _value(m[1]))
    add(rf"{W}{NUM} (?:के |ke )?{_any('बाद', 'baad', 'तक', 'tak')}{E}", lambda m: _value(m[1]))
    return hours


def _late(end: float, start: float) -> float:
    return end + 12 if end < start else end


def _slot(text: str) -> tuple[str | None, str | None, bool]:
    parts = [p for p, words in PARTS.items() if re.search(rf"{W}{words}{E}", text)]
    if "night" in parts and "evening" in parts:
        parts.remove("night")
    hours = _hours(text)
    am, pm = re.search(rf"{W}am{E}", text), re.search(rf"{W}pm{E}", text)
    if len(parts) > 1:
        return None, "two_times", bool(hours)
    part = parts[0] if parts else None
    if not hours:
        return (None, "no_such_time", False) if part == "night" else (part, None if part else "no_time", False)
    slots = set()
    for h in hours:
        if h < 12 and (pm or part in ("afternoon", "evening", "night") or (not am and part is None and h < 9)):
            h += 12                         # "at 5" for a delivery is five in the evening
        if part == "morning" and h >= 12 and h < 13:
            h -= .01                        # "सुबह बारह बजे तक" is the end of the morning
        if part in ("evening", "night") and h == 20:
            h -= .01                        # "till eight" is the end of the evening
        slots.add(next((name for name, (a, b, *_) in SLOTS.items() if a <= h < b), None))
    if None in slots:
        return None, "no_such_time", True
    return (slots.pop(), None, True) if len(slots) == 1 else (None, "two_times", True)


def understand(words: str, today: date) -> When:
    text = _drop_refused(plain(words))
    days, rest, impossible = _days(text, today)
    if impossible:
        return When(problem="no_such_date")
    if len(days) > 1:
        return When(problem="two_days")
    slot, problem, hour = _slot(rest)
    if not days:
        return When(slot=slot, problem="no_day")
    day = days.pop()
    if day <= today:
        return When(problem="too_soon")
    if day > today + timedelta(DAYS_AHEAD):
        return When(problem="too_late")
    if day.weekday() == 6:
        return When(problem="sunday")
    return When(day, slot, hour, problem)


def hindi_number(n: int) -> str:
    """1299 as people say it: बारह सौ निन्यानवे, not एक हज़ार दो सौ निन्यानवे."""
    if n < 100:
        return HINDI[n]
    if n < 1000 or 1100 <= n < 2000:
        return f"{HINDI[n // 100]} सौ" + (f" {HINDI[n % 100]}" if n % 100 else "")
    if n < 100_000:
        return f"{HINDI[n // 1000]} हज़ार" + (f" {hindi_number(n % 1000)}" if n % 1000 else "")
    raise ValueError("no order costs this much")


def say_day(day: date, today: date, lang: str) -> str:
    near = {1: ("tomorrow", "कल"), 2: ("the day after tomorrow", "परसों")}.get((day - today).days)
    if lang == "hi":
        return (f"{near[1]}, " if near else "") + f"{WEEKDAYS[day.weekday()][1]}, {HINDI[day.day]} {MONTHS[day.month - 1][1]}"
    return (f"{near[0]}, " if near else "") + f"{WEEKDAYS[day.weekday()][0].title()}, {day.day} {MONTHS[day.month - 1][0].title()}"


def say_slot(slot: str, lang: str) -> str:
    return SLOTS[slot][3 if lang == "hi" else 2]
