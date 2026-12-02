"""Short-lived, app-scoped integration boundary; never accepts browser identity."""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from uuid import UUID


def configuration():
    raw = os.getenv("CORE_HOSTS_JSON", "")
    if not raw:
        return {}
    hosts = json.loads(raw)
    if not isinstance(hosts, dict) or any(not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", app) for app in hosts):
        raise ValueError("Aplicações da política inválidas.")
    for value in hosts.values():
        if set(value) != {"secret_env", "tenants"} or not re.fullmatch(r"CORE_HOST_[A-Z0-9_]+_SECRET", value["secret_env"]):
            raise ValueError("Referência de segredo inválida.")
        secret = os.getenv(value["secret_env"], "")
        if len(secret.encode()) < 32:
            raise ValueError("Configure o segredo exclusivo de cada host.")
        value["secret"] = secret
    if len({value["secret"] for value in hosts.values()}) != len(hosts):
        raise ValueError("Cada aplicação precisa de um segredo diferente.")
    return hosts


def decode(token, hosts, now):
    if len(token) > 4096:
        return None
    try:
        header, payload, sig = token.split(".")
        if not all(re.fullmatch(r"[A-Za-z0-9_-]+", part) for part in (header, payload, sig)):
            return None

        def unpack(part):
            return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

        meta = json.loads(unpack(header))
        claims = json.loads(unpack(payload))
        if meta not in ({"alg":"HS256"}, {"alg":"HS256", "typ":"JWT"}):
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
        expected = hmac.digest(host["secret"].encode(), f"{header}.{payload}".encode("ascii"), hashlib.sha256)
        if not hmac.compare_digest(expected, unpack(sig)):
            return None
        granted = frozenset(host["tenants"][claims["tenant"]][claims["role"]])
        return claims, granted
    except (KeyError, ValueError, TypeError, AttributeError, binascii.Error):
        return None
