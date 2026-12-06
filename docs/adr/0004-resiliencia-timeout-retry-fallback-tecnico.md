# 0004. Timeout, retry e fallback técnico no gateway; a aplicação só define o orçamento de latência

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1, nenhuma chamada tinha timeout ou retry configurados: valiam os padrões dos SDKs `openai` 3.19 e `anthropic` 1.8, **600 s de timeout de leitura e 2 retries** (medido no container: `DEFAULT_TIMEOUT = Timeout(connect=5, read=600)`, `DEFAULT_MAX_RETRIES = 2`). Contra os 30 s da borda, isso significa: com o provider em `error_500`, 3 chamadas registradas em `/admin/calls` e um `500` para o cliente; com o provider em `timeout`, a borda devolve `504` aos 30 s e a chamada continua pendurada no provider. E na queda de um provider, as features presas a ele param, embora o outro provider tenha um modelo equivalente. A pista do desafio também vale: retries configurados em mais de um lugar (SDK, gateway, aplicação) se multiplicam.

## Opções consideradas

1. Retry e fallback na aplicação (código por feature).
2. Retry no SDK da aplicação e fallback no gateway.
3. Timeout por tentativa, retry e fallback técnico no gateway; a aplicação só define o orçamento total de latência de cada chamada e não repete nada.

## Decisão

Opção 3. Cada mecanismo e onde ele mora:

| mecanismo | onde | configuração |
|---|---|---|
| retry | gateway | `router_settings.num_retries: 1` e `retry_policy`: 500 e 429 repetem 1 vez (2 tentativas no destino), com o backoff exponencial do LiteLLM (~0,5 a 1,5 s entre tentativas, visível nos `ts` de `/admin/calls`); timeout, 400 e 401 não repetem no mesmo destino |
| timeout por tentativa | gateway | `timeout` por destino em `gateway/config.yaml`: 3 s em `classify-ticket` e `extract-order` (normal ~1,2 s), 15 s em `summarize-topics` (normal ~10 s), 30 s em `suggest-reply` com `stream_timeout: 4` até o primeiro trecho |
| fallback técnico | gateway | `router_settings.fallbacks`: cada capacidade cai para `<capacidade>-backup`, o modelo large equivalente no outro provider |
| sem retry no cliente | aplicação | `AsyncOpenAI(max_retries=0)` em `adapters/gateway.py`: o SDK não repete, para não multiplicar as tentativas do gateway |
| orçamento total de latência | aplicação | `timeout` passado ao SDK por feature em `main.py`: 12 s para F1, F2 (até o primeiro trecho) e F4; 50 s por lote em F3, mais o prazo de 55 s da tarefa (que cobre os 3 destinos × 15 s do gateway) |
| sem circuit breaker | gateway | `disable_cooldowns: true`: fora de escopo; cada requisição percorre a mesma cadeia, o que deixa o comportamento previsível em `/admin/calls` |

**Número máximo de tentativas por destino: 2** no primário, 2 no fallback técnico e 2 no modelo fraco (onde existe). Timeout conta 1 tentativa (não se repete). Pior caso de F1 com todos os destinos em `error_500`: 6 chamadas; com o primário em `timeout`: 1 chamada de 3 s e o sucesso no backup.

Repetir um timeout foi descartado: com 3 s por tentativa, repetir no mesmo destino travado gastaria o orçamento de F1 sem chance real de sucesso; ir direto ao outro provider resolve em ~4,5 s.

## Consequências

- Uma política só, num lugar só, igual para toda capacidade e auditável em `/admin/calls`.
- A aplicação não sabe que existe fallback: ela vê sucesso ou `ModelUnavailable` (que vira 503, evento `error` ou `failed`).
- Os timeouts por tentativa precisam acompanhar o modelo: trocar uma capacidade por um modelo mais lento exige rever o `timeout` daquele destino no mesmo arquivo.
- Um erro no meio de um stream não tem fallback (o texto parcial já saiu): é tratado como falha explícita (ADR 0003).

## Evidência

`pytest tests/acceptance/test_resilience.py`:

- primário em `error_500` (F1, F2, F4): `/admin/calls` mostra 2 tentativas no primário com status 500 seguidas do sucesso no large do outro provider, por exemplo `gpt-fake-large 500, gpt-fake-large 500, claude-fake-large 200`;
- F1 com o provider primário em `timeout`: resposta 200 em ~4,5 s, com `gpt-fake-large 504` (uma única tentativa) e `claude-fake-large 200`.
