import time

import jwt
import pytest

from app import security

SEGREDO = "um-segredo-de-teste-com-mais-de-32-bytes"
USUARIO = {"id": 7, "email": "a@b.com"}


def test_hash_nao_guarda_a_senha_e_usa_sal():
    h1, h2 = security.hash_senha("minha-senha"), security.hash_senha("minha-senha")
    assert "minha-senha" not in h1
    assert h1 != h2  # sal aleatorio


def test_verificar_senha():
    h = security.hash_senha("minha-senha")
    assert security.verificar_senha("minha-senha", h)
    assert not security.verificar_senha("outra-senha", h)


def test_hash_corrompido_nao_valida():
    assert not security.verificar_senha("x", "lixo")


def test_token_ida_e_volta():
    token = security.criar_token(USUARIO, SEGREDO, 60)
    claims = security.validar_token(token, SEGREDO)
    assert claims["sub"] == "7"
    assert claims["email"] == "a@b.com"


def test_token_com_outro_segredo_e_rejeitado():
    token = security.criar_token(USUARIO, SEGREDO, 60)
    with pytest.raises(security.TokenInvalido):
        security.validar_token(token, "outro-segredo-de-teste-com-32-bytes-ou-mais")


def test_token_expirado_e_rejeitado():
    token = security.criar_token(USUARIO, SEGREDO, -10)
    with pytest.raises(security.TokenInvalido):
        security.validar_token(token, SEGREDO)


def test_token_sem_exp_e_rejeitado():
    token = jwt.encode({"sub": "1", "email": "a@b.com"}, SEGREDO, algorithm="HS256")
    with pytest.raises(security.TokenInvalido):
        security.validar_token(token, SEGREDO)


def test_token_alg_none_e_rejeitado():
    token = jwt.encode({"sub": "1", "exp": int(time.time()) + 60}, None, algorithm="none")
    with pytest.raises(security.TokenInvalido):
        security.validar_token(token, SEGREDO)
