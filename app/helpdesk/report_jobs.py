"""Execução assíncrona do relatório de temas (Asynchronous Request-Reply, ADR 0003).

Estado em memória do processo: sobreviver a reinício da aplicação está fora do escopo.
"""

import asyncio
import uuid
from dataclasses import dataclass, field

from .report import TopicsReporter
from .schemas import PeriodInput, TopicsReport


@dataclass
class ReportJob:
    id: str
    period: PeriodInput
    state: str = "pending"  # pending -> running -> done | failed
    processed: int = 0
    total: int | None = None
    result: TopicsReport | None = None
    reason: str | None = None
    _task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def progress(self) -> str | None:
        return None if self.total is None else f"{self.processed}/{self.total}"


class ReportJobs:
    def __init__(self, reporter: TopicsReporter, deadline: float):
        self._reporter = reporter
        self._deadline = deadline
        self._jobs: dict[str, ReportJob] = {}

    def submit(self, period: PeriodInput) -> ReportJob:
        self._reporter.check(period)  # pedido inválido é recusado na hora, sem virar tarefa
        job = ReportJob(id=uuid.uuid4().hex[:12], period=period)
        self._jobs[job.id] = job
        job._task = asyncio.create_task(self._run(job))  # a referência evita que a tarefa seja coletada
        return job

    def get(self, job_id: str) -> ReportJob | None:
        return self._jobs.get(job_id)

    async def _run(self, job: ReportJob) -> None:
        job.state = "running"

        def progress(done: int, total: int) -> None:
            job.processed, job.total = done, total

        try:
            # Prazo total: uma tarefa nunca fica presa em running.
            job.result = await asyncio.wait_for(self._reporter.topics(job.period, progress), self._deadline)
            job.state = "done"
        except TimeoutError:
            job.state, job.reason = "failed", f"O relatório excedeu o prazo de {self._deadline:.0f} s"
        except Exception as error:  # noqa: BLE001 - qualquer falha vira estado visível ao cliente
            job.state, job.reason = "failed", _reason_of(error)


def _reason_of(error: BaseException) -> str:
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return str(error) or error.__class__.__name__
