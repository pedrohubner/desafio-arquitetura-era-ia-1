"""Mede acoplamento (Ca, Ce, I, A, D) por componente de app/helpdesk/ e desenha a Main Sequence.

Régua (requisito 3 do desafio, fixa para todas as medições):
- componente: cada módulo .py sob a pasta medida, incluindo subpastas, identificado pelo
  caminho com pontos relativo a ela (ex.: adapters.gateway); __init__.py não é componente;
- dependência: um import, relativo ou absoluto, que resolve para outro componente;
  bibliotecas externas e da biblioteca padrão não contam;
- Ca: quantos componentes importam este; Ce: quantos este importa;
- I = Ce / (Ce + Ca), ou 0 quando os dois são zero;
- A = classes abstratas (herdam de typing.Protocol ou abc.ABC) / total de classes, ou 0 sem classes;
- D = |A + I - 1|; tudo arredondado para 2 casas.

Uso:
    python metrics/coupling.py <caminho para app/helpdesk> --name v1-coupled
Grava metrics/results/<name>.csv e metrics/results/<name>.png.
"""

import argparse
import ast
import csv
from pathlib import Path

ABSTRACT_BASES = {"Protocol", "typing.Protocol", "ABC", "abc.ABC"}
RESULTS = Path(__file__).parent / "results"


def discover(root: Path) -> dict[str, Path]:
    """Mapeia nome com pontos -> arquivo, para todo .py que não seja __init__.py."""
    components = {}
    for file in sorted(root.rglob("*.py")):
        if file.name == "__init__.py":
            continue
        rel = file.relative_to(root).with_suffix("")
        components[".".join(rel.parts)] = file
    return components


def package_of(name: str) -> list[str]:
    """Pacote (relativo à raiz) onde o módulo `name` está."""
    return name.split(".")[:-1]


def resolve(target: str, components: dict[str, Path]) -> str | None:
    return target if target in components else None


def imports_of(name: str, file: Path, root_name: str, components: dict[str, Path]) -> set[str]:
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    found: set[str] = set()

    def strip_root(dotted: str) -> str | None:
        parts = dotted.split(".")
        if parts[0] != root_name:
            return None
        return ".".join(parts[1:])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                inner = strip_root(alias.name)
                if inner:
                    hit = resolve(inner, components)
                    if hit:
                        found.add(hit)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                pkg = package_of(name)
                up = node.level - 1
                if up > len(pkg):
                    continue
                base_parts = pkg[: len(pkg) - up] if up else pkg
                base = ".".join(base_parts + (node.module.split(".") if node.module else []))
            else:
                if not node.module:
                    continue
                inner = strip_root(node.module)
                if inner is None:
                    if node.module == root_name:
                        inner = ""
                    else:
                        continue
                base = inner
            for alias in node.names:
                candidate = f"{base}.{alias.name}" if base else alias.name
                hit = resolve(candidate, components) or (resolve(base, components) if base else None)
                if hit:
                    found.add(hit)
    found.discard(name)
    return found


def base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Subscript):  # Protocol[T]
        return base_name(node.value)
    if isinstance(node, ast.Attribute):
        return f"{base_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Name):
        return node.id
    return ""


def abstractness(file: Path) -> float:
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    if not classes:
        return 0.0
    abstract = [c for c in classes if any(base_name(b) in ABSTRACT_BASES for b in c.bases)]
    return len(abstract) / len(classes)


def measure(root: Path) -> list[dict]:
    components = discover(root)
    deps = {name: imports_of(name, file, root.name, components) for name, file in components.items()}
    rows = []
    for name, file in components.items():
        ce = len(deps[name])
        ca = sum(1 for other, targets in deps.items() if other != name and name in targets)
        i = ce / (ce + ca) if (ce + ca) else 0.0
        a = abstractness(file)
        d = abs(a + i - 1)
        rows.append({"component": name, "ca": ca, "ce": ce,
                     "i": f"{i:.2f}", "a": f"{a:.2f}", "d": f"{d:.2f}"})
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["component", "ca", "ce", "i", "a", "d"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def plot(rows: list[dict], name: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 8))
    ax.plot([0, 1], [1, 0], color="#555", linestyle="--", label="Main Sequence (A + I = 1)")
    ax.fill([0, 0.5, 0], [0, 0, 0.5], color="#e57373", alpha=0.25, label="Zona de dor")
    ax.fill([1, 0.5, 1], [1, 1, 0.5], color="#64b5f6", alpha=0.25, label="Zona de inutilidade")
    groups: dict[tuple[float, float], list[str]] = {}
    for row in rows:
        groups.setdefault((float(row["i"]), float(row["a"])), []).append(row["component"])
    for (i, a), names in groups.items():
        in_pain = a < 0.5 and i < 0.5 and abs(a + i - 1) >= 0.5
        ax.scatter(i, a, color="#c62828" if in_pain else "#1565c0", s=50, zorder=3)
        ax.annotate("\n".join(sorted(names)), (i, a), textcoords="offset points",
                    xytext=(6, 4), fontsize=8, va="bottom")
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(-0.05, 1.05)
    ax.set_xlabel("Instabilidade (I)")
    ax.set_ylabel("Abstração (A)")
    ax.set_title(f"A × I — {name}")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path, help="pasta app/helpdesk de qualquer checkout")
    parser.add_argument("--name", required=True, help="nome da medição (ex.: v1-coupled)")
    parser.add_argument("--no-plot", action="store_true", help="grava só o CSV")
    args = parser.parse_args()

    root = args.path.resolve()
    rows = measure(root)
    RESULTS.mkdir(parents=True, exist_ok=True)
    write_csv(rows, RESULTS / f"{args.name}.csv")
    if not args.no_plot:
        plot(rows, args.name, RESULTS / f"{args.name}.png")
    for row in rows:
        print(f"{row['component']:<30} ca={row['ca']} ce={row['ce']} i={row['i']} a={row['a']} d={row['d']}")


if __name__ == "__main__":
    main()
