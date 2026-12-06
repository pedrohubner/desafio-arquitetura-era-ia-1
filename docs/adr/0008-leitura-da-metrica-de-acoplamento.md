# 0008. Ler a métrica de acoplamento como apontador, com schemas e errors declarados estáveis por natureza

- Status: aceita
- Data: 2026-12-06
- Nível: software

## Contexto

A refatoração usa a Main Sequence (Ca, Ce, I, A, D) como critério de pronto, medida por `metrics/coupling.py` com a régua fixa do desafio. A régua tem um ponto cego conhecido: um módulo concreto que não importa nenhum outro componente (Ce = 0) e é importado por alguém fica com I = 0, A = 0 e D = 1, a zona de dor, mesmo que nunca mude. Na `main`, dois componentes estão assim:

| componente | Ca | Ce | I | A | D |
|---|---|---|---|---|---|
| schemas | 8 | 0 | 0,00 | 0,00 | 1,00 |
| errors | 5 | 0 | 0,00 | 0,00 | 1,00 |

## Opções consideradas

1. Tratar todo ponto na zona de dor como defeito e mexer até sair (ex.: importar algo só para subir I, ou misturar Protocols no módulo para subir A).
2. Declarar como estáveis por natureza os componentes que são tipos de valor sem comportamento, e manter todos os outros fora da zona.

## Decisão

Opção 2, com a lista fechada abaixo.

**Estáveis por natureza:**

- `schemas`: os tipos de entrada e saída do contrato do helpdesk (pydantic): `TicketInput`, `Classification`, `ReplySuggestion`, `OrderData`, `PeriodInput`, `Topic`, `TopicsReport` e `Ticket`. São o contrato fixo das quatro features ("fixas no que recebem e no resultado que produzem"); não têm lógica nem dependem de nada do projeto. Muitos dependem deles porque são o vocabulário comum; mudar um deles é mudar o contrato público, o que já é uma decisão deliberada.
- `errors`: três exceções do domínio (`InvalidRequest`, `InvalidModelOutput`, `ModelUnavailable`), sem comportamento. São o vocabulário com que adaptadores e features avisam falhas ao ponto de composição, sem depender de FastAPI nem do SDK.

**Não podem ser exceção** (e não são): o componente que chama o gateway (`adapters.gateway`, D = 0,33) e os componentes das features (`classification`, `extraction` e `report` com D = 0,40; `suggestion` com D = 0,50, mas I = 0,50, fora da zona).

A opção 1 foi rejeitada: mover as exceções para `ports.py` baixaria D só porque A de `ports` cairia, sem melhorar a estrutura; seria desenhar o código em função da fórmula.

A leitura dos três gráficos está no README (seção "Métrica"). Resumo: na v1, `config` (D = 1,00) e `llm` (D = 0,80) estavam na zona de dor por serem concretos, voláteis e muito importados; na v2 os dois deixaram de existir (porta `ports.LLMGateway`, adaptador `adapters.gateway` e leitura do ambiente no ponto de composição), e a `main` mantém isso com a camada HTTP (`api`) e as tarefas assíncronas (`report_jobs`) fora da zona.

## Consequências

- O critério de pronto ("nenhum componente na zona de dor, exceto os declarados") é verificável com um comando.
- A lista de exceções é curta e justificada; um novo componente concreto e sem dependências na zona de dor exige revisar este ADR, não só aceitar o número.
- O D de 1,00 dos dois tipos de valor continua aparecendo nos gráficos: é esperado e explicado aqui.

## Evidência

`python metrics/coupling.py app/helpdesk --name main` gera `metrics/results/main.csv`: só `schemas` e `errors` têm A < 0,5, I < 0,5 e D ≥ 0,5.
