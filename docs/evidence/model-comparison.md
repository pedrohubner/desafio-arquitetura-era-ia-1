# Comparação large × mini no provider simulado

Gerado por `python scripts/compare_models.py --sample 300` com os primeiros 300 tickets de `data/tickets.jsonl` (`gpt-fake-large` × `gpt-fake-mini`).

| tarefa | resultado | diferença |
|---|---|---|
| classify | 300/300 saídas idênticas | nenhuma diferença observada |
| extract | 255/300 com o mesmo order_number | 45 números de pedido diferentes (de 184 tickets com pedido); 54 produtos perdidos (mini devolve product=null) |
| suggest | 20 sugestões; mesma abertura em 20/20 | texto médio 2427 caracteres (large) × 1068 (mini): mais curto, mesmo assunto |
| topics | 2/2 lotes de 150 tickets idênticos | nenhuma diferença observada |

Exemplo de extração divergente:

- ticket: `Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. Sou cliente da loja há bastante tempo. Fico no aguardo de uma solução.`
- large: `{"order_number": "#605065", "product": null}`
- mini: `{"order_number": "#530720", "product": null}`
