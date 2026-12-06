# Plano de refatoração: da v1-coupled à v2-decoupled

Objetivo: tirar a aplicação da dependência direta de provider, modelo, formato de API e credencial, sem mudar o comportamento externo. Juízes: a suíte `tests/characterization/` (comportamento) e `metrics/coupling.py` (estrutura). Escopo: só `app/helpdesk/`, mais o serviço `gateway` que passa a ficar na frente dos providers.

## Ponto de partida (v1-coupled)

Medido com `python metrics/coupling.py <checkout v1>/app/helpdesk --name v1-coupled`:

| componente | Ca | Ce | I | A | D | leitura |
|---|---|---|---|---|---|---|
| config | 6 | 0 | 0,00 | 0,00 | **1,00** | zona de dor; volátil (nome de modelo, chave, URL) e todo mundo depende dele |
| llm | 4 | 1 | 0,20 | 0,00 | **0,80** | zona de dor; SDKs concretos dos dois providers, importado por todas as features |
| schemas | 5 | 0 | 0,00 | 0,00 | **1,00** | zona de dor pela fórmula; tipos de valor |
| tickets | 1 | 1 | 0,50 | 0,00 | 0,50 | na fronteira |
| classification, extraction, suggestion | 1 | 3 | 0,75 | 0,00 | 0,25 | perto da Main Sequence, mas dependem do concreto (`llm`, `config`) |
| report | 1 | 4 | 0,80 | 0,00 | 0,20 | idem, mais `tickets` |
| main | 0 | 5 | 1,00 | 0,00 | 0,00 | ponto de entrada |

## Componentes-alvo e estratégia (plano original)

| alvo | problema | estratégia |
|---|---|---|
| `llm` | concreto, estável à força (Ca=4), conhece os dois SDKs e os modelos | **inverter a dependência**: extrair a porta `LLMGateway` (Protocol, em `ports`) e mover a implementação para `adapters.gateway`, que fala só com o gateway. As features passam a depender da porta, não do SDK |
| `config` | concreto e volátil com Ca=6 | **reduzir Ca**: deixar só o que é de infraestrutura (URL e chave do gateway, nomes lógicos), lido do ambiente |
| features (`classification`, `suggestion`, `extraction`, `report`) | importam `llm` e `config` | **compor em vez de importar**: receber a porta pelo construtor (injeção feita no ponto de composição) |
| `tickets` | leitura de arquivo acoplada ao `config` | **inverter a dependência**: porta `TicketSource` + adaptador de arquivo |
| `schemas` | zona de dor pela fórmula | nenhuma mudança estrutural: declarar como estável por natureza no ADR da métrica |

## Critério de pronto

1. A suíte de caracterização passa sem nenhuma alteração (`git diff v1-coupled -- tests/characterization/` vazio).
2. Nenhum componente na zona de dor (A < 0,5, I < 0,5 e D ≥ 0,5), exceto os declarados estáveis por natureza no ADR da métrica. `adapters.gateway` e as features não podem ser exceção.
3. Só `adapters.gateway` importa o SDK que chama o gateway; nenhuma feature importa `adapters.*`; só `main` (ponto de composição) importa adaptadores.
4. `grep -rE "gpt-fake|claude-fake|FAKE_|sk-fake|sk-ant" app/` vazio, e `/admin/calls` mostra as chamadas chegando pelos modelos `large`.

## Piloto: componente `llm`

Escolhido por ser o de maior dor real (concreto, Ca=4, conhece os dois SDKs) e por ser o que destrava o gateway. Feito no plano original:

- `ports.py` com `LLMGateway(Protocol)`;
- `adapters/gateway.py` com `GatewayClient`, cliente `openai` apontado para o LiteLLM, usando nome lógico e a chave virtual;
- `llm.py` removido; as features recebem a porta como parâmetro, e `main` cria o cliente;
- `config.py` reduzido a URL e chave do gateway, nomes lógicos e parâmetros do relatório.

Testes: 20/20 passando pela borda, com o gateway na frente (`/admin/calls` mostrou só `gpt-fake-large` e `claude-fake-large`).

Medição antes e depois do piloto:

| componente | antes (v1) | depois do piloto |
|---|---|---|
| llm | Ca=4 Ce=1 I=0,20 A=0 **D=0,80** | removido |
| adapters.gateway | não existia | Ca=1 Ce=0 I=0,00 A=0 **D=1,00** |
| ports | não existia | Ca=4 Ce=0 I=0,00 A=1,00 D=0,00 |
| config | Ca=6 Ce=0 **D=1,00** | Ca=6 Ce=0 **D=1,00** |
| features | Ce=3 (llm, config, schemas) | Ce=3 (ports, config, schemas) |

