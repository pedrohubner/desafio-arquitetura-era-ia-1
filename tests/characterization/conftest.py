"""Testes de caracterização (Feathers): fixam o comportamento observado da v1-coupled.

Rodam contra a aplicação no compose, sempre pela borda (http://localhost:8000).
O provider simulado é determinístico, então o corpo das respostas pode ser fixado.
"""

import json
import os
from pathlib import Path

import httpx
import pytest

EDGE_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
GOLDEN = json.loads((Path(__file__).parent / "golden" / "v1.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session", autouse=True)
def provider_normal():
    """Garante o provider simulado no modo normal antes da suíte."""
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()


@pytest.fixture(scope="session")
def client():
    # 29 s: abaixo da paciência da borda (30 s), para nunca confundir lentidão com 504.
    with httpx.Client(base_url=EDGE_URL, timeout=29) as c:
        yield c


@pytest.fixture(scope="session")
def golden():
    return GOLDEN
