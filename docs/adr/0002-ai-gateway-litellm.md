# 0002. Colocar um AI Gateway self-hosted (LiteLLM Proxy) entre a aplicação e os providers

- Status: aceita
- Data: 2026-12-06
- Nível: solução

## Contexto

Na v1 a aplicação depende do que há de mais volátil na IA: provider, nome do modelo, formato da API (Chat Completions × Messages) e credencial. A métrica mostra isso: `llm` (os dois SDKs) e `config` (modelos e chaves) estavam na zona de dor (D = 0,80 e 1,00), e trocar um modelo exigia mudar código e reconstruir a imagem. Retry, timeout e fallback não existiam (valiam os padrões dos SDKs: 600 s de timeout e 2 retries). O desafio exige um gateway self-hosted no compose, sem depender de serviço externo.

## Opções consideradas

1. Biblioteca dentro da aplicação (ex.: SDK do LiteLLM como pacote): resolve o formato, mas credenciais, orçamento e troca de modelo continuam dentro do processo da aplicação.
2. Gateway SaaS: proibido (o avaliador precisa subir tudo localmente).
3. LiteLLM Proxy como serviço `gateway` no compose, falando a API Chat Completions para a aplicação.
4. Escrever um proxy próprio.

## Decisão

Opção 3. O LiteLLM Proxy (`ghcr.io/berriai/litellm:v1.102.1`, a versão testada pelo provider simulado) fica entre `app` e `provider-fake`:

```
edge (nginx) -> app (FastAPI) -> gateway (LiteLLM) -> provider-fake (openai | anthropic)
                                   |
                                   +-> gateway-db (Postgres: chaves, gasto, orçamento)
```

A aplicação fala um único formato (Chat Completions, via SDK `openai` apontado para o gateway), pede capacidades por nome lógico (ADR 0007) e se autentica com uma chave virtual. O gateway concentra credenciais dos providers, tradução de formato, timeout, retry, fallback (ADRs 0004 e 0005), preço por token e governança (ADR 0006). A configuração é versionada em `gateway/config.yaml` e montada no container: mudar um destino exige só `docker compose restart gateway`.

Ele foi preferido à opção 1 porque tira credencial e política do processo da aplicação, e à opção 4 porque já entrega chaves virtuais, orçamento, rate limit, retry policy e fallbacks.

## Consequências

- A aplicação deixa de conhecer provider, modelo físico e chaves; o código que fala com o gateway fica em um único componente (`adapters.gateway`).
- Novo ponto único no caminho de toda chamada: se o gateway cai, todas as features de IA caem. Aceito no escopo (um container local); em produção pediria réplicas.
- Novas peças a operar: o gateway e o banco dele (ADR 0006).
- Limitações da ferramenta encontradas e tratadas:
  - `retry_policy` só é respeitada dentro de `router_settings` (em `litellm_settings` o LiteLLM repetia timeouts);
  - a imagem tem um executável Python chamado `test` no PATH, que quebra `["CMD", "test", ...]`; o healthcheck usa `CMD-SHELL`;
  - as chaves virtuais vivem no banco e não há forma declarativa de criá-las no `config.yaml`: `gateway/start.sh` sobe o proxy e roda `gateway/bootstrap_keys.py`, que cria ou atualiza as chaves de `gateway/keys.json` pela API administrativa, sem passo manual. O healthcheck só fica verde depois disso;
  - um erro no meio de um stream não tem fallback no gateway (parte do texto já foi entregue): a aplicação converte a falha em evento `error` do SSE (ADR 0003).

## Evidência

- `docker compose config` mostra o serviço `gateway` com `env_file: .env` (chaves dos providers) e o serviço `app` só com `GATEWAY_URL` e `GATEWAY_API_KEY`.
- `curl -s "localhost:8090/admin/calls?last=5"` depois de qualquer chamada pela borda: as chamadas chegam ao provider vindas do gateway, com o modelo físico configurado em `gateway/config.yaml`.
