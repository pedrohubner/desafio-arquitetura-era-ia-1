"""Camada HTTP: rotas, modo de entrega de cada feature e tradução dos erros do domínio em status."""

import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from .classification import TicketClassifier
from .errors import InvalidModelOutput, InvalidRequest, ModelUnavailable
from .extraction import OrderExtractor
from .report_jobs import ReportJobs
from .schemas import Classification, OrderData, PeriodInput, TicketInput, TopicsReport
from .suggestion import ReplySuggester

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 5
STREAM_INTERRUPTED = "A geração foi interrompida"


def create_app(classifier: TicketClassifier, suggester: ReplySuggester,
               extractor: OrderExtractor, report_jobs: ReportJobs) -> FastAPI:
    app = FastAPI(title="Helpdesk")

    @app.exception_handler(InvalidRequest)
    async def invalid_request(_: Request, error: InvalidRequest) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(InvalidModelOutput)
    async def invalid_model_output(_: Request, error: InvalidModelOutput) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(error)})

    @app.exception_handler(ModelUnavailable)
    async def model_unavailable(_: Request, error: ModelUnavailable) -> JSONResponse:
        # Erro explícito e rápido, nunca um 504 da borda.
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    # F1: síncrono, com timeout explícito.
    @app.post("/tickets/classification")
    async def classify_ticket(ticket: TicketInput) -> Classification:
        return await classifier.classify(ticket)

    # F4: síncrono, com timeout explícito.
    @app.post("/tickets/extraction")
    async def extract_order_data(ticket: TicketInput) -> OrderData:
        return await extractor.extract(ticket)

    # F2: streaming (SSE).
    @app.post("/tickets/reply-suggestion")
    async def suggest_reply(ticket: TicketInput):
        chunks = suggester.suggest(ticket)
        # Espera o primeiro trecho antes de abrir o stream: se nenhum destino do gateway
        # conseguiu começar, o cliente recebe um 503 explícito em vez de um stream vazio.
        try:
            first = await anext(chunks)
        except StopAsyncIteration:
            first = ""
        return StreamingResponse(
            _suggestion_events(ticket.ticket_id, first, chunks),
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                # A borda (nginx) acumula a resposta por padrão; este header desliga o buffer para esta resposta.
                "X-Accel-Buffering": "no",
            },
        )

    # F3: Asynchronous Request-Reply.
    @app.post("/reports/topics", status_code=202)
    async def request_topics_report(period: PeriodInput) -> JSONResponse:
        job = report_jobs.submit(period)
        status_url = f"/reports/topics/status/{job.id}"
        return JSONResponse(
            status_code=202,
            content={"id": job.id, "state": job.state, "status_url": status_url},
            headers={"Location": status_url, "Retry-After": str(RETRY_AFTER_SECONDS)},
        )

    @app.get("/reports/topics/status/{job_id}")
    async def topics_report_status(job_id: str):
        job = report_jobs.get(job_id)
        if job is None:
            return JSONResponse(status_code=404, content={"detail": "Relatório não encontrado"})
        if job.state == "done":
            return RedirectResponse(url=f"/reports/topics/{job.id}", status_code=303)
        body = {"state": job.state, "progress": job.progress}
        if job.state == "failed":
            body["reason"] = job.reason
        headers = {} if job.state == "failed" else {"Retry-After": str(RETRY_AFTER_SECONDS)}
        return JSONResponse(status_code=200, content=body, headers=headers)

    @app.get("/reports/topics/{job_id}")
    async def topics_report_result(job_id: str) -> TopicsReport:
        job = report_jobs.get(job_id)
        if job is None or job.result is None:
            return JSONResponse(status_code=404, content={"detail": "Relatório não encontrado ou ainda não concluído"})
        return job.result

    return app


async def _suggestion_events(ticket_id: str, first: str, chunks):
    if first:
        yield _sse({"chunk": first})
    try:
        async for chunk in chunks:
            yield _sse({"chunk": chunk})
    except Exception:  # noqa: BLE001 - ModelUnavailable ou qualquer falha inesperada
        # O status 200 já foi enviado: a falha vira um evento dentro do próprio stream.
        logger.exception("sugestão interrompida no meio do stream (ticket %s)", ticket_id)
        yield _sse({"ticket_id": ticket_id, "message": STREAM_INTERRUPTED}, event="error")
        return
    yield _sse({"ticket_id": ticket_id}, event="end")


def _sse(data: dict, event: str | None = None) -> str:
    prefix = f"event: {event}\n" if event else ""
    return f"{prefix}data: {json.dumps(data, ensure_ascii=False)}\n\n"
