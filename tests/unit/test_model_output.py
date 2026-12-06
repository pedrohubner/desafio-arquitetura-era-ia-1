"""Saídas de modelo fora do contrato viram InvalidModelOutput (502), nunca um 500 sem explicação.

O provider simulado é determinístico e não produz esses casos, por isso eles são testados aqui,
sem compose, com um gateway falso no lugar da porta LLMGateway.
"""

import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))

from helpdesk.classification import TicketClassifier  # noqa: E402
from helpdesk.errors import InvalidModelOutput  # noqa: E402
from helpdesk.extraction import OrderExtractor  # noqa: E402
from helpdesk.report import TopicsReporter  # noqa: E402
from helpdesk.schemas import PeriodInput, Ticket, TicketInput  # noqa: E402

TICKET = TicketInput(ticket_id="TK-1", text="qualquer")


class FakeGateway:
    def __init__(self, answer):
        self.answer = answer

    async def complete(self, capability, task, content, timeout):
        return self.answer


class OneTicket:
    def in_period(self, start, end):
        return [Ticket(id="TK-1", text="qualquer")]


BAD_JSON = [None, "", "não é json", "```json\n{}\n```", "[1, 2]", '"texto"', "42"]


@pytest.mark.parametrize("answer", BAD_JSON + [
    '{"category": "delivery"}',
    '{"category": "x", "priority": "high"}',
    '{"category": "delivery", "priority": "high", "ticket_id": "outro"}',
])
def test_classificacao_malformada(answer):
    classifier = TicketClassifier(FakeGateway(answer), "classify-ticket", timeout=1)
    if answer == '{"category": "delivery", "priority": "high", "ticket_id": "outro"}':
        # campo extra é ignorado, e o ticket_id é sempre o do pedido
        assert asyncio.run(classifier.classify(TICKET)).ticket_id == "TK-1"
        return
    with pytest.raises(InvalidModelOutput):
        asyncio.run(classifier.classify(TICKET))


@pytest.mark.parametrize("answer", BAD_JSON + [
    '{"order_number": 481516, "product": null}',
    '{"order_number": "481516", "product": null}',
    '{"order_number": "#481516", "product": 7}',
])
def test_extracao_malformada(answer):
    extractor = OrderExtractor(FakeGateway(answer), "extract-order", timeout=1)
    with pytest.raises(InvalidModelOutput):
        asyncio.run(extractor.extract(TICKET))


@pytest.mark.parametrize("answer", BAD_JSON + ['{"temas": []}', '{"topics": [{"topic": "x"}]}'])
def test_resumo_de_temas_malformado(answer):
    reporter = TopicsReporter(FakeGateway(answer), "summarize-topics", OneTicket(),
                              tickets_per_call=150, parallel_calls=1, timeout=1)
    period = PeriodInput(start=date(2026, 8, 1), end=date(2026, 8, 1))
    with pytest.raises(ExceptionGroup) as raised:
        asyncio.run(reporter.topics(period))
    assert isinstance(raised.value.exceptions[0], InvalidModelOutput)
