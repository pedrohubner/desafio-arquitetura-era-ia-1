# Helpdesk com IA: da integração frágil à arquitetura resiliente

Entrega do desafio do módulo Arquitetura na Era da IA. O enunciado completo está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-1).

Marcos no git: tag `v1-coupled` (aplicação recebida + suíte de caracterização), tag `v2-decoupled` (refatorada, atrás do gateway, mesmo comportamento) e branch `main` (versão final, com o modo de execução de cada feature decidido).

## Visão geral

O helpdesk chama IA em quatro pontos, e na `main` nenhum deles conhece provider, modelo físico ou chave: a aplicação (FastAPI) pede **capacidades lógicas** (`classify-ticket`, `suggest-reply`, `summarize-topics`, `extract-order`) a um **AI Gateway self-hosted** (LiteLLM Proxy, serviço `gateway`), autenticada com uma chave virtual dele. O gateway guarda as chaves dos providers, traduz o formato, aplica preço, orçamento e limite de requisições, e decide o modelo físico por trás de cada capacidade, configurado em `gateway/config.yaml`. Trocar o modelo é editar esse arquivo e reiniciar só o gateway. Dentro da aplicação, o código que fala com o gateway fica num único componente (`app/helpdesk/adapters/gateway.py`), atrás da porta `LLMGateway`; só o ponto de composição (`app/helpdesk/main.py`) o conhece. Cada feature roda no modo que o contrato pede: classificação e extração síncronas com timeout, sugestão de resposta em streaming (SSE) e relatório de temas assíncrono (202 + status + 303).

Quando um provider cai, o gateway tenta o destino primário no máximo 2 vezes (com backoff; timeout não é repetido) e passa para o modelo `large` equivalente no outro provider: a feature responde normalmente, só mais devagar (~3 a 5 s a mais). Se os dois modelos `large` estão fora, classificação, sugestão e relatório caem para um modelo `mini` (pior, mas útil para quem consome) e a extração de pedido falha explicitamente com `503`, porque alimenta uma automação sem revisão humana e o `mini` erra o número do pedido em ~1 de cada 4 tickets. Nenhuma requisição fica pendurada até o `504` da borda.

```
cliente -> edge (nginx, :8000) -> app (FastAPI, :8080) -> gateway (LiteLLM, :4000) -> provider-fake (:8090)
                                                              |
                                                              +-> gateway-db (Postgres: chaves, gasto, orçamento)
```

## Diagnóstico da v1

Reproduzido contra a tag `v1-coupled` (`app/` idêntico ao do repositório base), sempre pela borda. Os registros de `/admin/calls` foram lidos com `curl -s "localhost:8090/admin/calls?last=50"`.

### 1. O relatório do mês não chega (e continua gastando depois do 504)

```bash
curl -s -X POST localhost:8090/admin/reset
curl -s -w "\nstatus=%{http_code} total=%{time_total}\n" -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" -d '{"start":"2026-08-01","end":"2026-08-31"}'
# depois, a cada 30 s:
curl -s "localhost:8090/admin/calls?last=100"
```

Observado: `504 Gateway Time-out` do nginx com `total=30.03s`. Depois do 504, `/admin/calls` continuou recebendo chamadas `anthropic claude-fake-large topics`: 7 chamadas aos 60 s, 10 aos 90 s e 13 aos 120 s (cerca de 6.100 tokens de entrada cada, uma a cada ~10 s), até completar as 34. Um relatório de um dia (137 tickets, 1 lote) leva 9,8 s; o mês inteiro levaria ~340 s. Ninguém recebe o resultado, e a empresa paga pelos tokens.

Causa: `app/helpdesk/report.py` processa os 5.000 tickets em 34 lotes de 150 (`config.TICKETS_PER_CALL`), **um depois do outro**, dentro de uma rota síncrona (`main.py`, `topics_report`); a borda (`edge/nginx.conf`, `proxy_read_timeout 30s`) desiste aos 30 s sem nenhum byte, e a rota síncrona do FastAPI segue rodando no threadpool sem saber que o cliente foi embora.

