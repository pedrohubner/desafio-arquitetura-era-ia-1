# 0005. Fallback com modelo fraco: aceitar o mini em F1, F2 e F3; falhar explicitamente em F4

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Quando nenhum modelo large está disponível, o gateway pode responder com um modelo `mini` (mais rápido e barato, e pior). A pergunta não é se o gateway consegue, é se uma resposta pior é melhor que nenhuma, para quem consome cada feature. Antes de decidir, as quatro tarefas foram chamadas nos dois tamanhos com tickets reais de `data/tickets.jsonl` (`python scripts/compare_models.py`, resultado em `docs/evidence/model-comparison.md`):

| tarefa | large × mini (300 tickets) |
|---|---|
| classify | 300/300 saídas idênticas |
| extract | 45 números de pedido diferentes entre 184 tickets que citam pedido (~24%), e o produto sempre `null` no mini (54 produtos perdidos) |
| suggest | mesmo assunto e mesma abertura (20/20), texto ~56% mais curto (~1.070 × ~2.430 caracteres) |
| topics | lotes de 150 tickets com saída idêntica |

O erro da extração é sistemático: o mini pega o primeiro número de seis dígitos do texto, que muitas vezes é a nota fiscal. Exemplo: "Tenho aqui a nota fiscal 530720 (...) pedido #605065" → large `#605065`, mini `#530720`.

## Opções consideradas

1. Nunca usar mini: sem large, todas as features falham.
2. Sempre usar mini como último recurso, em todas as features.
3. Decidir por feature, pelo custo de uma resposta pior para quem a consome.

## Decisão

Opção 3. O destino `<capacidade>-economy` fica depois do fallback técnico (ADR 0004), no provider do backup, e só existe onde a resposta pior é aceitável.

### F1 Classificar ticket: aceita mini (`classify-ticket-economy` → `claude-fake-mini`)

Nenhuma diferença observada em 300 tickets; a classificação é revisável depois pelo atendente. Sem resposta, o cliente fica sem confirmação na abertura do ticket. Resposta: 200 com a classificação.

### F2 Sugerir resposta: aceita mini (`suggest-reply-economy` → `gpt-fake-mini`)

A sugestão é mais curta, mas do mesmo assunto, e um humano (o atendente) lê e edita tudo antes de enviar. Uma sugestão curta ajuda mais que nenhuma. Resposta: 200 em streaming, texto mais curto.

### F3 Relatório de temas: aceita mini (`summarize-topics-economy` → `gpt-fake-mini`)

Saída idêntica por lote; o relatório é interno e ninguém o espera em tempo real. Resposta: a tarefa chega a `done` e o relatório tem os 5.000 tickets.

### F4 Extrair dados do pedido: não aceita mini, falha explicitamente

A extração alimenta uma automação de troca e devolução **sem revisão humana**. Com o mini, cerca de 1 em 4 pedidos sairia com o número errado e nenhum com produto: uma troca errada custa frete, estoque e cliente, e o erro é silencioso (o formato `#NNNNNN` é válido). Falhar é melhor: a automação recebe `503` com o motivo e pode reter o ticket para tratamento manual. Por isso `extract-order` não tem destino `-economy` no gateway.

## Consequências

- Com os dois larges fora, F1, F2 e F3 continuam funcionando (mais baratos e, em F2, com texto mais curto); F4 para, de forma visível.
- O mini é chamado só depois de 2 tentativas no primário e 2 no backup: o custo extra de latência é ~4 s em F1.
- A decisão vale para o comportamento observado do mini; se o modelo por trás de `-economy` mudar, a comparação precisa ser refeita (`scripts/compare_models.py`).

## Evidência

`pytest tests/acceptance/test_resilience.py::TestSemNenhumLarge` (os dois larges em `error_500`):

- F1: 200, `/admin/calls` = `gpt-fake-large ×2, claude-fake-large ×2, claude-fake-mini`;
- F2: 200 em streaming, termina em `event: end`, texto < 2.000 caracteres, último destino `gpt-fake-mini`;
- F3: `done`, `total_tickets` correto, chamadas `topics` terminando em `gpt-fake-mini`;
- F4: 503 com `detail` citando `extract-order`, e nenhuma chamada a modelo mini.
