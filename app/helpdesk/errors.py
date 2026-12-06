"""Erros do domínio do helpdesk. Não dependem de framework nem de SDK."""


class InvalidRequest(Exception):
    """O pedido é inválido por uma regra do negócio (ex.: período invertido)."""


class InvalidModelOutput(Exception):
    """O modelo respondeu algo fora dos valores que o contrato permite."""


class ModelUnavailable(Exception):
    """O gateway não conseguiu entregar a capacidade (após as tentativas que ele mesmo faz)."""
