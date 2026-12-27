from datetime import date

import pytest

from codagent.when import HINDI, hindi_number, say_day, understand

MONDAY = date(2026, 12, 28)
M, A, E = "morning", "afternoon", "evening"


@pytest.mark.parametrize("words, day, slot", [
    ("कल सुबह", 29, M), ("परसों शाम को", 30, E), ("परसो शाम", 30, E), ("शनिवार को साढ़े पाँच बजे", 2, E), ("शनिवार को साड़े पांच बजे", 2, E),
    ("kal shaam 6 baje ke baad", 29, E), ("बुधवार दोपहर में", 30, A), ("दो दिन बाद सुबह", 30, M), ("2 जनवरी को शाम", 2, E),
    ("31 तारीख सुबह ग्यारह बजे", 31, M), ("ढाई बजे कल", 29, A), ("पौने बारह बजे कल", 29, M), ("कल शाम पाँच से सात बजे", 29, E),
    ("थर्सडे मॉर्निंग", 31, M), ("Saturday morning", 2, M), ("day after tomorrow at 5 pm", 30, E), ("tomorrow at 5", 29, E),
    ("the 31st in the morning", 31, M), ("Tomorrow evening by 8", 29, E), ("next Friday around noon", 1, A), ("twenty ninth december evening", 29, E),
    ("कल नहीं, परसों शाम", 30, E), ("not tomorrow, Friday evening", 1, E), ("शुक्रवार को चार बजे के बाद", 1, E), ("on the 31st at 12:30", 31, A),
])
def test_reads_a_day_and_a_slot(words, day, slot):
    w = understand(words, MONDAY)
    assert (w.day and w.day.day, w.slot, w.problem) == (day, slot, None)


@pytest.mark.parametrize("words, problem", [
    ("कल", "no_time"), ("शाम को", "no_day"), ("कल या परसों", "two_days"), ("tomorrow or Friday morning", "two_days"), ("कल सुबह या शाम", "two_times"),
    ("रविवार को", "sunday"), ("Sunday evening", "sunday"), ("आज ही भेज दो", "too_soon"), ("अगले हफ्ते मंगलवार सुबह", "too_late"),
    ("15 जनवरी सुबह", "too_late"), ("30 फरवरी", "no_such_date"), ("रात को नौ बजे कल", "no_such_time"), ("कल सुबह छह बजे", "no_such_time"),
    ("मुझे दो किताबें चाहिए", "no_day"), ("", "no_day"),
    ("कल शाम को मैं घर पर नहीं हूँ, परसों सुबह भेज दो", "two_days"),
])
def test_asks_when_it_cannot_be_sure(words, problem):
    assert understand(words, MONDAY).problem == problem


def test_every_answer_is_a_day_we_deliver_on():
    """Whatever is said, on whatever day: never today, never a Sunday, never more than a week ahead."""
    said = ["कल", "परसों", "Sunday", "सोमवार", "the 31st", "1 जनवरी", "five days later", "तीन दिन बाद", "next saturday", "the 5th"]
    for start in range(400):
        today = date.fromordinal(date(2027, 1, 1).toordinal() + start)
        for words in said:
            day = understand(words + " evening", today).day
            assert day is None or (1 <= (day - today).days <= 7 and day.weekday() != 6), (today, words)


def test_a_day_that_has_passed_this_month_means_next_month():
    assert understand("the 2nd in the morning", MONDAY).day == date(2027, 1, 2)
    assert understand("2 तारीख सुबह", date(2027, 1, 28)).day == date(2027, 2, 2)


def test_words_for_numbers():
    assert len(set(HINDI)) == 100
    assert hindi_number(1299) == "बारह सौ निन्यानवे"
    assert hindi_number(2450) == "दो हज़ार चार सौ पचास"
    assert hindi_number(1000) == "एक हज़ार"
    assert say_day(date(2026, 12, 30), MONDAY, "hi") == "परसों, बुधवार, तीस दिसंबर"
