"""Polymorphic, server-owned adapters. Registration never grants a permission."""
import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from jsonschema import Draft202012Validator

from .contracts import ApplicationContract, host_catalogs


class ApplicationAdapter(Protocol):
    def describe(self) -> ApplicationContract: ...


@dataclass(frozen=True)
class HostAdapter:
    contract: ApplicationContract

    def describe(self) -> ApplicationContract:
        return self.contract


def validate_schema(schema):
    # Never resolve a network/file URI while inspecting an administrator's schema.
    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"$id", "$ref", "$dynamicRef"} and (not isinstance(item, str) or not item.startswith("#")):
                    raise ValueError("Esquemas aceitam somente referências locais.")
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(schema)
    Draft202012Validator.check_schema(schema)


class Registry:
    def __init__(self, adapters):
        registered = {}
        for adapter in adapters:
            contract = ApplicationContract.model_validate(adapter.describe().model_dump())
            if contract.app in registered or len({a.id for a in contract.actions}) != len(contract.actions):
                raise ValueError("Aplicação ou ação duplicada no registro.")
            for action in contract.actions:
                if action.execution != "host":
                    raise ValueError("Adaptadores externos executam exclusivamente no próprio host.")
                validate_schema(action.input_schema)
                validate_schema(action.output_schema)
                Draft202012Validator(action.input_schema).validate(action.example)
            registered[contract.app] = contract
        self.contracts = MappingProxyType(registered)

    def action(self, app, action):
        spec = self.contracts.get(app)
        return next((item for item in spec.actions if item.id == action), None) if spec else None


def configured_registry(path=None):
    adapters = [HostAdapter(item) for item in host_catalogs().values()]
    if path:
        with Path(path).open("rb") as source:
            raw = source.read(256_001)
        if len(raw) > 256_000:
            raise ValueError("Catálogo excede 256 KB.")
        entries = json.loads(raw)
        if not isinstance(entries, list) or len(entries) > 100:
            raise ValueError("Informe uma lista de até 100 contratos de aplicações.")
        adapters.extend(HostAdapter(ApplicationContract.model_validate(item)) for item in entries)
    return Registry(adapters)
