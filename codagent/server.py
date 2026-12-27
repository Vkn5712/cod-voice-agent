"""The web address that Bolna calls when the agent uses a tool."""
import hmac

from fastapi import FastAPI, Header, HTTPException, Request

from .agent import TOOLS
from .shop import Shop

ARGS = {t["name"]: list(t["parameters"]["properties"]) for t in TOOLS}


def app(shop: Shop, secret: str) -> FastAPI:
    web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @web.get("/health")
    def health():
        return {"ok": True}

    @web.post("/tools/{tool}")
    async def use(tool: str, request: Request, authorization: str = Header("")):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
            raise HTTPException(401)
        if tool not in ARGS:
            raise HTTPException(404)
        try:
            sent = await request.json()
            args = {name: str(sent[name]) for name in ARGS[tool]}
            call_id = str(sent["execution_id"])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(422) from None
        return shop.use(tool, call_id, args)
    return web
