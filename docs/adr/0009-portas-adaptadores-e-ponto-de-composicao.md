# 0009. Isolar o gateway num adaptador atrás de uma porta e montar tudo num único ponto de composição

- Status: aceita
- Data: 2026-12-06
- Nível: software

## Contexto

Na v1, as quatro features importavam `llm` (os dois SDKs) e `config` (modelos e chaves), e levantavam `HTTPException` do FastAPI; as exceções dos SDKs vazavam até o cliente como `500` sem corpo útil. O critério de aceite pede que o código que chama o gateway fique num único componente, que nenhuma feature o importe e que só o ponto de composição dependa dele.

## Opções consideradas

1. Manter um módulo utilitário (`llm`) importado pelas features, só trocando o destino para o gateway.
2. Portas (Protocols) no núcleo, adaptadores concretos implementando-as, e injeção pelo construtor a partir de um ponto de composição.

## Decisão

Opção 2. O piloto da refatoração mostrou que a opção 1 não resolve: trocar o destino deixou o adaptador na zona de dor (D = 1,00) e a configuração também (docs/refactoring-plan.md, Revisões 1 e 2).

- `ports`: `LLMGateway` (completar e transmitir em trechos uma capacidade lógica, com orçamento de latência) e `TicketSource`.
- `adapters.gateway`: **o único componente que chama o gateway** (SDK `openai` assíncrono, `max_retries=0`). Implementa `LLMGateway` declaradamente e converte qualquer `openai.APIError` em `errors.ModelUnavailable`.
- `adapters.tickets_file`: implementa `TicketSource` lendo `data/tickets.jsonl`.
- Features (`classification`, `suggestion`, `extraction`, `report`): classes que recebem a porta, a capacidade lógica e o orçamento de latência pelo construtor; não importam adaptadores, SDK nem FastAPI.
- `report_jobs`: execução assíncrona do relatório (ADR 0003).
- `api`: a camada HTTP: rotas, modo de entrega (JSON, SSE, 202/303) e tradução dos erros do domínio em status (`InvalidRequest` → 422, `InvalidModelOutput` → 502, `ModelUnavailable` → 503 ou evento `error`).
- `main`: o ponto de composição. Lê o ambiente (`GATEWAY_URL`, `GATEWAY_API_KEY`, `TICKETS_FILE`), cria os adaptadores e injeta nas features. É o único que importa `adapters.*`.

## Consequências

- Trocar o gateway (ou usar um falso em testes de unidade) é trocar uma linha em `main.py`.
- Mais arquivos e uma indireção a mais que na v1; em troca, cada feature declara no construtor tudo de que depende.
- O conhecimento de HTTP fica todo em `api`, e o de ambiente todo em `main`.

## Evidência

- `grep -rln "openai" app/helpdesk` → só `adapters/gateway.py`.
- `grep -rnE "from \.+adapters" app/helpdesk` → só `main.py` importa adaptadores.
- `metrics/results/main.csv`: `adapters.gateway` com Ca = 1 (só `main`).
