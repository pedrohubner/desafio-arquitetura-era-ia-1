"""Critérios de resiliência e fallback (requisito 5), conferidos em /admin/calls.

Máximo de tentativas declarado no README: 2 por destino (primário, backup e economy).
"""

import time

from conftest import EXTRACT_TICKET, TICKET, read_sse, wait_report

MAX_ATTEMPTS_PER_DESTINATION = 2


def models_of(calls):
    return [c["model"] for c in calls]


def test_f1_primario_em_500_responde_pelo_equivalente_do_outro_provider(client, provider):
    provider.fail("openai", "error_500", "gpt-fake-large")

    response = client.post("/tickets/classification", json=TICKET)

    assert response.status_code == 200
    assert response.json()["category"] == "delivery"
    calls = provider.calls("classify")
    assert models_of(calls) == ["gpt-fake-large"] * MAX_ATTEMPTS_PER_DESTINATION + ["claude-fake-large"]
    assert [c["status"] for c in calls] == [500, 500, 200]


def test_f2_primario_em_500_responde_pelo_equivalente_do_outro_provider(client, provider):
    provider.fail("anthropic", "error_500", "claude-fake-large")

    result = read_sse(client, "/tickets/reply-suggestion", TICKET)

    assert result["status"] == 200 and result["events"][-1][0] == "end"
    assert models_of(provider.calls("suggest")) == ["claude-fake-large"] * 2 + ["gpt-fake-large"]


def test_f4_primario_em_500_responde_pelo_equivalente_do_outro_provider(client, provider):
    provider.fail("openai", "error_500", "gpt-fake-large")

    response = client.post("/tickets/extraction", json=EXTRACT_TICKET)

    assert response.status_code == 200 and response.json()["order_number"] == "#605065"
    assert models_of(provider.calls("extract")) == ["gpt-fake-large"] * 2 + ["claude-fake-large"]


def test_f1_primario_em_timeout_responde_em_ate_15s(client, provider):
    provider.fail("openai", "timeout")

    started = time.monotonic()
    response = client.post("/tickets/classification", json=TICKET)

    assert time.monotonic() - started <= 15
    assert response.status_code == 200
    # Timeout não é repetido no mesmo destino: vai direto para o fallback técnico.
    assert models_of(provider.calls("classify")) == ["gpt-fake-large", "claude-fake-large"]


def test_f2_erro_no_meio_do_stream_vira_evento_error(client, provider):
    provider.fail("anthropic", "midstream_error", "claude-fake-large")

    result = read_sse(client, "/tickets/reply-suggestion", TICKET)

    assert result["status"] == 200
    assert result["content_type"] == "text/event-stream"
    assert result["text"]  # chegou parte do texto antes da falha
    assert result["events"][-1] == ("error", {"ticket_id": "TK-00042", "message": "A geração foi interrompida"})


class TestSemNenhumLarge:
    """Tabela de fallback do README: os dois modelos large em error_500."""

    def fail_larges(self, provider):
        provider.fail("openai", "error_500", "gpt-fake-large")
        provider.fail("anthropic", "error_500", "claude-fake-large")

    def test_f1_responde_com_mini(self, client, provider):
        self.fail_larges(provider)

        response = client.post("/tickets/classification", json=TICKET)

        assert response.status_code == 200
        assert response.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}
        assert models_of(provider.calls("classify")) == (
            ["gpt-fake-large"] * 2 + ["claude-fake-large"] * 2 + ["claude-fake-mini"])

    def test_f2_responde_com_mini_em_streaming(self, client, provider):
        self.fail_larges(provider)

        result = read_sse(client, "/tickets/reply-suggestion", TICKET)

        assert result["status"] == 200 and result["events"][-1][0] == "end"
        assert 0 < len(result["text"]) < 2000  # o mini escreve uma sugestão mais curta
        assert models_of(provider.calls("suggest"))[-1] == "gpt-fake-mini"

    def test_f3_relatorio_sai_com_mini(self, client, provider):
        self.fail_larges(provider)

        accepted = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-01"})
        response, _ = wait_report(client, accepted.headers["location"], limit=60)

        assert response.status_code == 303
        assert client.get(response.headers["location"]).json()["total_tickets"] == 137
        assert models_of(provider.calls("topics"))[-1] == "gpt-fake-mini"

    def test_f4_falha_explicitamente_sem_chamar_mini(self, client, provider):
        self.fail_larges(provider)

        response = client.post("/tickets/extraction", json=EXTRACT_TICKET)

        assert response.status_code == 503
        assert "extract-order" in response.json()["detail"]
        assert not any("mini" in m for m in models_of(provider.calls("extract")))


def test_f3_com_os_dois_providers_fora_chega_a_failed_em_ate_60s(client, provider):
    provider.fail("openai", "error_500")
    provider.fail("anthropic", "error_500")

    accepted = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    assert accepted.status_code == 202
    response, elapsed = wait_report(client, accepted.headers["location"], limit=60)

    assert response.status_code == 200
    assert response.json()["state"] == "failed"
    assert response.json()["reason"]
    assert elapsed <= 60


def test_f1_com_os_dois_providers_travados_falha_explicitamente_em_ate_15s(client, provider):
    provider.fail("openai", "timeout")
    provider.fail("anthropic", "timeout")

    started = time.monotonic()
    response = client.post("/tickets/classification", json=TICKET)

    assert time.monotonic() - started <= 15
    assert response.status_code == 503
    assert response.json()["detail"]


def test_f3_com_os_dois_providers_travados_chega_a_failed_em_ate_60s(client, provider):
    provider.fail("openai", "timeout")
    provider.fail("anthropic", "timeout")

    accepted = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-31"})
    response, elapsed = wait_report(client, accepted.headers["location"], limit=65)

    assert response.status_code == 200
    assert response.json()["state"] == "failed"
    assert response.json()["reason"]
    assert elapsed <= 60
