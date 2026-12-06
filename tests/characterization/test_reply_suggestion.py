"""F2 Sugerir resposta: POST /tickets/reply-suggestion (síncrono na v1)."""

import pytest

TICKETS = {
    "delivery": {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"},
    "payment": {"ticket_id": "TK-00100", "text": "Fui cobrado duas vezes no cartão pelo pedido #112233"},
}


@pytest.mark.parametrize("kind", sorted(TICKETS))
def test_sugere_resposta_completa(client, golden, kind):
    response = client.post("/tickets/reply-suggestion", json=TICKETS[kind])

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body == golden["suggest"][kind]
    # A sugestão do modelo large é longa (cerca de 2.400 caracteres); um mini dá cerca de 1.000.
    assert len(body["suggestion"]) > 2000


def test_texto_vazio_e_recusado(client):
    response = client.post("/tickets/reply-suggestion", json={"ticket_id": "TK-1", "text": ""})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "string_too_short"
