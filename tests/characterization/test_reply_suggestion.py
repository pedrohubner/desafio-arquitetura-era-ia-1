"""F2 Sugerir resposta: POST /tickets/reply-suggestion.

Na main o contrato mudou de síncrono para streaming (SSE). O texto entregue é o mesmo que a
v1 devolvia no corpo: a suíte fixa que a soma dos trechos é igual ao golden da v1.
A versão síncrona destes testes está nas tags v1-coupled e v2-decoupled.
"""

import json

import pytest

TICKETS = {
    "delivery": {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"},
    "payment": {"ticket_id": "TK-00100", "text": "Fui cobrado duas vezes no cartão pelo pedido #112233"},
}


def read_events(client, body):
    events, event = [], None
    with client.stream("POST", "/tickets/reply-suggestion", json=body) as response:
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/event-stream"
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                events.append((event or "message", json.loads(line.split(":", 1)[1])))
                event = None
    return events


@pytest.mark.parametrize("kind", sorted(TICKETS))
def test_sugere_resposta_completa_em_trechos(client, golden, kind):
    events = read_events(client, TICKETS[kind])

    chunks = [data["chunk"] for name, data in events if name == "message"]
    assert len(chunks) > 1
    assert "".join(chunks) == golden["suggest"][kind]["suggestion"]
    assert events[-1] == ("end", {"ticket_id": TICKETS[kind]["ticket_id"]})


def test_texto_vazio_e_recusado(client):
    response = client.post("/tickets/reply-suggestion", json={"ticket_id": "TK-1", "text": ""})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "string_too_short"
