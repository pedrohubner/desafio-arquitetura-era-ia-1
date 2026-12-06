"""Testes de aceitação da main: fluxos e resiliência, sempre pela borda (localhost:8000).

Usam os endpoints /admin do provider simulado para provocar falhas e para conferir,
em /admin/calls, para onde cada requisição foi de fato.
"""

import json
import os
import time

import httpx
import pytest

EDGE_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")

TICKET = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
EXTRACT_TICKET = {"ticket_id": "TK-00500",
                  "text": "Tenho aqui a nota fiscal 530720. O smartwatch veio quebrado na caixa, pedido #605065."}


class Provider:
    def __init__(self):
        self.http = httpx.Client(base_url=PROVIDER_URL, timeout=10)

    def reset(self):
        self.http.post("/admin/reset").raise_for_status()

    def fail(self, provider: str, mode: str, model: str | None = None):
        body = {"provider": provider, "mode": mode} | ({"model": model} if model else {})
        self.http.post("/admin/failures", json=body).raise_for_status()

    def calls(self, task: str | None = None) -> list[dict]:
        items = list(reversed(self.http.get("/admin/calls", params={"last": 500}).json()))
        return [c for c in items if task is None or c["task"] == task]


@pytest.fixture
def provider():
    p = Provider()
    p.reset()
    yield p
    p.reset()


@pytest.fixture(scope="session")
def client():
    # Acima dos 30 s da borda: se algo demorar demais, o teste vê o 504 da borda em vez de um timeout local.
    with httpx.Client(base_url=EDGE_URL, timeout=40) as c:
        yield c


def read_sse(client: httpx.Client, path: str, body: dict) -> dict:
    """Consome um stream SSE e mede o tempo até o primeiro trecho de texto."""
    started = time.monotonic()
    events, first_chunk_at = [], None
    with client.stream("POST", path, json=body) as response:
        status, content_type = response.status_code, response.headers.get("content-type", "")
        if status != 200:
            response.read()
            return {"status": status, "content_type": content_type, "body": response.json()}
        event = None
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data = json.loads(line.split(":", 1)[1])
                if event is None and first_chunk_at is None:
                    first_chunk_at = time.monotonic() - started
                events.append((event or "message", data))
                event = None
    text = "".join(d["chunk"] for e, d in events if e == "message")
    return {"status": status, "content_type": content_type, "events": events, "text": text,
            "first_chunk_at": first_chunk_at, "total": time.monotonic() - started}


def wait_report(client: httpx.Client, status_url: str, limit: float) -> tuple[httpx.Response, float]:
    started = time.monotonic()
    while True:
        response = client.get(status_url, follow_redirects=False)
        elapsed = time.monotonic() - started
        if response.status_code != 200 or response.json()["state"] == "failed" or elapsed > limit:
            return response, elapsed
        time.sleep(1)
