"""Prova HTTP do entrypoint, somente em loopback e com credenciais sintéticas."""
import json
import os
import secrets
import subprocess
import sys
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def call(path, status, token=None, body=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request("http://127.0.0.1:48161" + path,
                      data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        response = urlopen(request, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, f"{path}: HTTP {response.status}; esperado {status}"
        return json.load(response)


def main():
    operator, reviewer, other = (secrets.token_urlsafe(36) for _ in range(3))
    env = dict(os.environ, CORE_MODE="demo", CORE_DEMO_OPERATOR_TOKEN=operator,
               CORE_DEMO_REVIEWER_TOKEN=reviewer, CORE_DEMO_OTHER_TENANT_TOKEN=other)
    child = subprocess.Popen([sys.executable, "-m", "uvicorn", "core.main:app", "--host", "127.0.0.1",
                             "--port", "48161", "--no-access-log"], env=env)
    try:
        for _ in range(60):
            try:
                call("/health/live", 200)
                break
            except URLError:
                if child.poll() is not None:
                    raise
                sleep(0.1)
        else:
            raise RuntimeError("A API não iniciou.")
        call("/v1/tools", 401)
        call("/v1/tools", 200, operator)
        proposed = call("/v1/drafts", 201, operator, {"tool": "core.record_review",
                        "topic": "escriture", "decision": "revisar_fila"})
        path = "/v1/drafts/" + proposed["id"]
        call(path, 404, other)
        call(path + "/confirm", 403, operator, {"confirm": True})
        call(path, 200, reviewer)
        reviewed = call(path + "/confirm", 200, reviewer, {"confirm": True})
        assert reviewed["status"] == "confirmed" and not reviewed["external_write"]
        print("API real: auth, isolamento, rascunho e confirmação humana simulada OK.")
    finally:
        child.terminate()
        child.wait(timeout=10)


if __name__ == "__main__":
    main()
