import asyncio
import json
from collections.abc import Callable

from .errors import InvalidModelOutput, InvalidRequest
from .ports import LLMGateway, TicketSource
from .schemas import PeriodInput, Topic, TopicsReport

Progress = Callable[[int, int], None]


class TopicsReporter:
    """F3: gera o relatório de temas em lotes, porque o período inteiro não cabe na janela de contexto."""

    def __init__(self, gateway: LLMGateway, capability: str, tickets: TicketSource,
                 tickets_per_call: int, parallel_calls: int, timeout: float):
        self._gateway = gateway
        self._capability = capability
        self._tickets = tickets
        self._tickets_per_call = tickets_per_call
        self._parallel_calls = parallel_calls
        self._timeout = timeout

    def check(self, period: PeriodInput) -> None:
        if period.start > period.end:
            raise InvalidRequest("A data inicial é posterior à data final")

    async def topics(self, period: PeriodInput, on_progress: Progress = lambda done, total: None) -> TopicsReport:
        self.check(period)
        # Leitura do arquivo fora do event loop, para não travar as outras requisições.
        selected = await asyncio.to_thread(self._tickets.in_period, period.start, period.end)
        batches = [selected[i:i + self._tickets_per_call] for i in range(0, len(selected), self._tickets_per_call)]
        on_progress(0, len(selected))

        # Lotes em paralelo (limitado), agregados na ordem original para o resultado ser o mesmo da v1.
        # TaskGroup: se um lote falha, os demais são cancelados e o relatório falha inteiro.
        limit = asyncio.Semaphore(self._parallel_calls)
        done = 0

        async def summarize(batch) -> list[dict]:
            nonlocal done
            content = "\n".join(f"[{t.id}] {t.text}" for t in batch)
            async with limit:
                answer = await self._gateway.complete(self._capability, "topics", content, self._timeout)
            done += len(batch)
            on_progress(done, len(selected))
            try:
                return [Topic(**item).model_dump() for item in json.loads(answer or "")["topics"]]
            except (ValueError, TypeError, KeyError) as error:
                raise InvalidModelOutput("Resumo de temas fora do formato esperado") from error

        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(summarize(batch)) for batch in batches]

        totals: dict[str, dict] = {}
        for task in tasks:
            for item in task.result():
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]

        items = [Topic(topic=name, **data) for name, data in totals.items()]
        items.sort(key=lambda t: (-t.count, t.topic))
        return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected), topics=items)
