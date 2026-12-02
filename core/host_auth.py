"""Short-lived, app-scoped integration boundary; never accepts browser identity."""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from uuid import UUID

IDENTIFIER = r"[A-Za-z0-9_:.@-]{1,128}"
INSTALLATION = r"[a-z][a-z0-9-]{1,47}"


def validate_policy(hosts, *, environment=False):
    """Fail at startup for malformed ACLs, ambiguous keys and reused secrets."""
    if not isinstance(hosts, dict):
        raise ValueError("Política inválida.")
    secrets = set()
    for app, settings in hosts.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", app) or not isinstance(settings, dict):
            raise ValueError("Aplicação inválida.")
        installations = settings.get("installations")
        if installations is not None:
            if set(settings) != {"installations"} or not isinstance(installations, dict) or not installations:
                raise ValueError("Instalações inválidas.")
            if any(not re.fullmatch(INSTALLATION, name) for name in installations):
                raise ValueError("Identificador de instalação inválido.")
        else:
            installations = {"": settings}
        for installation, value in installations.items():
            key = "secret_env" if environment else "secret"
            if not isinstance(value, dict) or set(value) != {key, "tenants"}:
                raise ValueError("Configuração de host inválida.")
            if environment:
                if not isinstance(value[key], str) or not re.fullmatch(r"CORE_HOST_[A-Z0-9_]+_SECRET", value[key]):
                    raise ValueError("Referência de segredo inválida.")
                secret = os.getenv(value[key], "")
            else:
                secret = value[key]
            if not isinstance(secret, str) or not 32 <= len(secret.encode()) <= 512 or secret in secrets:
                raise ValueError("Cada instalação exige um segredo exclusivo de 32 a 512 bytes.")
            secrets.add(secret)
            tenants = value["tenants"]
            if not isinstance(tenants, dict):
                raise ValueError("Tenants inválidos.")
            for tenant, roles in tenants.items():
                if not re.fullmatch(IDENTIFIER, tenant) or (installation and not tenant.startswith(installation + ":")):
                    raise ValueError("Tenant fora da instalação.")
                if not isinstance(roles, dict):
                    raise ValueError("Perfis inválidos.")
                for role, scopes in roles.items():
                    if (not re.fullmatch(IDENTIFIER, role) or not isinstance(scopes, list)
                            or any(not isinstance(scope, str) or not re.fullmatch(r"catalog|knowledge|action:[a-z][a-z0-9_]{0,39}", scope) for scope in scopes)
                            or len(scopes) != len(set(scopes))):
                        raise ValueError("Escopos inválidos.")
            if environment:
                del value["secret_env"]
                value["secret"] = secret
    return hosts


def configuration():
    raw = os.getenv("CORE_HOSTS_JSON", "")
    if not raw:
        return {}
    return validate_policy(json.loads(raw), environment=True)


def decode(token, hosts, now):
    if len(token) > 4096:
        return None
    try:
        header, payload, sig = token.split(".")
        if not all(re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in (header, payload, sig)):
            return None

        def unpack(part):
            return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Campo duplicado.")
                result[key] = value
            return result
        meta = json.loads(unpack(header), object_pairs_hook=unique)
        claims = json.loads(unpack(payload), object_pairs_hook=unique)
        if not isinstance(meta, dict) or set(meta) - {"alg", "typ", "kid"} or meta.get("alg") != "HS256" or meta.get("typ", "JWT") != "JWT":
            return None
        if set(claims) != {"iss", "aud", "sub", "tenant", "role", "scope", "iat", "exp", "jti"}:
            return None
        if any(not re.fullmatch(r"[A-Za-z0-9_:.@-]{1,128}", claims[field]) for field in
               ("iss", "sub", "tenant", "role", "scope", "jti")):
            return None
        if claims["aud"] != "assistant-core" or UUID(claims["jti"]).version != 4:
            return None
        if type(claims["iat"]) is not int or type(claims["exp"]) is not int or not (
            claims["iat"] <= now + 5 and now < claims["exp"] and 0 < claims["exp"] - claims["iat"] <= 60
        ):
            return None
        host = hosts[claims["iss"]]
        installation = meta.get("kid", "")
        if "installations" in host:
            if not isinstance(installation, str) or not re.fullmatch(INSTALLATION, installation):
                return None
            host = host["installations"][installation]
            if not all(claims[field].startswith(installation + ":") for field in ("tenant", "sub")):
                return None
        elif installation:
            return None
        expected = hmac.digest(host["secret"].encode(), f"{header}.{payload}".encode("ascii"), hashlib.sha256)
        if not hmac.compare_digest(expected, unpack(sig)):
            return None
        granted = frozenset(host["tenants"][claims["tenant"]][claims["role"]])
        return claims | {"installation": installation}, granted
    except (KeyError, ValueError, TypeError, AttributeError, binascii.Error):
        return None
