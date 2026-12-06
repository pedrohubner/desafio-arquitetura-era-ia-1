# 0003. Decidir o modo de execução feature por feature: F1 e F4 síncronas, F2 streaming, F3 assíncrona

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1 as quatro features respondem de forma síncrona e sem timeout. Medido pela borda: F1 em ~1,2 s, F4 em ~1,1 s, F2 em ~16 s sem nenhum byte antes do fim, e F3 do mês inteiro em ~340 s (34 lotes de ~10 s, um depois do outro), o que a borda encerra com `504` aos 30 s. A borda (`edge/nginx.conf`, que não pode mudar) corta qualquer requisição que passe 30 s sem enviar um byte: é o orçamento de latência mais curto da cadeia, e não é nosso. A árvore de decisão aplicada a cada feature: **alguém está esperando agora?**, **cabe no orçamento de latência?**, **é consumível aos poucos?**

## Opções consideradas

Para cada feature: síncrono (resposta inteira no corpo), streaming (SSE, texto chegando aos poucos na mesma conexão) e assíncrono (Asynchronous Request-Reply: 202, URL de status, resultado depois).

## Decisão

### F1 Classificar ticket: síncrono, com timeout

- Alguém está esperando agora? Sim: o cliente aguarda a confirmação na tela, na abertura do ticket.
- Cabe no orçamento? Sim: saída curta de valores fixos, ~1,2 s com o modelo large (requisito: 3 s).
- Consumível aos poucos? Não: `category` e `priority` só servem inteiros.

Síncrono, com orçamento de 12 s na aplicação (`timeout=12` em `main.py`, passado ao SDK) e 3 s por tentativa no gateway. Com o primário travado (`timeout`), o gateway desiste em 3 s e vai ao equivalente do outro provider: resposta em ~4,5 s. Se nada responder, 503 explícito bem antes dos 15 s.

### F2 Sugerir resposta: streaming (SSE)

- Alguém está esperando agora? Sim: o atendente olha a tela.
- Cabe no orçamento? Não como resposta inteira: ~600 tokens a 40 tokens/s dão ~16 s de tela parada; cabe nos 30 s da borda, mas não na expectativa de quem espera.
- Consumível aos poucos? Sim: o atendente começa a ler e editar assim que o texto aparece.

Streaming SSE (`Content-Type: text/event-stream`): eventos `data: {"chunk": ...}`, `event: end` no fim e `event: error` se a geração falhar no meio (o status 200 já foi enviado). O primeiro trecho chega em ~0,8 s. A aplicação espera o primeiro trecho antes de abrir o stream: se nenhum destino do gateway conseguir começar, o atendente recebe um 503 explícito em vez de um stream vazio. A resposta leva `X-Accel-Buffering: no`, porque o nginx da borda acumula respostas por padrão e entregaria o texto em bloco. Assíncrono foi descartado: alguém está olhando agora, e polling só atrasaria o primeiro trecho.

### F3 Relatório de temas: assíncrono (Asynchronous Request-Reply)

- Alguém está esperando agora? Não: quem pede é um painel interno, ninguém fica olhando para ele.
- Cabe no orçamento? Não de forma confiável: o tempo cresce com o período pedido (é entrada do usuário) e com a saúde dos providers. Com os 34 lotes do mês em paralelo leva ~11 s no modo normal, mas ~26 s com o primário travado e até ~48 s para descobrir que nenhum provider responde: acima dos 30 s da borda. Responder síncrono "porque hoje cabe" seria acertar o requisito por acidente.
- Consumível aos poucos? Não: o relatório só vale completo (as contagens somam os lotes).

`POST /reports/topics` valida o período e responde `202 Accepted` em milissegundos com `Location: /reports/topics/status/{id}` e `Retry-After: 5`. O status responde `200` com `pending`, `running` (com `progress`, ex.: `2400/5000`) ou `failed` (com `reason`), e `303 See Other` para `/reports/topics/{id}` quando o estado é `done`. O painel não expõe callback, por isso polling e não webhook. Streaming foi descartado: manteria a conexão aberta por quase um minuto sem nada útil para mostrar.

Os lotes rodam em paralelo (até 34 chamadas simultâneas, o mês inteiro numa rodada) e são agregados na ordem original, para o resultado ser idêntico ao da v1. Um lote que falha (depois dos fallbacks do gateway) cancela os demais e leva a tarefa a `failed`. Prazo total da tarefa: 55 s; ao estourar, `failed` (nunca fica presa em `running`). O prazo cabe na cadeia do gateway: 15 s por destino × 3 destinos = 45 s no pior caso por lote. Medido: `done` em 11 s (normal), 26 s (primário travado), 27 s (primário lento); `failed` em 48 s com os dois providers travados e em ~7 s com os dois em `error_500`. O estado fica em memória do processo: sobreviver a reinício está fora do escopo, e por isso não há fila nem banco extra.

### F4 Extrair dados do pedido: síncrono, com timeout

- Alguém está esperando agora? Quem consome é a automação de troca e devolução, que precisa do resultado para seguir.
- Cabe no orçamento? Sim: saída curta, ~1,1 s.
- Consumível aos poucos? Não: um JSON com dois campos.

Síncrono, com o mesmo orçamento de F1 (12 s na aplicação, 3 s por tentativa no gateway). Sem fallback para modelo fraco (ADR 0005): sem modelo confiável, 503 explícito.

## Consequências

- Nenhuma feature depende da paciência da borda: as síncronas terminam bem antes de 30 s, F2 envia bytes continuamente e F3 libera a conexão na hora.
- F3 passa a ter estado (tarefas em memória) e um contrato de polling que o painel precisa seguir; perder o processo perde as tarefas em andamento.
- F2 muda de contrato (SSE): o cliente precisa consumir eventos. A suíte de caracterização das tags guarda o contrato antigo; a da `main` foi atualizada.
- O desistir da borda (504) deixa de gerar trabalho órfão: F3 não depende da conexão, e as demais têm timeout.

## Evidência

`pytest tests/acceptance/test_flows.py` (pela borda): F1 ≤ 3 s; F2 com primeiro trecho ≤ 1,5 s e antes da metade do tempo total, terminando em `event: end`; F3 com 202 em ≤ 1 s, 303 e `total_tickets` = 5000, com 34 chamadas `topics` em `/admin/calls`. `tests/acceptance/test_resilience.py` cobre `midstream_error` (evento `error`), F1 com primário em `timeout` (≤ 15 s) e F3 com os dois providers fora (`failed` com motivo em ≤ 60 s).
