# 0006. Governar o uso com chaves virtuais, orçamento e limite de requisições no gateway (com Postgres)

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

O requisito 5 pede pelo menos uma chave com orçamento e uma com limite de requisições, com a recusa acontecendo no gateway **antes** de chegar ao provider, e chaves criadas sem passo manual. O ADR 0001 fixa um teto mensal de gasto para o helpdesk. No LiteLLM, chaves virtuais, gasto acumulado e orçamento só existem com um banco de dados; e ele não conhece o preço dos modelos simulados (calcularia custo zero e nenhum orçamento estouraria).

## Opções consideradas

1. Só a master key do gateway para todos: sem orçamento nem limite por consumidor.
2. Controlar gasto e limite na aplicação: cada aplicação reimplementaria a regra, e a credencial continuaria perto dela.
3. Chaves virtuais do LiteLLM, persistidas em Postgres, com preços declarados por destino e provisionamento automático.

## Decisão

Opção 3.

| chave (alias) | valor | uso | orçamento | limite | capacidades |
|---|---|---|---|---|---|
| `helpdesk-app` | `HELPDESK_GATEWAY_KEY` do `.env` | a aplicação | US$ 200 / 30 dias (ADR 0001) | 600 req/min | as 4 capacidades |
| `demo-budget` | `sk-demo-budget-0001` | roteiro de governança | US$ 0,0001 (uma classificação custa ~US$ 0,00013) | — | `classify-ticket` |
| `demo-rpm` | `sk-demo-rpm-0001` | roteiro de governança | — | 2 req/min | `classify-ticket` |

- Preços: `input_cost_per_token` e `output_cost_per_token` em cada destino de `gateway/config.yaml`, copiados da tabela do README do provider simulado.
- Provisionamento: `gateway/keys.json` é a fonte; `gateway/start.sh` sobe o proxy e roda `gateway/bootstrap_keys.py`, que cria cada chave (ou a atualiza, se já existe) pela API administrativa com a master key. A chave `demo-budget` volta a gasto zero a cada reinício do gateway, para o roteiro ser repetível. O healthcheck só fica verde depois disso, então `docker compose up --wait` já entrega as chaves prontas.
- Master key (`LITELLM_MASTER_KEY`) e chaves dos providers ficam só no ambiente do serviço `gateway`.

### Serviço `gateway-db` (Postgres)

Serviço extra no compose, exigido pelo requisito 5 (orçamento e chaves virtuais): o LiteLLM guarda chaves, gasto acumulado e orçamentos no banco e não oferece isso sem ele. Imagem pública `postgres:17`, sem volume nomeado: um `docker compose down` zera chaves e gasto, e o bootstrap os recria na subida seguinte. Reiniciar só o gateway (como na troca de modelo) não apaga nada. Não é usado pela aplicação.

## Consequências

- O gateway recusa com `429` (`budget_exceeded` ou `Rate limit exceeded`) sem chamar o provider; para a aplicação, isso chega como `ModelUnavailable` (503 nas síncronas, `failed` no relatório).
- Mais uma peça a operar (o banco). Estado de gasto local e efêmero: aceitável no escopo, insuficiente para produção (pediria volume e backup).
- O limite de 600 req/min da aplicação cabe o relatório do mês (34 chamadas) e o uso interativo; precisa ser revisto se o volume crescer.

## Evidência

Roteiro de governança do README: a chave `demo-budget` passa na primeira chamada e é recusada com `429 budget_exceeded` na segunda; a `demo-rpm` passa duas vezes e é recusada na terceira dentro do mesmo minuto. Em ambos os casos `/admin/calls` registra só as chamadas aceitas (1 e 2).
