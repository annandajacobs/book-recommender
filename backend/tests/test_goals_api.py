"""Regra de objetivo ativo único, garantida no backend."""

from tests.fakes_api import criar_objetivo, login


def _ativos(client, headers) -> list[str]:
    goals = client.get("/api/v1/goals/?apenas_ativos=true", headers=headers).json()
    return [g["objetivo"] for g in goals]


def test_criar_objetivo_desativa_os_anteriores(client):
    headers = login(client, "a@teste.com")
    criar_objetivo(client, headers, "fantasia")
    criar_objetivo(client, headers, "python")

    assert _ativos(client, headers) == ["python"]


def test_ativar_objetivo_desativa_os_demais(client):
    headers = login(client, "b@teste.com")
    fantasia = criar_objetivo(client, headers, "fantasia")
    criar_objetivo(client, headers, "python")

    r = client.post(f"/api/v1/goals/{fantasia}/ativar", headers=headers)

    assert r.status_code == 200 and r.json()["ativo"] is True
    assert _ativos(client, headers) == ["fantasia"]


def test_patch_ativo_true_tambem_mantem_um_so(client):
    headers = login(client, "c@teste.com")
    fantasia = criar_objetivo(client, headers, "fantasia")
    criar_objetivo(client, headers, "python")

    client.patch(f"/api/v1/goals/{fantasia}", json={"ativo": True}, headers=headers)

    assert _ativos(client, headers) == ["fantasia"]


def test_ativar_nao_afeta_outros_usuarios(client):
    ana = login(client, "d@teste.com")
    bia = login(client, "e@teste.com")
    criar_objetivo(client, bia, "poesia")
    goal_ana = criar_objetivo(client, ana, "fantasia")

    client.post(f"/api/v1/goals/{goal_ana}/ativar", headers=ana)

    assert _ativos(client, bia) == ["poesia"]
    assert client.post(f"/api/v1/goals/{goal_ana}/ativar", headers=bia).status_code == 404