### 2. A sugestão de resposta deixa o atendente esperando sem ver nada

```bash
curl -s -o /dev/null -w "status=%{http_code} ttfb=%{time_starttransfer} total=%{time_total}\n" \
  -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Observado: `status=200 ttfb=15.98 total=15.98`: o primeiro byte chega junto com o último. `/admin/calls`: `anthropic claude-fake-large suggest stream=false status=200 output_tokens=606 duration_ms=15951`.

Causa: `app/helpdesk/llm.py` (`call_anthropic`) chama `messages.create` sem streaming e devolve o texto inteiro; `suggestion.py` e a rota em `main.py` respondem JSON com a sugestão completa. São ~600 tokens a 40 tokens/s: 16 s de tela parada.

### 3. Com um provider fora do ar ou travado, parte do helpdesk para

```bash
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" -d '{"provider":"openai","mode":"error_500"}'
curl -s -w "\nstatus=%{http_code} total=%{time_total}\n" -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
curl -s -X POST localhost:8090/admin/failures -H "Content-Type: application/json" -d '{"provider":"openai","mode":"timeout"}'
# repetir a chamada da F1
```

Observado:

- `error_500`: F1 responde `500 Internal Server Error` (texto puro) em 1,3 s, e `/admin/calls` mostra **3 chamadas** `openai gpt-fake-large classify 500` (os 2 retries padrão do SDK). A F4 se comporta igual; F2 e F3 (Anthropic) seguem funcionando: metade do helpdesk parou.
- `timeout`: F1 termina em `504 Gateway Time-out` da borda aos 30,0 s; a chamada fica pendurada no provider (`status 504`, `duration_ms null` enquanto ele segura a conexão).

Causa: `app/helpdesk/llm.py` cria `OpenAI(...)` e `Anthropic(...)` sem `timeout` nem `max_retries`: valem os padrões dos SDKs (medido no container: `openai` 3.19 e `anthropic` 1.8 com `Timeout(connect=5, read=600)` e `DEFAULT_MAX_RETRIES = 2`). `app/helpdesk/config.py` amarra cada feature a um provider (F1 e F4 na OpenAI, F2 e F3 na Anthropic) e não existe nenhum fallback; os erros do SDK sobem sem tratamento até o FastAPI.

### 4. Trocar o modelo de uma feature exige mudar código e reconstruir

```bash
# alteração temporária, desfeita antes da tag v1-coupled:
sed -i '' 's/CLASSIFICATION_MODEL = "gpt-fake-large"/CLASSIFICATION_MODEL = "gpt-fake-mini"/' app/helpdesk/config.py
docker compose restart app            # F1 ainda chama gpt-fake-large
docker compose up -d --build app      # só agora F1 chama gpt-fake-mini
git checkout app/helpdesk/config.py && docker compose up -d --build app
```

Observado: depois de `restart`, `/admin/calls` registrou `gpt-fake-large`; só depois do rebuild registrou `gpt-fake-mini`.

Causa: o nome do modelo físico é uma constante em `app/helpdesk/config.py` (`CLASSIFICATION_MODEL`, `EXTRACTION_MODEL`, `SUGGESTION_MODEL`, `REPORT_MODEL`), e o código é copiado para dentro da imagem (`app/Dockerfile`, `COPY helpdesk ./helpdesk`): mudar o modelo é mudar código, reconstruir e reimplantar.

## Como rodar

Pré-requisitos: Docker com Compose v2 e Python 3.11+ no host (para testes e métrica).

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

A primeira subida baixa a imagem do LiteLLM (~1,2 GB) e espera o gateway provisionar as chaves virtuais (o healthcheck dele só fica verde depois disso).

Dependências dos testes e da métrica (uma vez, de preferência num ambiente virtual):

```bash
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -r tests/requirements.txt -r metrics/requirements.txt
```

Testes de caracterização (pela borda, contra o compose; ~1 min). Nas tags `v1-coupled` e `v2-decoupled` eles fixam o contrato síncrono antigo; na `main` foram atualizados para o contrato novo de F2 (SSE) e F3 (assíncrono), com os mesmos valores:

```bash
python3 -m pytest tests/characterization -q
```

Testes de aceitação da `main` (fluxos, fallback, timeout e resiliência pelo provider simulado; ~5 min):

```bash
python3 -m pytest tests/acceptance -q
```

Testes de unidade (sem compose): saídas de modelo fora do contrato, que o provider simulado não produz, viram `502` explicado e nunca `500`:

```bash
python3 -m pytest tests/unit -q
```

Métrica de acoplamento (grava `metrics/results/<nome>.csv` e `<nome>.png`):

```bash
python3 metrics/coupling.py app/helpdesk --name main
```

Para medir uma tag, rode o script da `main` sobre um checkout dela:

```bash
git worktree add ../v1-coupled v1-coupled
python3 metrics/coupling.py ../v1-coupled/app/helpdesk --name v1-coupled
git worktree remove ../v1-coupled
```

Comparação `large` × `mini` usada no ADR 0005 (chama o provider simulado direto; grava `docs/evidence/model-comparison.md`):

```bash
python3 scripts/compare_models.py
```

Arquivos além da estrutura obrigatória: `gateway/start.sh` e `gateway/bootstrap_keys.py` (sobem o LiteLLM e criam as chaves de `gateway/keys.json`), `tests/acceptance/` e `tests/unit/` (testes da `main`), `scripts/compare_models.py` e `docs/evidence/`. Serviços no compose além de `app` e `gateway`: só `gateway-db` (ADR 0006).

## Métrica

Régua do requisito 3, script `metrics/coupling.py`. Resultados em `metrics/results/`: `v1-coupled.csv/.png`, `v2-decoupled.csv/.png` e `main.csv/.png`. Zona de dor: A < 0,5, I < 0,5 e D ≥ 0,5.

| componente | v1-coupled (I, A, D) | v2-decoupled (I, A, D) | main (I, A, D) |
|---|---|---|---|
| config | 0,00 · 0,00 · **1,00** | removido | removido |
| llm | 0,20 · 0,00 · **0,80** | removido | removido |
| tickets | 0,50 · 0,00 · 0,50 | removido | removido |
| ports | — | 0,14 · 1,00 · 0,14 | 0,14 · 1,00 · 0,14 |
| adapters.gateway | — | 0,67 · 0,00 · 0,33 | 0,67 · 0,00 · 0,33 |
| adapters.tickets_file | — | 0,67 · 0,00 · 0,33 | 0,67 · 0,00 · 0,33 |
| classification | 0,75 · 0,00 · 0,25 | 0,75 · 0,00 · 0,25 | 0,60 · 0,00 · 0,40 |
| extraction | 0,75 · 0,00 · 0,25 | 0,75 · 0,00 · 0,25 | 0,60 · 0,00 · 0,40 |
| suggestion | 0,75 · 0,00 · 0,25 | 0,67 · 0,00 · 0,33 | 0,50 · 0,00 · 0,50 |
| report | 0,80 · 0,00 · 0,20 | 0,75 · 0,00 · 0,25 | 0,60 · 0,00 · 0,40 |
| report_jobs | — | — | 0,50 · 0,00 · 0,50 |
| api | — | — | 0,86 · 0,00 · 0,14 |
| main | 1,00 · 0,00 · 0,00 | 1,00 · 0,00 · 0,00 | 1,00 · 0,00 · 0,00 |
| schemas | 0,00 · 0,00 · 1,00 (estável) | 0,00 · 0,00 · 1,00 (estável) | 0,00 · 0,00 · 1,00 (estável) |
| errors | — | 0,00 · 0,00 · 1,00 (estável) | 0,00 · 0,00 · 1,00 (estável) |

Leitura dos três gráficos:

- **v1-coupled**: `config` e `llm` estão na zona de dor, e não por acaso: são concretos, voláteis (nome de modelo, chave, URL, SDK) e todo mundo depende deles (Ca = 6 e 4). É exatamente onde o cenário dói: trocar modelo exige mexer no código de que todos dependem, e a queda de um provider passa por um módulo que todas as features importam. As features ficam perto da Main Sequence, mas só porque importam o concreto.
- **v2-decoupled**: `llm` virou a porta `ports.LLMGateway` (A = 1, no canto estável e abstrato) e o adaptador `adapters.gateway`, importado só pelo ponto de composição; `config` deixou de existir (o ambiente é lido em `main.py` e os valores chegam pelo construtor); `tickets` virou porta + adaptador. As features passaram a depender da abstração, não do SDK. O caminho até aqui, com o piloto que piorou o D do adaptador antes de melhorar, está em `docs/refactoring-plan.md`.
- **main**: a estrutura da v2 se mantém com as peças novas fora da zona: a camada HTTP (`api`) e a execução assíncrona do relatório (`report_jobs`). As features ganharam um dependente (`api`, que monta as rotas a partir delas), por isso o I delas caiu para 0,60 e 0,50, ainda fora da zona.

O componente que chama o gateway é `adapters.gateway` (`app/helpdesk/adapters/gateway.py`): nenhuma feature o importa, só `main.py`.

**Exceções declaradas** (ADR 0008): `schemas` (tipos do contrato das features) e `errors` (exceções do domínio) ficam em D = 1,00 por serem tipos de valor sem dependências e sem comportamento, estáveis por natureza. Nenhum outro componente está na zona de dor.

## Tabela de capacidades

A aplicação conhece só a primeira coluna. Os destinos ficam em `gateway/config.yaml`.

| capacidade lógica | feature | modelo primário | fallback técnico | política com modelo fraco | máximo de tentativas por destino |
|---|---|---|---|---|---|
| `classify-ticket` | F1 Classificar ticket | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | aceita: `anthropic/claude-fake-mini` | primário 2, fallback técnico 2, modelo fraco 2 |
| `suggest-reply` | F2 Sugerir resposta | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | aceita: `openai/gpt-fake-mini` | primário 2, fallback técnico 2, modelo fraco 2 |
| `summarize-topics` | F3 Relatório de temas | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | aceita: `openai/gpt-fake-mini` | primário 2, fallback técnico 2, modelo fraco 2 |
| `extract-order` | F4 Extrair dados do pedido | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | **não aceita**: falha explícita | primário 2, fallback técnico 2 |

As 2 tentativas valem para `500` e `429` (1 tentativa + 1 retry com backoff, no gateway). Um timeout conta 1 tentativa e vai direto ao próximo destino. O SDK da aplicação não repete nada (`max_retries=0`). Timeout por tentativa: 3 s em `classify-ticket` e `extract-order`, 15 s em `summarize-topics`, 4 s até o primeiro trecho em `suggest-reply` (ADR 0004).

## Tabela de fallback

Os dois modelos `large` indisponíveis (ex.: `gpt-fake-large` e `claude-fake-large` em `error_500`):

| feature | o que acontece | resposta | status |
|---|---|---|---|
| F1 Classificar ticket | responde com `claude-fake-mini` (saída idêntica à do large em 300/300 tickets) | `{"ticket_id", "category", "priority"}` | `200` |
| F2 Sugerir resposta | responde com `gpt-fake-mini`, em streaming: texto do mesmo assunto, ~56% mais curto | eventos `data: {"chunk"}` e `event: end` | `200` |
| F3 Relatório de temas | os lotes são resumidos com `gpt-fake-mini` (saída idêntica por lote) | tarefa chega a `done`; relatório completo | `202`, depois `303` e `200` |
| F4 Extrair dados do pedido | não chama modelo fraco: o mini erra o número do pedido em ~24% dos tickets e perde o produto | `{"detail": "A capacidade extract-order não respondeu (status 500 no gateway)"}` | `503` |

Com os dois providers inteiros fora (inclusive os `mini`): F1 e F4 respondem `503` com motivo; F2 responde `503` antes de abrir o stream; F3 aceita o pedido (`202`) e a tarefa chega a `failed` com `reason` em poucos segundos. A decisão e a evidência de cada linha estão no ADR 0005.

## Fluxos

### F1 Classificar ticket: síncrono (resultado completo em ~1,2 s; timeout explícito)

```bash
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

