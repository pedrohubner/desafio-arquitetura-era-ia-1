"""F3 Relatório de temas: POST /reports/topics.

Na main o contrato mudou para Asynchronous Request-Reply: 202 + Location, status até 303,
e o relatório final igual ao que a v1 devolvia no corpo. A versão síncrona destes testes
está nas tags v1-coupled e v2-decoupled.
"""

import time


def run_report(client, period: dict) -> dict:
    accepted = client.post("/reports/topics", json=period)
    assert accepted.status_code == 202
    status_url = accepted.headers["location"]
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        status = client.get(status_url, follow_redirects=False)
        if status.status_code == 303:
            result = client.get(status.headers["location"])
            assert result.status_code == 200
            return result.json()
        assert status.status_code == 200
        assert status.json()["state"] in {"pending", "running"}
        time.sleep(1)
    raise AssertionError("o relatório não ficou pronto")


def test_relatorio_de_um_dia(client, golden):
    body = run_report(client, {"start": "2026-08-01", "end": "2026-08-01"})

    assert body == golden["topics_one_day"]
    assert body["total_tickets"] == 137


def test_relatorio_de_dois_dias_soma_os_lotes(client, golden):
    body = run_report(client, {"start": "2026-08-01", "end": "2026-08-02"})

    assert body == golden["topics_two_days"]
    assert body["total_tickets"] == 274
    assert sum(t["count"] for t in body["topics"]) == 274
    assert all(len(t["examples"]) <= 3 for t in body["topics"])


def test_periodo_sem_tickets(client):
    body = run_report(client, {"start": "2026-09-01", "end": "2026-09-30"})

    assert body == {"start": "2026-09-01", "end": "2026-09-30", "total_tickets": 0, "topics": []}


def test_inicio_depois_do_fim_e_recusado(client):
    response = client.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})

    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_data_invalida_e_recusada(client):
    response = client.post("/reports/topics", json={"start": "ontem", "end": "2026-08-01"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "start"]
