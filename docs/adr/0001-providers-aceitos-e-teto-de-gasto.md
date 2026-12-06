# 0001. Aceitar só providers aprovados, sempre via gateway, com teto mensal de gasto

- Status: aceita
- Data: 2026-12-06
- Nível: corporativa

## Contexto

Três meses depois de colocar IA no atendimento, a empresa descobriu que não sabia quanto gastava, com quem, nem por qual chave: cada feature chamava o SDK do provider direto, com chaves na configuração da aplicação. A conta de tokens não tinha dono nem limite, e uma requisição abandonada pela borda (504) continuava consumindo tokens por minutos (ver "Diagnóstico da v1" no README: o relatório do mês seguiu chamando o provider depois do 504). Essa é uma decisão de empresa: quais fornecedores podem receber dados de clientes e quanto se aceita gastar por mês, antes de qualquer escolha técnica.

## Opções consideradas

1. Deixar cada time escolher provider e chave (situação da v1).
2. Um único provider homologado.
3. Lista de providers homologados (OpenAI e Anthropic), acessados só através do AI Gateway da empresa, com teto de gasto mensal por aplicação.

## Decisão

Opção 3. Providers aceitos: OpenAI e Anthropic (os dois já em uso e com modelos equivalentes, o que permite fallback entre eles; um único provider tornaria a queda dele uma queda do helpdesk). Nenhuma aplicação recebe chave de provider: o acesso é sempre pelo gateway (ADR 0002), com uma chave virtual por aplicação. Teto de gasto do helpdesk: **US$ 200 a cada 30 dias**, aplicado pelo gateway na chave virtual da aplicação (`max_budget: 200`, `budget_duration: 30d` em `gateway/keys.json`). Ao atingir o teto, o gateway recusa as chamadas, que chegam às features como indisponibilidade explícita (503 nas síncronas, `failed` no relatório).

Ordem de grandeza: um relatório do mês custa cerca de US$ 0,80 no modelo large (34 chamadas × (~6.100 tokens de entrada × US$ 3/1M + ~360 de saída × US$ 15/1M) ≈ 34 × US$ 0,024), e uma sugestão de resposta cerca de US$ 0,01. O teto cobre com folga o uso esperado e corta um vazamento antes que vire fatura.

## Consequências

- Gasto passa a ter dono e limite; trocar ou adicionar provider é decisão registrada, não de quem implementa a feature.
- Estourar o teto derruba as features de IA do helpdesk até o fim do período ou até alguém aumentar o limite: é intencional, e o efeito é visível (503/`failed`), não silencioso.
- Passa a existir um ponto a operar (o gateway) e uma rotina de revisão do teto.

## Evidência

- `gateway/keys.json`: chave `helpdesk-app` com `max_budget` e `budget_duration`.
- `grep -rE "FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake-openai|sk-ant-fake" app/` não retorna nada; `docker compose exec app env` só tem `GATEWAY_URL` e `GATEWAY_API_KEY`.
- O mecanismo de recusa por orçamento é o mesmo demonstrado no roteiro de governança do README (chave `demo-budget`).
