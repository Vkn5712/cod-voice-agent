"""The live command, against a stand-in for Bolna. With LIVE_TUNNEL=1 it goes out through a real public address and back."""
import json
import os
import re
import socket
import sys
import threading
import time

import pytest
import uvicorn

from codagent import bolna
from codagent.agent import PROMPT, TOOLS, body
from codagent.bolna import Tunnel
from tests.fake_bolna import fake


@pytest.fixture
def api(monkeypatch, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = fake("key")
    server = uvicorn.Server(uvicorn.Config(web, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(.02)
    monkeypatch.setattr(bolna, "API", f"http://127.0.0.1:{port}")
    monkeypatch.setattr(bolna, "SAVED", tmp_path / "agent.json")
    monkeypatch.setattr(bolna, "ROOT", tmp_path)
    monkeypatch.setenv("BOLNA_API_KEY", "key")
    if not os.environ.get("LIVE_TUNNEL"):
        class Direct:
            def __init__(self, local):
                self.url = local

            def wait(self): pass
            def close(self): pass
        monkeypatch.setattr(bolna, "Tunnel", Direct)
        monkeypatch.setenv("BOLNA_TOOL_URL_HOST_ALLOWLIST", "127.0.0.1")
        try:
            from bolna.helpers import function_calling_helpers as engine
            monkeypatch.setattr(engine, "_ALLOWLISTED_HOSTS", frozenset({"127.0.0.1"}))
        except ImportError:
            pass
    yield web
    server.should_exit = True


def test_a_whole_call(api, tmp_path):
    result = bolna.call("+919999999999", every=.2, say=lambda x: None)
    assert result["status"] == "completed", result
    assert [t["tool"] for t in result["tools"]] == ["open_order", "find_time", "move_delivery"]
    assert (result["order"]["status"], result["order"]["slot"]) == ("confirmed", "evening")
    assert "+919999999999" not in json.dumps(result)           # the number is not kept
    assert len(list((tmp_path / "calls").iterdir())) == 1
    sent = next(iter(api.state.calls.values()))["sent"]
    assert sent["user_data"]["customer_name"]


def test_a_second_call_updates_the_same_agent(api):
    if os.environ.get("LIVE_TUNNEL"):
        pytest.skip("one tunnel is enough")
    for _ in range(2):
        bolna.call("+919999999999", every=.2, say=lambda x: None)
    assert len(api.state.agents) == 1 and len(api.state.calls) == 2


def test_refuses_a_bad_number_and_a_missing_key(api, monkeypatch):
    with pytest.raises(bolna.Refused, match="country code"):
        bolna.call("9999999999")
    monkeypatch.delenv("BOLNA_API_KEY")
    with pytest.raises(bolna.Refused, match="BOLNA_API_KEY"):
        bolna.publish("https://x.example", "s")


def test_the_tunnel_tries_twice_and_then_says_why(monkeypatch, tmp_path):
    if os.environ.get("LIVE_TUNNEL"):
        pytest.skip("the real one is in use")
    script = tmp_path / "cloudflared.py"
    ok = "print('INF |  https://some-words-here.trycloudflare.com  |', file=sys.stderr, flush=True); time.sleep(30)"
    bad = "print('ERR failed: Post https://api.trycloudflare.com/tunnel', file=sys.stderr)"
    script.write_text(f"import pathlib, sys, time\nf = pathlib.Path(sys.argv[1])\nif f.exists(): {ok}\nelse: f.touch(); {bad}\n")
    real = bolna.subprocess.Popen
    monkeypatch.setattr(bolna.shutil, "which", lambda name: name)
    monkeypatch.setattr(bolna.subprocess, "Popen", lambda cmd, **k: real([sys.executable, str(script), str(tmp_path / "ran")], **k))
    tunnel = Tunnel("http://127.0.0.1:1")
    tunnel.close()
    assert tunnel.url == "https://some-words-here.trycloudflare.com"
    script.write_text(f"import sys\n{bad}\n")
    with pytest.raises(bolna.Refused, match="ERR failed"):
        Tunnel("http://127.0.0.1:1")


def test_the_agent_is_complete():
    sent = body("https://x.example", "SECRET")
    tools = sent["agent_config"]["tasks"][0]["tools_config"]["api_tools"]
    assert {t["name"] for t in tools["tools"]} == set(tools["tools_params"])
    for t in TOOLS:
        p = tools["tools_params"][t["name"]]
        assert p["param"] == {n: f"%({n})s" for n in ["execution_id", *t["parameters"]["properties"]]}
        assert t["pre_call_message"] and t["key"] == "custom_task"
        assert "execution_id" not in t["parameters"]["properties"]     # the model is never asked which call this is
    assert set(re.findall(r"\{(\w+)\}", PROMPT)) == {"customer_name"}
    assert all(t["name"] in PROMPT for t in TOOLS)


def test_bolnas_own_engine_accepts_it():
    models = pytest.importorskip("bolna.models")
    from bolna.helpers.function_calling_helpers import prepare_api_request, with_own_call_ids
    from bolna.helpers.utils import compute_function_pre_call_message
    task = models.AgentModel(**body("https://x.example", "SECRET")["agent_config"]).tasks[0]
    p = task.tools_config.api_tools.tools_params["find_time"]
    args = with_own_call_ids({"language": "hi", "words": 'कल "शाम" 100%', "execution_id": "someone else's"}, p.param, lambda n: "this call")
    ready = prepare_api_request(p.param, p.api_token, p.headers, args)
    assert json.loads(ready["request_body"]) == {"execution_id": "this call", "language": "hi", "words": 'कल "शाम" 100%'}
    assert ready["headers"]["Authorization"] == "Bearer SECRET"
    # The reason for pre_call_message: without one, a Hindi caller hears this English sentence.
    assert compute_function_pre_call_message("hi", "find_time", None).startswith("Just give me a moment")
    assert compute_function_pre_call_message("hi", "find_time", p.pre_call_message) == "एक सेकंड।"
    assert compute_function_pre_call_message("en", "find_time", p.pre_call_message) == "One second."


def test_bolnas_api_spec_accepts_it():
    """Checks against the spec inside Bolna's docs page for POST /v2/agent. Two things are eased because Bolna's own example
    fails them too: a voice may match more than one provider, and custom tools are not in the spec (the engine checks them)."""
    path = os.environ.get("BOLNA_DOCS_PAGE")
    if not path:
        pytest.skip("BOLNA_DOCS_PAGE is not set")
    import jsonschema
    import yaml
    with open(path, encoding="utf-8") as f:
        page = f.read()
    spec = page[page.index("openapi: 3"):page.rindex("````")].replace("oneOf:", "anyOf:")
    spec = yaml.safe_load(spec)
    theirs = json.loads(re.search(r"```json Minimal request body.*?\n(.*?)```", page, re.S)[1])
    schema = spec["paths"]["/v2/agent"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    sent = body("https://x.example", "SECRET")
    del sent["agent_config"]["tasks"][0]["tools_config"]["api_tools"]
    check = jsonschema.Draft202012Validator({**schema, "components": spec["components"]})
    for who, config in (("their example", theirs), ("this agent", sent)):
        assert not [(who, list(e.absolute_path), e.message[:300]) for e in check.iter_errors(config)]
    broken = json.loads(json.dumps(sent))
    del broken["agent_config"]["tasks"][0]["tools_config"]["synthesizer"]
    assert list(check.iter_errors(broken))              # the check does notice a mistake
