"""F4 Extrair dados do pedido: POST /tickets/extraction (síncrono)."""

import pytest

CASES = [
    # O número do pedido vem do padrão "pedido #NNNNNN", não do primeiro número de 6 dígitos.
    ("TK-00500", "Tenho aqui a nota fiscal 530720. O smartwatch veio quebrado na caixa, pedido #605065.",
     "#605065", "smartwatch"),
    ("TK-00501", "Quero trocar a air fryer do pedido 481516", "#481516", "air fryer"),
    ("TK-00502", "Não consigo acessar minha conta", None, None),
    ("TK-00503", "A cafeteira elétrica parou de funcionar", None, "cafeteira elétrica"),
]


@pytest.mark.parametrize("ticket_id,text,order_number,product", CASES)
def test_extrai_dados_do_pedido(client, ticket_id, text, order_number, product):
    response = client.post("/tickets/extraction", json={"ticket_id": ticket_id, "text": text})

    assert response.status_code == 200
    assert response.json() == {"ticket_id": ticket_id, "order_number": order_number, "product": product}


def test_texto_vazio_e_recusado(client):
    response = client.post("/tickets/extraction", json={"ticket_id": "TK-1", "text": ""})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"] == ["body", "text"]
    assert detail[0]["type"] == "string_too_short"