`200 {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}`. Sem nenhum destino disponível: `503 {"detail": "..."}`.

### F2 Sugerir resposta: streaming (SSE, primeiro trecho em ~0,8 s)

```bash
curl -sN -X POST localhost:8000/tickets/reply-suggestion -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

`200` com `Content-Type: text/event-stream`:

```
data: {"chunk": "Olá!"}
data: {"chunk": " Sint"}
...
event: end
data: {"ticket_id": "TK-00042"}
```

Se a geração falhar no meio (ex.: `midstream_error`), o stream termina com `event: error` e `data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}`. Se nenhum destino conseguir começar a gerar, a resposta é `503` JSON, sem abrir o stream.

### F3 Relatório de temas: assíncrono (Asynchronous Request-Reply)

```bash
curl -si -X POST localhost:8000/reports/topics -H "Content-Type: application/json" \
  -d '{"start": "2026-08-01", "end": "2026-08-31"}'
```

`202 Accepted` em milissegundos, com `Location: /reports/topics/status/<id>`, `Retry-After: 5` e corpo `{"id", "state": "pending", "status_url"}` (os campos do corpo são um complemento ao contrato sugerido). Depois, a cada `Retry-After` segundos:

```bash
curl -si localhost:8000/reports/topics/status/<id>
```

- `200 {"state": "running", "progress": "2400/5000"}` enquanto roda (`pending` antes de começar);
- `200 {"state": "failed", "progress": "...", "reason": "..."}` se não conseguir terminar;
- `303 See Other` com `Location: /reports/topics/<id>` quando termina.

```bash
curl -s localhost:8000/reports/topics/<id>
# ou, seguindo o redirecionamento a partir do status:
curl -sL localhost:8000/reports/topics/status/<id>
```

`200 {"start": "2026-08-01", "end": "2026-08-31", "total_tickets": 5000, "topics": [...]}`. O mês inteiro fica pronto em ~11 s (34 lotes em paralelo); se a tarefa não consegue terminar, chega a `failed` em até 55 s. Período inválido (`start` depois de `end`) é recusado na hora com `422`.

### F4 Extrair dados do pedido: síncrono (~1,1 s; timeout explícito)

```bash
curl -s -X POST localhost:8000/tickets/extraction -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-00500", "text": "Tenho aqui a nota fiscal 530720. O smartwatch veio quebrado na caixa, pedido #605065."}'
```

`200 {"ticket_id": "TK-00500", "order_number": "#605065", "product": "smartwatch"}`. Sem modelo `large` disponível: `503 {"detail": "..."}`.

## Troca de modelo

Arquivo: `gateway/config.yaml`. O que alterar: o campo `model` do destino da capacidade (o bloco cujo `model_name` é o nome lógico). Exemplo, trocar o primário da classificação para o modelo barato:

```yaml
  - model_name: classify-ticket
    litellm_params:
      model: openai/gpt-fake-mini        # era openai/gpt-fake-large
