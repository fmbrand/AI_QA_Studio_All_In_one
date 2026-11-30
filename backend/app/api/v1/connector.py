"""The MCP connector endpoint for a user's own Claude app, and the tokens that connect it."""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.common import ok
from app.services import connector

router = APIRouter(tags=["connector"])
_bearer = HTTPBearer(auto_error=False)
MAX_BODY = 1_000_000


class TokenIn(BaseModel):
    name: str = Field(default="Claude", min_length=1, max_length=120)


@router.get("/me/connector-tokens")
def list_tokens(user: CurrentUser, db: DB) -> dict:
    """Your Claude connections (never the tokens)."""
    return ok([connector.token_out(t) for t in connector.list_tokens(db, user)])


@router.post("/me/connector-tokens", status_code=status.HTTP_201_CREATED)
def create_token(body: TokenIn, user: CurrentUser, db: DB) -> dict:
    """Returns the token once. Claude then acts as you, with your project roles."""
    t, raw = connector.create_token(db, user, body.name)
    db.commit()
    return ok({**connector.token_out(t), "token": raw})


@router.delete("/me/connector-tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_token(token_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    connector.revoke_token(db, user, token_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/mcp", include_in_schema=False)
async def mcp(
    request: Request, db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Response:
    """MCP Streamable HTTP (stateless, JSON responses). Accepts connector tokens only, never a sign-in JWT."""
    origin = request.headers.get("origin")
    if origin and origin not in get_settings().cors_origins:  # DNS-rebinding guard required by the MCP spec
        raise AppError(403, "forbidden", "Origin not allowed")
    if credentials is None or not credentials.credentials.startswith(connector.TOKEN_PREFIX):
        raise AppError(401, "unauthorized", "Use a connector token from Settings > Connect Claude",
                       headers={"WWW-Authenticate": "Bearer"})  # fmt: skip
    user = connector.token_user(db, credentials.credentials)
    db.commit()  # last_used_at
    body = await request.body()
    if len(body) > MAX_BODY:
        raise AppError(413, "too_large", "Request too large")
    try:
        message = json.loads(body)
    except ValueError:
        return _json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
    reply = connector.handle(db, user, message)
    if reply is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return _json(reply)


@router.get("/mcp", include_in_schema=False)
@router.delete("/mcp", include_in_schema=False)
def mcp_other() -> Response:
    """No server-initiated stream and no sessions in this stateless server."""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"})


def _json(payload: dict) -> Response:
    return Response(json.dumps(payload, default=str), media_type="application/json")
