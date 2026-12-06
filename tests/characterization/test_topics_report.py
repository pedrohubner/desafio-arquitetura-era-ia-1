"""F3 Relatório de temas: POST /reports/topics (síncrono na v1).

O mês inteiro não cabe no tempo da borda na v1 (é uma das dores do diagnóstico);
a suíte fixa o comportamento em períodos que cabem: um dia (um lote) e dois dias (dois lotes).
"""


def test_relatorio_de_um_dia(client, golden):
    response = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-01"})

    assert response.status_code == 200
    body = response.json()
    assert body == golden["topics_one_day"]
    assert body["total_tickets"] == 137


def test_relatorio_de_dois_dias_soma_os_lotes(client, golden):
    response = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-02"})

    assert response.status_code == 200
    body = response.json()
    assert body == golden["topics_two_days"]
    assert body["total_tickets"] == 274
    assert sum(t["count"] for t in body["topics"]) == 274
    assert all(len(t["examples"]) <= 3 for t in body["topics"])


def test_periodo_sem_tickets(client):
    response = client.post("/reports/topics", json={"start": "2026-09-01", "end": "2026-09-30"})

    assert response.status_code == 200
    assert response.json() == {"start": "2026-09-01", "end": "2026-09-30", "total_tickets": 0, "topics": []}


def test_inicio_depois_do_fim_e_recusado(client):
    response = client.post("/reports/topics", json={"start": "2026-08-31", "end": "2026-08-01"})

    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_data_invalida_e_recusada(client):
    response = client.post("/reports/topics", json={"start": "ontem", "end": "2026-08-01"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "start"]
