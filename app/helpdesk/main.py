"""Ponto de composição: o único lugar que lê o ambiente e decide qual implementação atende cada porta.

A aplicação conhece só o gateway, a chave virtual dele e os nomes lógicos das capacidades.
"""

import os

from .adapters.gateway import GatewayClient
from .adapters.tickets_file import JsonlTicketSource
from .api import create_app
from .classification import TicketClassifier
from .extraction import OrderExtractor
from .report import TopicsReporter
from .report_jobs import ReportJobs
from .suggestion import ReplySuggester

gateway = GatewayClient(
    base_url=os.environ["GATEWAY_URL"],
    api_key=os.environ["GATEWAY_API_KEY"],
    max_output_tokens=2000,
)
tickets = JsonlTicketSource(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

# Orçamentos de latência (segundos) de cada chamada ao gateway; ver ADR 0003 e ADR 0004.
app = create_app(
    classifier=TicketClassifier(gateway, capability="classify-ticket", timeout=12),
    suggester=ReplySuggester(gateway, capability="suggest-reply", timeout=12),
    extractor=OrderExtractor(gateway, capability="extract-order", timeout=12),
    report_jobs=ReportJobs(
        # Todos os lotes do mês (34) em paralelo: ~12 s no modo normal. Pior caso por lote no gateway
        # (primário, backup e economy travados): 3 × 15 s = 45 s, dentro do prazo da tarefa.
        TopicsReporter(gateway, capability="summarize-topics", tickets=tickets,
                       tickets_per_call=150, parallel_calls=34, timeout=50),
        # Prazo total: uma tarefa que não consegue terminar chega a failed em até ~55 s (requisito: 60 s).
        deadline=55,
    ),
)
