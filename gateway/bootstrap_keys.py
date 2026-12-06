"""Cria (ou atualiza) as chaves virtuais do gateway sem passo manual.

Lê gateway/keys.json e chama a API administrativa do LiteLLM com a master key.
Idempotente: se a chave já existe no banco, aplica os mesmos limites com /key/update.
Valores "env:NOME" são lidos do ambiente do gateway.
"""

import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
MASTER = os.environ["LITELLM_MASTER_KEY"]


def call(path: str, body: dict) -> tuple[int, str]:
    request = urllib.request.Request(
        f"{BASE}{path}", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def resolve(value):
    if isinstance(value, str) and value.startswith("env:"):
        return os.environ[value[4:]]
    return value


def main() -> None:
    specs = json.load(open(os.path.join(os.path.dirname(__file__), "keys.json"), encoding="utf-8"))
    for spec in specs:
        body = {k: resolve(v) for k, v in spec.items()}
        status, text = call("/key/generate", body)
        if status != 200:
            status, text = call("/key/update", body)
        if status != 200:
            print(f"falha ao provisionar a chave {spec['key_alias']}: {status} {text}", file=sys.stderr)
            sys.exit(1)
        print(f"chave {spec['key_alias']} pronta")


if __name__ == "__main__":
    main()
