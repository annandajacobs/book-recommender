"""Fakes e helpers compartilhados pelos testes de API de recomendação."""

import json

from api.infrastructure.google_books.schemas import BookCandidate
from api.infrastructure.llm.client import UsoTokens
from api.infrastructure.llm.schemas import (
    AvaliacaoLoteResult,
    DiscoveryResult,
    KeywordExtractionResult,
)

LIVROS = ["Duna", "Fundação", "Neuromancer", "Hyperion", "Solaris", "Ubik"]
PAGINAS = {"Duna": 680, "Fundação": 320, "Neuromancer": 300}


class LlmRoteiro:
    """Descoberta sempre sugere LIVROS; a avaliação aprova todo candidato recebido."""

    modelo = "fake"

    def __init__(self):
        self.uso = UsoTokens()
        self.descobertas: list[dict] = []
        self.avaliacoes: list[dict] = []

    def chat_json(self, system_prompt, user_prompt, schema=None):
        payload = json.loads(user_prompt)
        if schema is DiscoveryResult:
            self.descobertas.append(payload)
            return json.dumps({"candidatos": [{"titulo": t, "autor": "Autor"} for t in LIVROS]})
        if schema is AvaliacaoLoteResult:
            self.avaliacoes.append(payload)
            return json.dumps(
                {
                    "avaliacoes": [
                        {"id": c["id"], "atende_objetivo": True, "justificativa": "ok"}
                        for c in payload["candidatos"]
                    ]
                }
            )
        if schema is KeywordExtractionResult:  # pipeline legado
            return json.dumps({"keywords": ["ficção científica"]})
        raise AssertionError(f"chamada inesperada ao LLM: {schema}")


class GoogleBooksFake:
    def validar_candidatos_descoberta(self, candidatos):
        return [
            (
                c,
                [
                    BookCandidate(
                        id=f"g-{c.titulo}",
                        titulo=c.titulo,
                        autor="Autor",
                        paginas=PAGINAS.get(c.titulo),
                    )
                ],
            )
            for c in candidatos
        ]

    def search(self, query):
        return []  # pipeline legado sem resultados


def login(client, email: str) -> dict:
    client.post(
        "/api/v1/auth/register", json={"nome": "Leitor", "email": email, "senha": "senha12345"}
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": email, "senha": "senha12345"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def criar_objetivo(client, headers, objetivo="ficção científica") -> int:
    return client.post("/api/v1/goals/", json={"objetivo": objetivo}, headers=headers).json()["id"]
