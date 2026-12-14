"""Memória de conversa: ajustes ao objetivo e a decisão ajuste x pedido novo."""

import json

import pytest

import main
from api.infrastructure.llm.client import LlmError
from api.infrastructure.llm.discovery_prompt import build_discovery_prompt
from api.infrastructure.llm.intent_validator import (
    IntentOutputError,
    validate_conversation_intent_output,
)
from api.infrastructure.llm.prompts import build_batch_evaluation_prompt
from api.infrastructure.llm.schemas import ConversaIntentResult
from api.services.intent_service import IntentService
from api.v1.intent import get_intent_service
from tests.fakes_api import criar_objetivo, login


def _ajustar(client, headers, goal_id, ajuste, texto_original=None):
    return client.post(
        f"/api/v1/goals/{goal_id}/ajustes",
        json={"texto_original": texto_original or ajuste, "ajuste": ajuste},
        headers=headers,
    )


def _recomendar(client, headers):
    return client.post("/api/v1/recommendations/", json={}, headers=headers)


class LlmConversa:
    """Responde à classificação de conversa e guarda o que recebeu."""

    def __init__(self, resposta: dict | None = None, erro: Exception | None = None):
        self.resposta = resposta
        self.erro = erro
        self.payloads: list[dict] = []

    def chat_json(self, system_prompt, user_prompt, schema=None):
        assert schema is ConversaIntentResult
        self.payloads.append(json.loads(user_prompt))
        if self.erro:
            raise self.erro
        return json.dumps(self.resposta)


@pytest.fixture
def conversa_llm(client):
    llm = LlmConversa()
    main.app.dependency_overrides[get_intent_service] = lambda: IntentService(llm=llm)
    return llm


# ---------- ajustes pela API ----------


def test_ajustes_sao_criados_listados_e_removidos(client):
    headers = login(client, "a@teste.com")
    goal_id = criar_objetivo(client, headers)

    r = _ajustar(client, headers, goal_id, "com menos de 300 páginas", "mais curto")
    assert r.status_code == 201
    ajuste = r.json()
    assert ajuste["texto_original"] == "mais curto"
    _ajustar(client, headers, goal_id, "que não seja do Asimov")

    goal = client.get("/api/v1/goals/", headers=headers).json()[0]
    assert [a["ajuste"] for a in goal["ajustes"]] == [
        "com menos de 300 páginas",
        "que não seja do Asimov",
    ]

    url = f"/api/v1/goals/{goal_id}/ajustes/{ajuste['id']}"
    assert client.delete(url, headers=headers).status_code == 204
    assert client.delete(url, headers=headers).status_code == 404
    restantes = client.get(f"/api/v1/goals/{goal_id}/ajustes", headers=headers).json()
    assert [a["ajuste"] for a in restantes] == ["que não seja do Asimov"]


def test_ajuste_vazio_e_rejeitado(client):
    headers = login(client, "b@teste.com")
    goal_id = criar_objetivo(client, headers)
    assert _ajustar(client, headers, goal_id, "   ").status_code == 422


def test_ajustes_de_outro_usuario_dao_404(client):
    dono = login(client, "c@teste.com")
    goal_id = criar_objetivo(client, dono)
    ajuste_id = _ajustar(client, dono, goal_id, "mais curto").json()["id"]

    intruso = login(client, "d@teste.com")
    assert _ajustar(client, intruso, goal_id, "mais longo").status_code == 404
    assert client.get(f"/api/v1/goals/{goal_id}/ajustes", headers=intruso).status_code == 404
    url = f"/api/v1/goals/{goal_id}/ajustes/{ajuste_id}"
    assert client.delete(url, headers=intruso).status_code == 404


def test_excluir_objetivo_remove_os_ajustes(client, db_session):
    from api.models.goal_refinement import GoalRefinement

    headers = login(client, "e@teste.com")
    goal_id = criar_objetivo(client, headers)
    _ajustar(client, headers, goal_id, "mais curto")

    assert client.delete(f"/api/v1/goals/{goal_id}", headers=headers).status_code == 204
    assert db_session.query(GoalRefinement).count() == 0


# ---------- ajustes no agente ----------


def test_rodada_considera_e_registra_os_ajustes(client, llm):
    headers = login(client, "f@teste.com")
    goal_id = criar_objetivo(client, headers)

    primeira = _recomendar(client, headers).json()
    assert primeira["ajustes"] == []
    assert "ajustes" not in llm.descobertas[0]
    assert "ajustes" not in llm.avaliacoes[0]
    # Páginas vêm do Google Books e ficam salvas com a rodada.
    assert [livro["paginas"] for livro in primeira["recomendacoes"]] == [680, 320, 300]

    _ajustar(client, headers, goal_id, "com menos de 350 páginas", "mais curto")
    segunda = _recomendar(client, headers).json()

    assert segunda["ajustes"] == ["com menos de 350 páginas"]
    assert llm.descobertas[1]["ajustes"] == ["com menos de 350 páginas"]
    assert llm.avaliacoes[1]["ajustes"] == ["com menos de 350 páginas"]

    historico = client.get("/api/v1/recommendations/historico", headers=headers).json()
    assert [rodada["ajustes"] for rodada in historico] == [["com menos de 350 páginas"], []]
    assert historico[1]["recomendacoes"][0]["paginas"] == 680


