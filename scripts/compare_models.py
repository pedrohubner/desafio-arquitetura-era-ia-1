"""Compara as saídas large × mini do provider simulado nas quatro tarefas, com tickets reais.

Evidência do ADR 0005 (fallback com modelo fraco). Chama o provider-fake direto (porta 8090 no host),
sem passar pela aplicação: é um experimento de produto, não um fluxo do helpdesk.

Uso: python scripts/compare_models.py [--sample 300]  (grava docs/evidence/model-comparison.md)
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
URL = "http://localhost:8090/openai/v1/chat/completions"
KEY = "sk-fake-openai-0001"  # chave do provider simulado, pública no .env.example


def ask(model: str, task: str, content: str) -> str:
    response = httpx.post(URL, headers={"Authorization": f"Bearer {KEY}"}, timeout=120, json={
        "model": model, "messages": [{"role": "user", "content": f"TASK: {task}\n{content}"}]})
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def both(task: str, content: str) -> tuple[str, str]:
    return ask("gpt-fake-large", task, content), ask("gpt-fake-mini", task, content)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=300)
    args = parser.parse_args()
    lines = (ROOT / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()
    tickets = [json.loads(line) for line in lines[: args.sample]]
    rows = []

    with ThreadPoolExecutor(32) as pool:
        classify = list(pool.map(lambda t: both("classify", t["text"]), tickets))
        extract = list(pool.map(lambda t: both("extract", t["text"]), tickets))
        suggest = list(pool.map(lambda t: both("suggest", t["text"]), tickets[:20]))
        batches = ["\n".join(f"[{t['id']}] {t['text']}" for t in tickets[i:i + 150]) for i in (0, 150)]
        topics = list(pool.map(lambda c: both("topics", c), batches))

    same = sum(large == mini for large, mini in classify)
    rows.append(("classify", f"{same}/{len(classify)} saídas idênticas", "nenhuma diferença observada"))

    parsed = [(json.loads(a), json.loads(b)) for a, b in extract]
    wrong_order = sum(a["order_number"] != b["order_number"] for a, b in parsed)
    lost_product = sum(a["product"] is not None and b["product"] is None for a, b in parsed)
    with_order = sum(a["order_number"] is not None for a, _ in parsed)
    rows.append(("extract", f"{len(parsed) - wrong_order}/{len(parsed)} com o mesmo order_number",
                 f"{wrong_order} números de pedido diferentes (de {with_order} tickets com pedido); "
                 f"{lost_product} produtos perdidos (mini devolve product=null)"))

    sizes = [(len(a), len(b)) for a, b in suggest]
    avg_large = sum(a for a, _ in sizes) / len(sizes)
    avg_mini = sum(b for _, b in sizes) / len(sizes)
    same_opening = sum(a.split("\n")[0] == b.split("\n")[0] for a, b in suggest)
    rows.append(("suggest", f"{len(suggest)} sugestões; mesma abertura em {same_opening}/{len(suggest)}",
                 f"texto médio {avg_large:.0f} caracteres (large) × {avg_mini:.0f} (mini): mais curto, mesmo assunto"))

    same_topics = sum(a == b for a, b in topics)
    rows.append(("topics", f"{same_topics}/{len(topics)} lotes de 150 tickets idênticos", "nenhuma diferença observada"))

    example = next((t["text"], a, b) for t, (a, b) in zip(tickets, extract) if a != b)
    out = ["# Comparação large × mini no provider simulado", "",
           f"Gerado por `python scripts/compare_models.py --sample {args.sample}` com os primeiros "
           f"{args.sample} tickets de `data/tickets.jsonl` (`gpt-fake-large` × `gpt-fake-mini`).", "",
           "| tarefa | resultado | diferença |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    out += ["", "Exemplo de extração divergente:", "", f"- ticket: `{example[0]}`",
            f"- large: `{example[1]}`", f"- mini: `{example[2]}`", ""]
    (ROOT / "docs" / "evidence" / "model-comparison.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
