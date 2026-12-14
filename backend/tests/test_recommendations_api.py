"""Fluxo de recomendações pela API, com banco real e LLM/Google Books falsos."""

from tests.fakes_api import criar_objetivo as _criar_objetivo
from tests.fakes_api import login as _login


def _recomendar(client, headers, goal_id=None):
    return client.post("/api/v1/recommendations/", json={"goal_id": goal_id}, headers=headers)


def _titulos(resposta) -> list[str]:
    return [livro["titulo"] for livro in resposta.json()["recomendacoes"]]


def test_rodada_e_salva_e_aparece_no_historico(client, llm):
    headers = _login(client, "a@teste.com")
    goal_id = _criar_objetivo(client, headers)

    r = _recomendar(client, headers)

    assert r.status_code == 201
    corpo = r.json()
    assert corpo["id"] is not None and corpo["goal_id"] == goal_id
    assert _titulos(r) == ["Duna", "Fundação", "Neuromancer"]
    assert all(livro["recomendacao_id"] for livro in corpo["recomendacoes"])

    historico = client.get("/api/v1/recommendations/historico", headers=headers).json()
    assert [rodada["id"] for rodada in historico] == [corpo["id"]]
    assert historico[0]["recomendacoes"] == corpo["recomendacoes"]


def test_buscar_de_novo_nao_repete_livros_do_mesmo_objetivo(client, llm):
    headers = _login(client, "b@teste.com")
    _criar_objetivo(client, headers)

    primeira = _recomendar(client, headers)
    segunda = _recomendar(client, headers)

    assert _titulos(primeira) == ["Duna", "Fundação", "Neuromancer"]
    assert _titulos(segunda) == ["Hyperion", "Solaris", "Ubik"]
    # O Gemini também é avisado, para sugerir outros livros já na descoberta.
    assert llm.descobertas[1]["perfil_leitor"]["livros_ja_recomendados"] == [
        "Neuromancer — Autor",
        "Fundação — Autor",
        "Duna — Autor",
    ]
    # Tudo já foi recomendado e o pipeline legado não acha nada novo.
    assert _recomendar(client, headers).status_code == 404


def test_feedback_registra_desfaz_e_valida(client, llm):
    headers = _login(client, "c@teste.com")
    _criar_objetivo(client, headers)
    item_id = _recomendar(client, headers).json()["recomendacoes"][0]["recomendacao_id"]
    url = f"/api/v1/recommendations/itens/{item_id}"

    r = client.patch(url, json={"feedback": "interessa"}, headers=headers)
    assert r.status_code == 200 and r.json()["feedback"] == "interessa"

    r = client.patch(url, json={"feedback": None}, headers=headers)
    assert r.status_code == 200 and r.json()["feedback"] is None

    assert client.patch(url, json={"feedback": "talvez"}, headers=headers).status_code == 422
    assert client.patch(url, json={}, headers=headers).status_code == 422


def test_feedback_de_outro_usuario_e_404(client, llm):
    dono = _login(client, "dono@teste.com")
    _criar_objetivo(client, dono)
    item_id = _recomendar(client, dono).json()["recomendacoes"][0]["recomendacao_id"]

    intruso = _login(client, "intruso@teste.com")
    r = client.patch(
        f"/api/v1/recommendations/itens/{item_id}", json={"feedback": "ja_li"}, headers=intruso
    )

    assert r.status_code == 404


def test_recusados_nao_voltam_em_outro_objetivo_e_viram_sinal_no_perfil(client, llm):
    headers = _login(client, "d@teste.com")
    _criar_objetivo(client, headers, "ficção científica")
    duna, fundacao, _ = _recomendar(client, headers).json()["recomendacoes"]
    for item, feedback in ((duna, "nao_interessa"), (fundacao, "interessa")):
        client.patch(
            f"/api/v1/recommendations/itens/{item['recomendacao_id']}",
            json={"feedback": feedback},
            headers=headers,
        )

    outro_goal = _criar_objetivo(client, headers, "space opera")
    r = _recomendar(client, headers, outro_goal)

    # Duna foi recusado: não volta. Fundação e Neuromancer eram de outro
    # objetivo e não foram recusados: podem voltar.
    assert _titulos(r) == ["Fundação", "Neuromancer", "Hyperion"]
    perfil = llm.descobertas[-1]["perfil_leitor"]
    assert perfil["sugestoes_recusadas"] == ["Duna — Autor"]
    assert perfil["sugestoes_que_interessaram"] == ["Fundação — Autor"]


def test_apagar_objetivo_mantem_o_historico(client, llm):
    headers = _login(client, "e@teste.com")
    goal_id = _criar_objetivo(client, headers)
    rodada_id = _recomendar(client, headers).json()["id"]

    client.delete(f"/api/v1/goals/{goal_id}", headers=headers)

    historico = client.get("/api/v1/recommendations/historico", headers=headers).json()
    assert [(r["id"], r["goal_id"]) for r in historico] == [(rodada_id, None)]


def test_historico_filtra_por_objetivo(client, llm):
    headers = _login(client, "f@teste.com")
    primeiro = _criar_objetivo(client, headers, "objetivo 1")
    segundo = _criar_objetivo(client, headers, "objetivo 2")
    _recomendar(client, headers, primeiro)
    _recomendar(client, headers, segundo)

    r = client.get(f"/api/v1/recommendations/historico?goal_id={segundo}", headers=headers)

    assert [rodada["objetivo"] for rodada in r.json()] == ["objetivo 2"]
