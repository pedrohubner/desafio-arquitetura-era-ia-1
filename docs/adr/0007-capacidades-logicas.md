# 0007. Pedir capacidades lógicas, uma por feature, e mapear modelos físicos só no gateway

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1 o nome do modelo físico estava em `app/helpdesk/config.py` (`CLASSIFICATION_MODEL = "gpt-fake-large"` etc.) e o provider estava implícito em qual função a feature chamava (`call_openai` ou `call_anthropic`). Trocar um modelo exigia mudar código e reconstruir a imagem: medido no diagnóstico, `docker compose restart app` depois de editar o código continuou chamando `gpt-fake-large`; só `docker compose up -d --build app` levou a chamada ao `gpt-fake-mini`.

## Opções consideradas

1. Nome lógico genérico por tamanho (ex.: `large`, `small`), compartilhado entre features.
2. Nome lógico por provider (ex.: `openai-default`).
3. Um nome lógico por capacidade de negócio (uma por feature), com os destinos físicos e a cadeia de fallback definidos no gateway.

## Decisão

Opção 3, porque cada feature tem exigências diferentes (tempo, qualidade, tolerância ao mini: ADR 0005), e um nome compartilhado obrigaria todas a trocar de modelo juntas.

| capacidade | feature | primário | fallback técnico | modelo fraco |
|---|---|---|---|---|
| `classify-ticket` | F1 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | `anthropic/claude-fake-mini` |
| `suggest-reply` | F2 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | `openai/gpt-fake-mini` |
| `summarize-topics` | F3 | `anthropic/claude-fake-large` | `openai/gpt-fake-large` | `openai/gpt-fake-mini` |
| `extract-order` | F4 | `openai/gpt-fake-large` | `anthropic/claude-fake-large` | nenhum (falha explícita) |

Os primários mantêm o provider de cada feature na v1 (F1 e F4 na OpenAI, F2 e F3 na Anthropic), para que a v2 tivesse o mesmo comportamento. Os destinos de fallback são nomes próprios no gateway (`<capacidade>-backup` e `<capacidade>-economy`), ligados pela lista `fallbacks`. A aplicação conhece só os quatro nomes da primeira coluna, definidos no ponto de composição (`app/helpdesk/main.py`), e a chave virtual dela só tem acesso a eles.

Trocar o modelo físico de uma capacidade: editar o `model` do destino em `gateway/config.yaml` e rodar `docker compose restart gateway`. A aplicação não é reconstruída nem reiniciada.

## Consequências

- `grep -rE "gpt-fake|claude-fake" app/` não retorna nada.
- Trocar modelo é mudança de configuração, revisável como qualquer diff, e afeta uma feature por vez.
- Durante o reinício do gateway (~10 s) as chamadas falham com erro explícito; trocar modelo em horário de pico pede cuidado.
- O nome lógico passa a ser contrato entre aplicação e gateway: renomear uma capacidade exige mudar os dois.

## Evidência

Com `classify-ticket` apontado para `openai/gpt-fake-mini` e `docker compose restart gateway`, a chamada seguinte a F1 apareceu em `/admin/calls` como `openai gpt-fake-mini classify`, e o `StartedAt` do container `app` não mudou (passo a passo no README, seção "Troca de modelo").
