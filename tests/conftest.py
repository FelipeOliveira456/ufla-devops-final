"""Os testes rodam no modo autonomo (SQLite temporario).

As variaveis de ambiente sao definidas ANTES de importar a aplicacao, porque
``app.config`` as le no momento do import.
"""

import itertools
import os
import tempfile

_pasta = tempfile.mkdtemp(prefix="auth-service-testes-")
os.environ["SQLITE_PATH"] = os.path.join(_pasta, "teste.db")
os.environ["JWT_SECRET"] = "segredo-de-teste-nao-usar-em-producao"
os.environ.pop("DATABASE_URL", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import api  # noqa: E402

_contador = itertools.count(1)


@pytest.fixture(scope="session")
def cliente():
    with TestClient(api, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def usuario(cliente):
    """Um usuario novo e cadastrado; devolve (dados_do_cadastro, resposta)."""
    n = next(_contador)
    dados = {"nome": f"Usuário {n}", "email": f"user{n}@exemplo.com", "senha": "senha-segura-123"}
    r = cliente.post("/auth/register", json=dados)
    assert r.status_code == 201
    return dados, r.json()


@pytest.fixture
def token(cliente, usuario):
    dados, _ = usuario
    r = cliente.post("/auth/login", json={"email": dados["email"], "senha": dados["senha"]})
    return r.json()["access_token"]
