"""F1 Classificar ticket: POST /tickets/classification (síncrono)."""

import pytest

CASES = [
    ("TK-00042", "Meu pedido #481516 não chegou e já passou do prazo, urgente", "delivery", "high"),
    ("TK-00100", "Fui cobrado duas vezes no cartão pelo pedido #112233", "payment", "high"),
    ("TK-00200", "Gostaria de saber como trocar o tamanho da camiseta básica", "exchange_return", "low"),
    ("TK-00300", "O liquidificador veio quebrado, pedido #445566", "product_defect", "medium"),
    ("TK-00400", "Não consigo usar meu cupom de desconto", "other", "medium"),
]


@pytest.mark.parametrize("ticket_id,text,category,priority", CASES)
def test_classifica_ticket(client, ticket_id, text, category, priority):
    response = client.post("/tickets/classification", json={"ticket_id": ticket_id, "text": text})

    assert response.status_code == 200
    assert response.json() == {"ticket_id": ticket_id, "category": category, "priority": priority}


def test_texto_vazio_e_recusado(client):
    response = client.post("/tickets/classification", json={"ticket_id": "TK-1", "text": ""})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "string_too_short"


def test_campo_obrigatorio_ausente_e_recusado(client):
    response = client.post("/tickets/classification", json={"text": "Meu pedido não chegou"})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "ticket_id"]
    assert detail[0]["type"] == "missing"
