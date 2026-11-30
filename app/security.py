"""Senha e token. Sem dependencia alem do PyJWT.

* Senhas: hash **scrypt** (biblioteca padrao) com sal aleatorio por usuario.
* Tokens: **JWT** HS256 assinado com ``JWT_SECRET``, com ``exp`` obrigatorio.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any

import jwt

_N, _R, _P = 2**14, 8, 1


class TokenInvalido(Exception):
    """Token ausente, malformado, adulterado ou expirado."""


def hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${sal.hex()}${h.hex()}"


def verificar_senha(senha: str, armazenado: str) -> bool:
    try:
        _, sal_hex, h_hex = armazenado.split("$")
        esperado = bytes.fromhex(h_hex)
        h = hashlib.scrypt(
            senha.encode(), salt=bytes.fromhex(sal_hex), n=_N, r=_R, p=_P, dklen=len(esperado)
        )
    except ValueError:
        return False
    return hmac.compare_digest(h, esperado)


# Usado no login de e-mail inexistente: gasta o mesmo tempo de um login real e
# nao revela, pelo tempo de resposta, se o e-mail esta cadastrado.
HASH_FALSO = hash_senha("senha-que-ninguem-usa")


def criar_token(usuario: dict[str, Any], segredo: str, ttl: int) -> str:
    agora = int(time.time())
    claims = {
        "sub": str(usuario["id"]),
        "email": usuario["email"],
        "iat": agora,
        "exp": agora + ttl,
    }
    return jwt.encode(claims, segredo, algorithm="HS256")


def validar_token(token: str, segredo: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token, segredo, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )
    except jwt.PyJWTError as exc:
        raise TokenInvalido(str(exc)) from exc