```

Comando (reinicia só o gateway; a aplicação não é reconstruída nem reiniciada):

```bash
docker compose restart gateway
```

Conferência:

```bash
docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)   # anote antes da troca
docker compose up -d --wait gateway                                    # espera o gateway ficar saudável
curl -s -X POST localhost:8000/tickets/classification -H "Content-Type: application/json" \
  -d '{"ticket_id": "TK-1", "text": "Fui cobrado duas vezes"}'
curl -s "localhost:8090/admin/calls?last=1"                            # model: gpt-fake-mini
docker inspect -f '{{.State.StartedAt}}' $(docker compose ps -q app)   # o mesmo de antes
```

Para mudar de provider, troque também `api_base` e `api_key` pelos do outro provider (os valores estão nos outros destinos do mesmo arquivo). Para desfazer, volte o `model` e reinicie o gateway de novo.

## Roteiro de governança

As chaves de demonstração são criadas automaticamente na subida do gateway (`gateway/keys.json`, ADR 0006). As chamadas vão direto ao gateway (`localhost:4000`), como faria qualquer aplicação com a sua chave virtual. Para repetir o roteiro do zero: `docker compose restart gateway && docker compose up -d --wait gateway` (zera o gasto da chave de demonstração).

Recusa por orçamento (chave `demo-budget`, orçamento de US$ 0,0001; uma classificação custa ~US$ 0,00013):

```bash
curl -s -X POST localhost:8090/admin/reset
for i in 1 2; do
  curl -s -w "  -> HTTP %{http_code}\n" localhost:4000/v1/chat/completions \
    -H "Authorization: Bearer sk-demo-budget-0001" -H "Content-Type: application/json" \
    -d '{"model": "classify-ticket", "messages": [{"role": "user", "content": "TASK: classify\nFui cobrado duas vezes"}]}'
  sleep 1
