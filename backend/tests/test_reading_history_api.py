"""Histórico de leitura: um livro aparece uma vez só por leitor."""

from tests.fakes_api import login

LIVRO = {"book_id": "g-duna", "titulo": "Duna", "autor": "Frank Herbert", "status": "lendo"}


def _adicionar(client, headers, livro=LIVRO):
    return client.post("/api/v1/reading-history/", json=livro, headers=headers)


def test_livro_repetido_da_409_e_nao_duplica(client):
    headers = login(client, "a@teste.com")

    assert _adicionar(client, headers).status_code == 201
    repetido = _adicionar(client, headers)

    assert repetido.status_code == 409
    assert "já está no seu histórico" in repetido.json()["detail"]
    historico = client.get("/api/v1/reading-history/", headers=headers).json()
    assert [e["book_id"] for e in historico] == ["g-duna"]


def test_mesmo_livro_pode_estar_no_historico_de_leitores_diferentes(client):
    ana = login(client, "b@teste.com")
    bia = login(client, "c@teste.com")

    assert _adicionar(client, ana).status_code == 201
    assert _adicionar(client, bia).status_code == 201


def test_livro_removido_pode_ser_adicionado_de_novo(client):
    headers = login(client, "d@teste.com")
    entry_id = _adicionar(client, headers).json()["id"]

    client.delete(f"/api/v1/reading-history/{entry_id}", headers=headers)

    assert _adicionar(client, headers).status_code == 201
