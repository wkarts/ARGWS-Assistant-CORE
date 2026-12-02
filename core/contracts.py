"""Host-owned registration. A publication contract is metadata, not authorization."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal

ID = r"^[a-z][a-z0-9_]{0,39}$"


class ActionContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=ID)
    label: str = Field(min_length=1, max_length=80)
    mode: Literal["read", "draft", "write"]
    input_schema: dict
    output_schema: dict
    example: dict
    execution: Literal["core", "host"] = "core"
    confirmation: Literal["none", "required"] = "none"

    @model_validator(mode="after")
    def write_boundary(self):
        if self.mode == "write" and (self.execution != "host" or self.confirmation != "required"):
            raise ValueError("Escrita exige executor do host e confirmação explícita.")
        return self


class ApplicationContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    contract_version: Literal["1.0"]
    app: str = Field(pattern=ID)
    name: str = Field(min_length=1, max_length=80)
    avatar: Literal["circle", "spark", "grid"] = "spark"
    actions: tuple[ActionContract, ...] = Field(min_length=1, max_length=30)


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftExample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["revisar_fila", "revisar_resumo"]


class Summary(BaseModel):
    pending: int
    under_review: int
    resolved: int


class Preview(BaseModel):
    id: str
    status: str
    external_write: Literal[False]


@dataclass(frozen=True)
class HostRead:
    parameters: type[BaseModel]
    result: type[BaseModel]
    handler: Callable


def example_contract(app, name, avatar):
    return ApplicationContract(contract_version="1.0", app=app, name=name, avatar=avatar, actions=(
        ActionContract(id="summary", label="Consultar resumo", mode="read",
                       input_schema=Empty.model_json_schema(), output_schema=Summary.model_json_schema(), example={}),
        ActionContract(id="record_review", label="Preparar revisão", mode="draft",
                       input_schema=DraftExample.model_json_schema(), output_schema=Preview.model_json_schema(),
                       example={"decision": "revisar_fila"}),
    ))


class EnrollmentCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft: int = Field(ge=0)
    active: int = Field(ge=0)
    suspended: int = Field(ge=0)


class DocumentCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    students_pending: int = Field(ge=0)
    documents_pending: int = Field(ge=0)
    scanned_students: int = Field(ge=0)
    truncated: bool


class PigeSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["pige360"]
    enrollments: EnrollmentCounts | None = None
    documents: DocumentCounts | None = None


class FiscalSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    awaiting_xml: int = Field(ge=0)
    versions_pending_review: int = Field(ge=0)
    incomplete_coverage: bool


class BookkeepingPreview(FiscalSummary):
    eligible_for_review: int = Field(ge=0)
    external_write: Literal[False]


class ChargeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_cents: int = Field(strict=True, ge=1, le=10_000_000)
    due_on: date


class ChargePreview(ChargeInput):
    currency: Literal["BRL"]
    simulated: Literal[True]
    external_write: Literal[False]


class OperationReference(BaseModel):
    """Shared host receipt; application-specific preview/result fields stay local."""
    model_config = ConfigDict(extra="allow")
    id: str = Field(min_length=1, max_length=100)
    status: Literal["pending", "confirmed", "cancelled", "expired"]


class BookingSelection(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    ids: list[int] = Field(min_length=1, max_length=100)


class ChargeCreation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    admission_id: str | None = None
    enrollment_id: str | None = None
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    due_on: date
    description: str = Field(min_length=3, max_length=500)
    collection_mode: Literal['manual', 'provider'] = 'provider'
    billing_type: Literal['PIX', 'BOLETO', 'MANUAL'] = 'PIX'
    client_key: str = Field(min_length=12, max_length=80)
    installment_count: int = Field(default=1, ge=1, le=24)
    use_recurring_card: bool = False
    required_for_enrollment: bool = False


def host_action(key, label, mode, output, parameters=Empty, example=None):
    return ActionContract(id=key, label=label, mode=mode,
                          input_schema=parameters.model_json_schema(), output_schema=output.model_json_schema(),
                          example=example or {}, execution="host",
                          confirmation="required" if mode == "write" else "none")


def host_catalogs():
    return {app: ApplicationContract(contract_version="1.0", app=app, name=name, avatar=avatar, actions=actions)
            for app, name, avatar, actions in (
        ("pige", "PIGE360", "circle", (
            host_action("summary", "Consultar resumo de matrículas", "read", PigeSummary),
            host_action("charge_preview", "Simular prévia de cobrança (sem emissão)", "read", ChargePreview, ChargeInput,
                        {"amount_cents": 1500, "due_on": "2026-12-01"}),
            host_action("create_charge", "Preparar e confirmar cobrança", "write", OperationReference, ChargeCreation,
                        {'enrollment_id':'identificador-local','amount':'150.00','due_on':'2027-02-15',
                         'description':'Mensalidade','collection_mode':'manual','billing_type':'MANUAL','client_key':'chave-local-unica'}),
        )),
        ("escriture", "Escriture", "grid", (
            host_action("xml_pending", "Consultar XML pendente", "read", FiscalSummary),
            host_action("bookkeeping_preview", "Prévia de escrituração", "draft", BookkeepingPreview),
            host_action("book_document", "Preparar e confirmar escrituração", "write", OperationReference, BookingSelection, {'ids':[1]}),
        )),
    )}