# ---------- ajuste x pedido novo ----------


def test_mensagem_na_conversa_vira_ajuste_com_contexto(client, llm, conversa_llm):
    headers = login(client, "g@teste.com")
    goal_id = criar_objetivo(client, headers)
    _ajustar(client, headers, goal_id, "que não seja do Asimov")
    _recomendar(client, headers)
    conversa_llm.resposta = {"tipo": "ajuste", "ajuste": "  na linha de Fundação,  mais curto "}

    r = client.post(
        "/api/v1/intent/interpret",
        json={"texto": "gostei do segundo, mas mais curto", "modo": "objetivo", "goal_id": goal_id},
        headers=headers,
    )

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tipo"] == "ajuste"
    assert corpo["ajuste"] == "na linha de Fundação, mais curto"
    assert corpo["objetivo"] is None

    enviado = conversa_llm.payloads[0]
    assert enviado["objetivo_atual"] == "ficção científica"
    assert enviado["ajustes_anteriores"] == ["que não seja do Asimov"]
    assert enviado["mensagem"] == "gostei do segundo, mas mais curto"
    assert enviado["ultimas_recomendacoes"][1] == {
        "posicao": 2,
        "titulo": "Fundação",
        "autor": "Autor",
        "paginas": 320,
    }


def test_mensagem_na_conversa_pode_ser_pedido_novo(client, conversa_llm):
    headers = login(client, "h@teste.com")
    goal_id = criar_objetivo(client, headers)
    conversa_llm.resposta = {
        "tipo": "novo_objetivo",
        "objetivo": "aprender Python do zero",
        "nivel_conhecimento": "Iniciante",
        "ajuste": "ignorado",
    }

    corpo = client.post(
        "/api/v1/intent/interpret",
        json={"texto": "agora quero aprender python", "modo": "objetivo", "goal_id": goal_id},
        headers=headers,
    ).json()

    assert corpo["tipo"] == "novo_objetivo"
    assert corpo["objetivo"] == "aprender Python do zero"
    assert corpo["nivel_conhecimento"] == "iniciante"
    assert corpo["ajuste"] is None
    # Sem rodadas nem ajustes, esses campos nem vão para o prompt.
    assert set(conversa_llm.payloads[0]) == {"objetivo_atual", "mensagem"}


def test_falha_do_llm_na_conversa_vira_pedido_novo_literal(client, conversa_llm):
    headers = login(client, "i@teste.com")
    goal_id = criar_objetivo(client, headers)
    conversa_llm.erro = LlmError("fora do ar")

    corpo = client.post(
        "/api/v1/intent/interpret",
        json={"texto": "mais curto", "modo": "objetivo", "goal_id": goal_id},
        headers=headers,
    ).json()

    assert corpo["tipo"] == "novo_objetivo"
    assert corpo["objetivo"] == "mais curto"
    assert corpo["interpretado_por_llm"] is False


def test_conversa_com_objetivo_de_outro_usuario_da_404(client, conversa_llm):
    goal_id = criar_objetivo(client, login(client, "j@teste.com"))
    intruso = login(client, "k@teste.com")

    r = client.post(
        "/api/v1/intent/interpret",
        json={"texto": "mais curto", "modo": "objetivo", "goal_id": goal_id},
        headers=intruso,
    )

    assert r.status_code == 404
    assert conversa_llm.payloads == []


# ---------- validador e prompts ----------


@pytest.mark.parametrize(
    "saida",
    [
        {"tipo": "talvez", "ajuste": "x"},
        {"tipo": "ajuste", "ajuste": "   "},
        {"tipo": "novo_objetivo", "objetivo": None},
    ],
)
def test_classificacao_invalida_levanta_erro(saida):
    with pytest.raises(IntentOutputError):
        validate_conversation_intent_output(json.dumps(saida))


def test_classificacao_aceita_variacoes_de_tipo_e_trunca():
    resultado = validate_conversation_intent_output(
        json.dumps({"tipo": "Novo Objetivo", "objetivo": "a" * 400})
    )
    assert resultado.tipo == "novo_objetivo"
    assert len(resultado.objetivo) == 255


def test_prompts_so_levam_ajustes_quando_existem():
    _, sem = build_discovery_prompt("fantasia")
    _, com = build_discovery_prompt("fantasia", ajustes=["mais curto"])
    assert "ajustes" not in json.loads(sem)
    assert json.loads(com)["ajustes"] == ["mais curto"]

    _, lote = build_batch_evaluation_prompt("fantasia", "pt", [], ajustes=("mais curto",))
    assert json.loads(lote)["ajustes"] == ["mais curto"]
