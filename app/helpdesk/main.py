import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters.gateway import GatewayClient
from .adapters.tickets_file import JsonlTicketSource
from .classification import TicketClassifier
from .errors import InvalidModelOutput, InvalidRequest
from .extraction import OrderExtractor
from .report import TopicsReporter
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)
from .suggestion import ReplySuggester

# ---------- ponto de composição ----------
# O único lugar que lê o ambiente e decide qual implementação atende cada porta.
# A aplicação conhece só o gateway, a chave virtual dele e os nomes lógicos das capacidades.

gateway = GatewayClient(
    base_url=os.environ["GATEWAY_URL"],
    api_key=os.environ["GATEWAY_API_KEY"],
    max_output_tokens=2000,
)
ticket_source = JsonlTicketSource(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

classifier = TicketClassifier(gateway, capability="classify-ticket")
suggester = ReplySuggester(gateway, capability="suggest-reply")
extractor = OrderExtractor(gateway, capability="extract-order")
reporter = TopicsReporter(gateway, capability="summarize-topics", tickets=ticket_source, tickets_per_call=150)

# ---------- HTTP ----------

app = FastAPI(title="Helpdesk")


@app.exception_handler(InvalidRequest)
def invalid_request(_: Request, error: InvalidRequest) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(InvalidModelOutput)
def invalid_model_output(_: Request, error: InvalidModelOutput) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(error)})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    return classifier.classify(ticket)


@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    return suggester.suggest(ticket)


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extractor.extract(ticket)


@app.post("/reports/topics")
def topics_report(period: PeriodInput) -> TopicsReport:
    return reporter.topics(period)
