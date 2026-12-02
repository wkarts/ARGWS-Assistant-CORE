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
from fastapi.responses import JSONResponse, FileResponse
from pathlib import Path
from collections import deque
from core.contracts import ApplicationContract, HostRead, Empty, Summary, example_contract, host_catalogs
from core.host_auth import configuration, decode, validate_policy
from core.registry import configured_registry
from core.state import State
import sqlite3
from core.knowledge import fixtures, retrieve, configured_provider, operational_articles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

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
    app: str = ""
    scope: str = ""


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


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=600)


def create_app(credentials=None, clock=lambda: datetime.now(UTC), *, contracts=None, reads=None,
               action_policy=None, articles=None, provider=None, hosts=None, state=None, registry=None):
    defaults = contracts is None
    contracts = ({item.app: item for item in (example_contract("escriture", "Escriture", "grid"),
                                             example_contract("pige", "PIGE360", "circle"))} if defaults else dict(contracts))
    if reads is None:
        reads = {(name, "summary"): HostRead(Empty, Summary,
                 lambda tenant, _payload, name=name: dict(zip(("pending", "under_review", "resolved"), DATA[(tenant, name)])))
                 for name in contracts if defaults}
    else:
        reads = dict(reads)
    for name, contract in contracts.items():
        if not isinstance(contract, ApplicationContract) or contract.app != name or len({x.id for x in contract.actions}) != len(contract.actions):
            raise ValueError("Contrato ou IDs de ação inválidos.")
        for action in contract.actions:
            binding = reads.get((name, action.id))
            if action.execution == "host":
                if binding is not None:
                    raise ValueError("Metadados do host não podem receber um executor Core.")
                continue
            if action.mode == "read" and (binding is None or binding.parameters.model_json_schema() != action.input_schema
                                         or binding.result.model_json_schema() != action.output_schema
                                         or not isinstance(binding.parameters.model_validate(action.example), binding.parameters)):
                raise ValueError("Ação de leitura sem vínculo tipado.")
            if action.mode == "draft" and (not defaults or action.id != "record_review"):
                raise ValueError("Apenas a revisão sintética local de rascunho é suportada nesta versão.")
    articles = tuple(fixtures() if defaults and articles is None else (articles or ()))
    explicit_policy = {key: frozenset(value) for key, value in (action_policy or {}).items()}

    credentials = demo_environment() if credentials is None else credentials
    entries = [(hashlib.sha256(token.encode("ascii")).digest(), principal)
               for token, principal in credentials.items()]
    hosts = validate_policy(hosts or {})
    native_catalogs = registry.contracts if registry is not None else (host_catalogs() if defaults else contracts)
    used_tokens = {}
    drafts = {}
    lock = RLock()
    app = FastAPI(title="Assistant Core", version="0.2.0", redoc_url=None)

    @app.middleware("http")
    async def policy(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_payload(_request: Request, _error: RequestValidationError):
        return JSONResponse({"detail": "Parâmetros inválidos."}, status_code=422)

    def authenticated(request: Request, authorization: Annotated[str | None, Header()] = None):
        scheme, separator, token = (authorization or "").partition(" ")
        principal = None
        if scheme.lower() == "bearer" and separator and TOKENS.fullmatch(token):
            candidate = hashlib.sha256(token.encode("ascii")).digest()
            for digest, identity in entries:
                if hmac.compare_digest(candidate, digest):
                    principal = identity
        if principal is None and scheme.lower() == "bearer" and separator and hosts:
            now = int(clock().timestamp())
            decoded = decode(token, hosts, now)
            if decoded:
                claims, grants = decoded
                scope = claims["scope"]
                native_routes = {
                    ("GET", "/v1/contracts"): "catalog",
                    ("POST", f'/v1/knowledge/{claims["iss"]}/answer'): "knowledge",
                }
                expected_scope = native_routes.get((request.method, request.url.path))
                match = re.fullmatch(r"/v1/(?:actions|authorizations)/([a-z][a-z0-9_]{0,39})/([a-z][a-z0-9_]{0,39})", request.url.path)
                if match and request.method == "POST" and match[1] == claims["iss"]:
                    expected_scope = "action:" + match[2]
                allowed = expected_scope == scope and scope in grants
                if state is not None:
                    try:
                        result = state.accept(claims, now, allowed)
                    except sqlite3.Error:
                        raise HTTPException(503, "Estado de autorização indisponível.") from None
                    if result != "accepted":
                        status = {"denied": 403, "replay": 401, "limit": 429}[result]
                        raise HTTPException(status, "Autenticação ou ação recusada.")
                else:
                    if not allowed:
                        raise HTTPException(403, "Ação não permitida.")
                    with lock:
                        for key in [item for item, exp in used_tokens.items() if exp <= now]:
                            del used_tokens[key]
                        key = (claims["iss"], claims.get("installation", ""), claims["jti"])
                        if key in used_tokens:
                            raise HTTPException(401, "Autenticação inválida.")
                        if len(used_tokens) >= 10000:
                            raise HTTPException(429, "Limite de autenticação atingido.")
                        used_tokens[key] = claims["exp"]
                principal = Principal(claims["tenant"], claims["sub"], grants, claims["iss"], scope)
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

    events = deque(maxlen=1000)

    def permitted(session, name, action):
        if session.app:
            if session.app != name:
                return False
            if action == "knowledge":
                return "knowledge" in session.grants
            return "action:" + action in session.grants
        explicit = (session.tenant, session.subject, name)
        if explicit in explicit_policy:
            return action in explicit_policy[explicit]
        if not defaults or name not in contracts:
            return False
        return name + ".read" in session.grants and (
            action in {"summary", "knowledge"} or (action == "record_review" and "draft.create" in session.grants)
        )

    @app.get("/panel", include_in_schema=False)
    def panel():
        return FileResponse(Path(__file__).with_name("panel.html"), headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
        })

    @app.get("/panel.js", include_in_schema=False)
    def panel_script():
        return FileResponse(Path(__file__).with_name("panel.js"), media_type="text/javascript")

    @app.get("/panel.css", include_in_schema=False)
    def panel_style():
        return FileResponse(Path(__file__).with_name("panel.css"), media_type="text/css")

    @app.get("/v1/contracts")
    def specifications(session: Session):
        visible_contracts = native_catalogs if session.app else contracts
        return {"contract_version": "1.0", "apps": [
            contract.model_dump(exclude={"actions"}) | {"knowledge": permitted(session, name, "knowledge"), "actions": [action for action in contract.actions
                  if permitted(session, name, action.id)]}
            for name, contract in visible_contracts.items()
            if permitted(session, name, "knowledge") or any(permitted(session, name, action.id) for action in contract.actions)]}

    @app.post("/v1/authorizations/{name}/{action_id}")
    def authorize(name: str, action_id: str, payload: Empty, session: Session):
        """Authorize exactly one host action using a fresh action-scoped token.

        Payload, previews, confirmation and atomic execution stay inside the host.
        A catalog token can never invoke this endpoint.
        """
        if not session.app or session.app != name or session.scope != "action:" + action_id:
            raise HTTPException(403, "Autorização server-to-server obrigatória.")
        spec = native_catalogs.get(name)
        action = next((item for item in spec.actions if item.id == action_id), None) if spec else None
        if action is None or action.execution != "host" or not permitted(session, name, action_id):
            raise HTTPException(403, "Ação não publicada ou não autorizada.")
        if action.mode == "write" and state is None:
            raise HTTPException(503, "Operações exigem estado de autorização persistente.")
        return {"contract_version": "1.0", "app": name, "action": action_id,
                "authorized": True, "execution": "host", "mode": action.mode,
                "confirmation": action.confirmation}

    @app.post("/v1/actions/{name}/{action_id}")
    def run_read(name: str, action_id: str, payload: dict, session: Session):
        visible_contracts = native_catalogs if session.app else contracts
        action = next((a for a in visible_contracts[name].actions if a.id == action_id), None) if name in visible_contracts else None
        if action is None:
            raise HTTPException(404, "Ação desconhecida.")
        if not permitted(session, name, action_id):
            raise HTTPException(403, "Ação não permitida.")
        if action.execution == "host":
            raise HTTPException(409, "A ação é executada no backend do aplicativo de origem.")
        if action.mode != "read":
            raise HTTPException(409, "Ação exige rascunho e revisão explícita.")
        binding = reads[(name, action_id)]
        try:
            params = binding.parameters.model_validate(payload)
        except ValidationError:
            raise HTTPException(422, "Parâmetros inválidos.") from None
        try:
            result = binding.result.model_validate(binding.handler(session.tenant, params))
        except KeyError:
            raise HTTPException(404, "Dados indisponíveis.") from None
        with lock:
            events.append((clock(), session.tenant, session.subject, name, action_id, "read"))
        return {"data": result, "synthetic": defaults}

    @app.post("/v1/knowledge/{name}/answer")
    def answer(name: str, payload: Question, session: Session):
        if name not in (native_catalogs if session.app else contracts) or not permitted(session, name, "knowledge"):
            raise HTTPException(403, "Base de conhecimento não autorizada.")
        candidates = retrieve(articles, name, session.tenant, payload.question)
        if not candidates:
            return {"answer": "Não encontrei uma fonte aprovada para esta pergunta.", "sources": [], "provider": "local"}
        text = "\n\n".join(item.text for item in candidates)
        source_type = "local"
        if provider is not None and all(item.provider_allowed and not item.tenant for item in candidates):
            try:
                text = provider([{"id": item.id, "revision": item.revision, "text": item.text} for item in candidates])
                source_type = "openai"
            except (OSError, ValueError, TypeError):
                pass  # fail to verified local excerpts; do not surface request/credential details
        return {"answer": text, "sources": [{"id": item.id, "title": item.title, "revision": item.revision}
                                             for item in candidates], "provider": source_type}

    @app.get("/health/live")
    def health():
        return {"status": "ok"}

    @app.get("/health/ready")
    def readiness():
        if not hosts or state is None:
            raise HTTPException(503, "Configure hosts e estado persistente para operação.")
        try:
            with state.connect() as db:
                db.execute("SELECT 1 FROM nonce LIMIT 1")
        except sqlite3.Error:
            raise HTTPException(503, "Estado indisponível.") from None
        return {"status": "ready", "contract_version": "1.0"}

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
        if not permitted(session, topic, "summary"):
            raise HTTPException(403, "Ação não permitida.")
        values = DATA.get((session.tenant, topic))
        if values is None:
            raise HTTPException(404, "Dados indisponíveis.")
        return {"tool": tool_id, "synthetic": True,
                "summary": dict(zip(("pending", "under_review", "resolved"), values))}

    @app.post("/v1/drafts", status_code=201)
    def new_draft(payload: DraftInput, session: Session):
        require(session, "draft.create")
        if not permitted(session, payload.topic, "record_review"):
            raise HTTPException(403, "Ação não permitida.")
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


state_path = os.getenv("CORE_STATE_FILE")
app = create_app(provider=configured_provider(), hosts=configuration(), state=State(state_path) if state_path else None,
                 registry=configured_registry(os.getenv("CORE_CONTRACTS_FILE")),
                 articles=fixtures() if os.getenv('CORE_MODE') == 'demo' else operational_articles(os.getenv('CORE_KNOWLEDGE_FILE')))
