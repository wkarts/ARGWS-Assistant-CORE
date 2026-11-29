"""Local demo only: typed catalog, synthetic reads and human-reviewed internal records."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import os
import re
from threading import RLock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

TOKENS = re.compile(r"[A-Za-z0-9_-]{40,128}\Z")
CATALOG = {
    "escriture.work_queue_summary": ("escriture", "Totais fictícios da fila do Escriture."),
    "pige.enrollment_summary": ("pige", "Totais fictícios sobre matrículas."),
}
DATA = {
    ("demo-a", "escriture"): (3, 1, 6),
    ("demo-b", "escriture"): (1, 0, 2),
    ("demo-a", "pige"): (4, 2, 7),
    ("demo-b", "pige"): (0, 3, 1),
}
WRITE = "core.record_review"


@dataclass(frozen=True)
class Principal:
    tenant: str
    subject: str
    grants: frozenset[str]


BASE = frozenset({"escriture.read", "pige.read"})
ROLES = (
    ("CORE_DEMO_OPERATOR_TOKEN", Principal("demo-a", "operator", BASE | {"draft.create"})),
    ("CORE_DEMO_REVIEWER_TOKEN", Principal("demo-a", "reviewer", BASE | {"draft.review"})),
    ("CORE_DEMO_OTHER_TENANT_TOKEN", Principal("demo-b", "operator", BASE | {"draft.create"})),
)


def demo_environment():
    if os.getenv("CORE_MODE") != "demo":
        return {}
    credentials = {}
    for name, principal in ROLES:
        token = os.getenv(name, "")
        if not TOKENS.fullmatch(token) or token in credentials:
            raise ValueError("Configure três tokens sintéticos diferentes (40 a 128 caracteres).")
        credentials[token] = principal
    return credentials


class DraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Literal["core.record_review"]
    topic: Literal["escriture", "pige"]
    decision: Literal["revisar_fila", "revisar_resumo"]


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool


def create_app(credentials=None, clock=lambda: datetime.now(UTC)):
    credentials = demo_environment() if credentials is None else credentials
    entries = [(hashlib.sha256(token.encode("ascii")).digest(), principal)
               for token, principal in credentials.items()]
    drafts = {}
    lock = RLock()
    app = FastAPI(title="ARGWS Assistant CORE", version="0.1.0", redoc_url=None)

    @app.middleware("http")
    async def policy(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_payload(_request: Request, _error: RequestValidationError):
        return JSONResponse({"detail": "Parâmetros inválidos."}, status_code=422)

    def authenticated(authorization: Annotated[str | None, Header()] = None):
        scheme, separator, token = (authorization or "").partition(" ")
        principal = None
        if scheme.lower() == "bearer" and separator and TOKENS.fullmatch(token):
            candidate = hashlib.sha256(token.encode("ascii")).digest()
            for digest, identity in entries:
                if hmac.compare_digest(candidate, digest):
                    principal = identity
        if principal is None:
            raise HTTPException(401, "Autenticação inválida.", headers={"WWW-Authenticate": "Bearer"})
        return principal

    def require(session, grant):
        if grant not in session.grants:
            raise HTTPException(403, "Ação não permitida.")

    Session = Annotated[Principal, Depends(authenticated)]

    def scope(session, key):
        record = drafts.get(key)
        if not record or record["tenant"] != session.tenant or (
            record["creator"] != session.subject and "draft.review" not in session.grants
        ):
            raise HTTPException(404, "Rascunho não encontrado.")
        require(session, record["topic"] + ".read")
        return record

    def preview(record):
        status = record["status"]
        if status == "pending" and record["expires_at"] <= clock():
            status = "expired"
        return {**{name: record[name] for name in ("id", "topic", "decision")},
                "status": status, "expires_at": record["expires_at"].isoformat(),
                "external_write": False}

    @app.get("/health/live")
    def health():
        return {"status": "ok"}

    @app.get("/v1/tools")
    def catalog(session: Session):
        visible = [{"id": key, "mode": "read", "description": description}
                   for key, (topic, description) in CATALOG.items() if topic + ".read" in session.grants]
        if "draft.create" in session.grants:
            visible.append({"id": WRITE, "mode": "draft", "confirmation": "separate_human",
                            "side_effect": "demo_only"})
        return {"provider": "local-demo", "tools": visible}

    @app.get("/v1/read/{tool_id}")
    def read(tool_id: str, session: Session):
        if tool_id not in CATALOG:
            raise HTTPException(404, "Ferramenta não encontrada.")
        topic, _ = CATALOG[tool_id]
        require(session, topic + ".read")
        values = DATA.get((session.tenant, topic))
        if values is None:
            raise HTTPException(404, "Dados indisponíveis.")
        return {"tool": tool_id, "synthetic": True,
                "summary": dict(zip(("pending", "under_review", "resolved"), values))}

    @app.post("/v1/drafts", status_code=201)
    def new_draft(payload: DraftInput, session: Session):
        require(session, "draft.create")
        require(session, payload.topic + ".read")
        with lock:
            now = clock()
            for expired in [k for k, record in drafts.items() if record["expires_at"] <= now]:
                del drafts[expired]
            if len(drafts) >= 1000:
                raise HTTPException(429, "Limite de rascunhos atingido.")
            key = str(uuid4())
            record = {"id": key, "tenant": session.tenant, "creator": session.subject, "topic": payload.topic,
                      "decision": payload.decision, "status": "pending", "expires_at": now + timedelta(minutes=15)}
            drafts[key] = record
            return preview(record)

    @app.get("/v1/drafts/{key}")
    def open_preview(key: UUID, session: Session):
        with lock:
            return preview(scope(session, str(key)))

    @app.post("/v1/drafts/{key}/confirm")
    def confirm(key: UUID, payload: Confirmation, session: Session):
        require(session, "draft.review")
        if not payload.confirm:
            raise HTTPException(422, "Confirmação explícita é obrigatória.")
        with lock:
            record = scope(session, str(key))
            if record["creator"] == session.subject:
                raise HTTPException(403, "O revisor precisa ser outra pessoa.")
            if record["expires_at"] <= clock():
                raise HTTPException(409, "Rascunho expirado.")
            if record["status"] == "pending":
                record["status"] = "confirmed"
                record["reviewed_by"] = session.subject
            return {**preview(record), "effect": "demo_review_recorded"}

    return app


app = create_app()
