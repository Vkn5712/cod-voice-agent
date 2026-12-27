"""A stand-in for Bolna's API, for testing the live command without an account.

It takes a "call" by using the agent's tools over the address that it was given. Where Bolna's open-source engine is
installed, the engine's own code checks the agent and sends the requests, so a config that Bolna's code would refuse
fails here too. It is not Bolna: it has no voice, no recogniser and no language model.
"""
import asyncio
import threading
import time
import uuid

import httpx
from fastapi import FastAPI, Header, HTTPException, Request

try:
    from bolna.helpers.function_calling_helpers import trigger_api, with_own_call_ids
    from bolna.models import AgentModel
except ImportError:
    trigger_api = AgentModel = None

STEPS = [("open_order", {}), ("find_time", {"words": "परसों शाम को"}), ("move_delivery", {})]


def fake(key: str) -> FastAPI:
    web, agents, calls = FastAPI(), {}, {}
    web.state.agents, web.state.calls = agents, calls

    def check(authorization):
        if authorization != f"Bearer {key}":
            raise HTTPException(401)

    def accept(body):
        if AgentModel:
            AgentModel(**body["agent_config"])
        if not body["agent_prompts"]["task_1"]["system_prompt"]:
            raise HTTPException(400)
        return body

    @web.post("/v2/agent", status_code=201)
    async def create(request: Request, authorization: str = Header("")):
        check(authorization)
        agent_id = str(uuid.uuid4())
        agents[agent_id] = accept(await request.json())
        return {"agent_id": agent_id, "state": "created"}

    @web.put("/v2/agent/{agent_id}")
    async def update(agent_id: str, request: Request, authorization: str = Header("")):
        check(authorization)
        if agent_id not in agents:
            raise HTTPException(404)
        agents[agent_id] = accept(await request.json())
        return {"agent_id": agent_id, "status": "updated"}

    @web.post("/call")
    async def call(request: Request, authorization: str = Header("")):
        check(authorization)
        sent = await request.json()
        call_id = str(uuid.uuid4())
        calls[call_id] = {"id": call_id, "status": "queued", "sent": sent, "answers": []}
        threading.Thread(target=hold, args=[calls[call_id], agents[sent["agent_id"]]], daemon=True).start()
        return {"message": "done", "status": "queued", "execution_id": call_id}

    @web.get("/executions/{call_id}")
    def execution(call_id: str, authorization: str = Header("")):
        check(authorization)
        return {k: v for k, v in calls[call_id].items() if k not in ("sent", "answers")}
    return web


def hold(call: dict, agent: dict):
    params = agent["agent_config"]["tasks"][0]["tools_config"]["api_tools"]["tools_params"]
    time.sleep(1)
    call["status"] = "in-progress"
    try:
        for tool, args in STEPS:
            args = {"language": "hi", **args, "execution_id": "whatever the model wrote"}
            p = params[tool]
            if trigger_api:
                args = with_own_call_ids(args, p["param"], lambda name: call["id"] if name == "execution_id" else "")
                r = asyncio.run(trigger_api(p["url"], p["method"].lower(), p["param"], p["api_token"], p["headers"], {}, call["id"],
                                            return_response_metadata=True, called_fun=tool, arguments=args))
                call["answers"].append(str(r["body"]))
            else:
                args["execution_id"] = call["id"]
                filled = {k: v % args for k, v in p["param"].items()}
                call["answers"].append(httpx.request(p["method"], p["url"], json=filled, headers={"Authorization": p["api_token"]}, timeout=10).text)
        call.update(status="completed", conversation_duration=42, total_cost=9, transcript="assistant: नमस्ते!\nuser: परसों शाम को\n",
                    termination_reason="agent_hangup", latency_data={"time_to_first_audio": 900})
    except Exception as e:
        call.update(status="error", termination_reason=repr(e))