done
curl -s "localhost:8090/admin/calls?last=10"
```

Esperado: a 1ª chamada responde `200` e consome o orçamento; a 2ª é recusada com `HTTP 429` e `"type": "budget_exceeded"` (`Budget has been exceeded! Key=demo-budget ...`). `/admin/calls` tem **1** chamada.

Recusa por limite de requisições (chave `demo-rpm`, 2 requisições por minuto):

```bash
curl -s -X POST localhost:8090/admin/reset
for i in 1 2 3; do
  curl -s -w "  -> HTTP %{http_code}\n" localhost:4000/v1/chat/completions \
    -H "Authorization: Bearer sk-demo-rpm-0001" -H "Content-Type: application/json" \
    -d '{"model": "classify-ticket", "messages": [{"role": "user", "content": "TASK: classify\nFui cobrado duas vezes"}]}'
done
curl -s "localhost:8090/admin/calls?last=10"
```

Esperado: as 2 primeiras respondem `200`; a 3ª é recusada com `HTTP 429` (`Rate limit exceeded ... Limit type: requests. Current limit: 2`). `/admin/calls` tem **2** chamadas: a recusada não chegou ao provider. (Para repetir, espere o minuto virar.)

A chave da própria aplicação (`helpdesk-app`) também tem orçamento (US$ 200 a cada 30 dias, ADR 0001) e limite (600 requisições por minuto).

## Mapa de decisões

| ADR | nível | resumo |
|---|---|---|
| [0001](docs/adr/0001-providers-aceitos-e-teto-de-gasto.md) | corporativa | Só OpenAI e Anthropic, sempre via gateway, com teto de US$ 200 a cada 30 dias para o helpdesk |
| [0002](docs/adr/0002-ai-gateway-litellm.md) | solução | LiteLLM Proxy self-hosted entre a aplicação e os providers, com a configuração versionada em `gateway/` |
| [0003](docs/adr/0003-modo-de-execucao-por-feature.md) | solução | F1 e F4 síncronas com timeout, F2 em streaming SSE, F3 assíncrona (202, status, 303), pela árvore de decisão |
| [0004](docs/adr/0004-resiliencia-timeout-retry-fallback-tecnico.md) | solução | Timeout por tentativa, 2 tentativas por destino com backoff e fallback para o large do outro provider, tudo no gateway |
| [0005](docs/adr/0005-fallback-com-modelo-fraco-por-feature.md) | solução | Mini aceito em F1, F2 e F3; F4 falha explicitamente, com a comparação large × mini como evidência |
| [0006](docs/adr/0006-governanca-chaves-orcamento-limites.md) | solução | Chaves virtuais com orçamento e limite de requisições, provisionadas na subida; justifica o serviço `gateway-db` |
| [0007](docs/adr/0007-capacidades-logicas.md) | solução | Uma capacidade lógica por feature; modelos físicos e cadeia de fallback só no gateway |
| [0008](docs/adr/0008-leitura-da-metrica-de-acoplamento.md) | software | Leitura da métrica: `schemas` e `errors` declarados estáveis por natureza; nenhum outro componente na zona de dor |
| [0009](docs/adr/0009-portas-adaptadores-e-ponto-de-composicao.md) | software | Porta `LLMGateway`, adaptador único para o gateway e ponto de composição em `main.py` |

Plano de refatoração, piloto, revisões e handoff para o agente: [docs/refactoring-plan.md](docs/refactoring-plan.md).
