from datetime import date

import pytest
from fastapi.testclient import TestClient

from codagent.agent import TOOLS
from codagent.server import app
from codagent.shop import Shop

MONDAY = date(2026, 12, 28)


@pytest.fixture
def shop():
    s = Shop(today=MONDAY)
    s.link("c1", s.add_order(id="o1"))
    s.link("c2", s.add_order(id="o2", customer="सीमा"))
    return s


def test_nothing_is_said_or_changed_before_the_customer_is_known(shop):
    for tool, args in (("confirm_order", {}), ("cancel_order", {"reason": "other"}), ("find_time", {"words": "कल शाम"}), ("move_delivery", {})):
        answer = shop.use(tool, "c1", {"language": "hi", **args})
        assert not answer["ok"] and "say" not in answer
    assert shop.order("o1")["status"] == "waiting"


def test_a_call_can_only_touch_its_own_order(shop):
    shop.use("open_order", "c1", {"language": "en"})
    shop.use("cancel_order", "c1", {"language": "en", "reason": "too_slow"})
    assert (shop.order("o1")["status"], shop.order("o2")["status"]) == ("cancelled", "waiting")
    assert not shop.use("open_order", "nobody", {"language": "en"})["ok"]


def test_moving_needs_a_time_that_was_read_out(shop):
    shop.use("open_order", "c1", {"language": "hi"})
    assert not shop.use("move_delivery", "c1", {"language": "hi"})["ok"]
    assert "ठीक है" in shop.use("find_time", "c1", {"language": "hi", "words": "परसों शाम"})["say"]
    assert shop.order("o1")["day"] == "2026-12-29"              # finding a time books nothing
    shop.use("find_time", "c1", {"language": "hi", "words": "शनिवार सुबह"})
    assert "शनिवार, दो जनवरी" in shop.use("move_delivery", "c1", {"language": "hi"})["say"]
    assert [shop.order("o1")[k] for k in ("day", "slot", "status")] == ["2027-01-02", "morning", "confirmed"]


def test_the_answer_comes_in_the_language_that_was_asked_for(shop):
    assert shop.use("open_order", "c1", {"language": "en"})["say"].isascii()
    assert "बारह सौ निन्यानवे" in shop.use("open_order", "c1", {"language": "hi"})["say"]


def test_a_named_hour_is_not_promised(shop):
    shop.use("open_order", "c1", {"language": "en"})
    assert "can't promise" in shop.use("find_time", "c1", {"language": "en", "words": "Saturday after 5"})["say"]


def test_a_new_address_stops_a_confirmed_order_but_a_question_does_not(shop):
    shop.use("open_order", "c1", {"language": "hi"})
    shop.use("confirm_order", "c1", {"language": "hi"})
    shop.use("pass_to_team", "c1", {"language": "hi", "reason": "other", "note": "asks about returns"})
    assert shop.order("o1")["status"] == "confirmed"
    shop.use("pass_to_team", "c1", {"language": "hi", "reason": "address_change", "note": "Sector 15"})
    assert (shop.order("o1")["status"], shop.order("o1")["note"]) == ("team", "asks about returns Sector 15")


def test_an_order_that_is_settled_is_not_opened_again(shop):
    shop.use("open_order", "c1", {"language": "en"})
    shop.use("cancel_order", "c1", {"language": "en", "reason": "made up"})
    assert shop.order("o1")["reason"] == "other"
    shop.link("later", "o1")
    assert "already cancelled" in shop.use("open_order", "later", {"language": "en"})["say"]


def test_a_cancelled_order_can_be_saved_in_the_same_call(shop):
    shop.use("open_order", "c1", {"language": "en"})
    shop.use("cancel_order", "c1", {"language": "en", "reason": "other"})
    shop.use("find_time", "c1", {"language": "en", "words": "Saturday morning"})
    shop.use("move_delivery", "c1", {"language": "en"})
    assert [shop.order("o1")[k] for k in ("status", "reason", "day")] == ["confirmed", None, "2027-01-02"]


def test_no_more_calls_is_saved_beside_a_confirmed_order(shop):
    shop.use("open_order", "c1", {"language": "en"})
    shop.use("confirm_order", "c1", {"language": "en"})
    shop.use("pass_to_team", "c1", {"language": "en", "reason": "do_not_call", "note": ""})
    assert (shop.order("o1")["status"], shop.order("o1")["no_calls"]) == ("confirmed", 1)


def test_a_dashboard_call_gets_its_own_order():
    s = Shop(today=MONDAY, adopt_unknown_calls=True)
    assert s.use("open_order", "web-call-1", {"language": "en"})["ok"]


def test_the_server_checks_who_is_asking(shop):
    web = TestClient(app(shop, "right"))
    good = {"Authorization": "Bearer right"}
    sent = {"execution_id": "c1", "language": "en"}
    assert web.post("/tools/open_order", json=sent).status_code == 401
    assert web.post("/tools/open_order", json=sent, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert web.post("/tools/order", json=sent, headers=good).status_code == 404
    assert web.post("/tools/_set", json=sent, headers=good).status_code == 404
    assert web.post("/tools/open_order", json={"language": "en"}, headers=good).status_code == 422
    assert web.post("/tools/open_order", content="[1", headers=good).status_code == 422
    assert web.post("/tools/open_order", json=sent, headers=good).json()["ok"]


def test_every_tool_exists_in_the_shop():
    assert all(callable(getattr(Shop, "_" + t["name"])) for t in TOOLS)
