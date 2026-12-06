"""Requisitos de experiência do requisito 6, com o provider no modo normal."""

import time

from conftest import EXTRACT_TICKET, TICKET, read_sse, wait_report


def test_f1_resultado_completo_em_ate_3s(client, provider):
    started = time.monotonic()
    response = client.post("/tickets/classification", json=TICKET)

    assert time.monotonic() - started <= 3
    assert response.status_code == 200
    assert response.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}


def test_f4_sincrono(client, provider):
    response = client.post("/tickets/extraction", json=EXTRACT_TICKET)

    assert response.status_code == 200
    assert response.json() == {"ticket_id": "TK-00500", "order_number": "#605065", "product": "smartwatch"}


def test_f2_primeiro_trecho_em_ate_1_5s_e_texto_completo(client, provider):
    result = read_sse(client, "/tickets/reply-suggestion", TICKET)

    assert result["status"] == 200
    assert result["content_type"] == "text/event-stream"
    assert result["first_chunk_at"] <= 1.5
    assert result["first_chunk_at"] < result["total"] / 2
    assert result["events"][-1] == ("end", {"ticket_id": "TK-00042"})
    assert len(result["text"]) > 2000


def test_f3_aceita_o_mes_em_ate_1s_e_entrega_os_5000_tickets(client, provider):
    started = time.monotonic()
    accepted = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})

    assert time.monotonic() - started <= 1
    assert accepted.status_code == 202
    assert accepted.headers["retry-after"] == "5"
    status_url = accepted.headers["location"]
    job_id = status_url.rsplit("/", 1)[1]

    response, _ = wait_report(client, status_url, limit=300)
    assert response.status_code == 303
    assert response.headers["location"] == f"/reports/topics/{job_id}"

    report = client.get(response.headers["location"])
    assert report.status_code == 200
    assert report.json()["total_tickets"] == 5000
    assert sum(t["count"] for t in report.json()["topics"]) == 5000
    topics_calls = provider.calls("topics")
    assert len(topics_calls) == 34 and all(c["status"] == 200 for c in topics_calls)


def test_f3_status_desconhecido(client, provider):
    assert client.get("/reports/topics/status/nao-existe").status_code == 404