## Revisão do plano (o que o piloto mostrou)

**Revisão 1: `config` não sai da zona de dor reduzindo Ca; ele deixa de existir.** O piloto manteve `config` com Ca=6 e D=1,00. A fórmula explica: um módulo concreto que não importa nada (Ce=0) tem I=0 e D=1 enquanto alguém o importar, não importa quantos. E `config` não pode ser declarado estável por natureza, porque é justamente o que muda (URL, chave, nomes). A leitura correta é que ler o ambiente é responsabilidade do ponto de composição: `config.py` foi dissolvido em `main.py`, que lê o ambiente e passa os valores pelo construtor (capacidade lógica, chave, tamanho do lote). As features deixaram de conhecer qualquer configuração.

**Revisão 2: o adaptador declara a porta e traduz os erros do SDK.** No piloto, `adapters.gateway` caiu em D=1,00, pior que o `llm` que ele substituiu. O número apontou um problema real: o adaptador implementava a porta só por coincidência estrutural e deixava as exceções do SDK `openai` vazarem para as features (na v1 elas viram `500` sem controle). Na revisão, `GatewayClient` herda explicitamente de `LLMGateway` e converte `openai.APIError` em `errors.ModelUnavailable`, um erro do domínio. As setas passam a apontar para dentro (adaptador → porta e erros do domínio), como manda a inversão de dependência, e o ponto de composição decide o status HTTP de cada erro do domínio (`InvalidRequest` → 422, `InvalidModelOutput` → 502), em vez de as features levantarem `HTTPException` do FastAPI.

**Revisão 3: novo tipo estável por natureza.** Com as features sem `HTTPException`, os erros do domínio ganharam um módulo próprio (`errors`), que, como `schemas`, é feito só de tipos sem comportamento. Os dois foram declarados no ADR da métrica (docs/adr/0008).

## Resultado (v2-decoupled)

| componente | Ca | Ce | I | A | D |
|---|---|---|---|---|---|
| adapters.gateway | 1 | 2 | 0,67 | 0,00 | 0,33 |
| adapters.tickets_file | 1 | 2 | 0,67 | 0,00 | 0,33 |
| classification | 1 | 3 | 0,75 | 0,00 | 0,25 |
| extraction | 1 | 3 | 0,75 | 0,00 | 0,25 |
| report | 1 | 3 | 0,75 | 0,00 | 0,25 |
| suggestion | 1 | 2 | 0,67 | 0,00 | 0,33 |
| ports | 6 | 1 | 0,14 | 1,00 | 0,14 |
| main | 0 | 8 | 1,00 | 0,00 | 0,00 |
| schemas | 7 | 0 | 0,00 | 0,00 | 1,00 (estável por natureza) |
| errors | 5 | 0 | 0,00 | 0,00 | 1,00 (estável por natureza) |

Critério de pronto atendido: 20/20 testes sem alteração na suíte, nenhum componente fora das exceções na zona de dor, só `main` importa adaptadores e nenhum nome físico ou chave de provider em `app/`.

## Handoff para o agente

Agente: Claude Code (modelo Claude Opus), rodando no repositório com acesso ao terminal e ao compose.

O que foi entregue ao agente:

- o enunciado e as restrições (não tocar `provider-fake/`, `edge/`, `data/`; régua fixa da métrica; mesmo comportamento na tag);
- este plano (alvos, estratégia e critério de pronto), começando pelo piloto em `llm` e só então escalando;
- os dois juízes, com o comando de cada um: `pytest tests/characterization -q` (contra o compose, pela borda) e `python metrics/coupling.py app/helpdesk --name <x>`;
- a regra de que a suíte de caracterização não pode ser editada para acomodar a refatoração.

Como os juízes foram usados para aceitar ou rejeitar:

- cada passo só seguia se os 20 testes passassem contra a aplicação reconstruída (`docker compose up -d --build --wait`). Um passo intermediário, em que a troca de `config.py` por `main.py` ficou pela metade, derrubou a aplicação na subida (`dependency failed to start: app exited (1)`) e os 20 testes falharam: o passo foi refeito antes de medir;
- a métrica foi usada como critério de pronto, não como alvo: o piloto foi aceito pelos testes, mas a medição (adaptador em D=1,00 e `config` parado em D=1,00) rejeitou a forma do plano original e gerou as revisões 1 e 2. Uma alternativa sugerida no caminho, mover as exceções para `ports.py` só para baixar o A de lá, foi rejeitada por ser desenho em função da fórmula: as exceções ficaram num módulo próprio e declaradas como estáveis;
- conferência final fora da métrica: `grep` por nomes físicos e chaves em `app/`, `docker compose exec app env` sem as chaves e `/admin/calls` mostrando só os modelos `large`.
