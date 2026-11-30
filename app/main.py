"""A API HTTP do Auth Service.

Operacao (usada por Docker, Kubernetes e Nomad):
    GET  /health   vivo?  --- nao toca em dependencia nenhuma (liveness)
    GET  /ready    pronto? --- confere o banco; 503 se falhar (readiness)
    GET  /api/info versao, modo do banco e nome da instancia que respondeu

Autenticacao:
    POST /auth/register  cadastra um usuario
    POST /auth/login     troca e-mail e senha por um token JWT
    GET  /auth/me        dados do usuario do token (header Authorization: Bearer ...)
    POST /auth/verify    diz se um token e valido (para outros microsservicos)
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import config, security
from app.database import Banco, BancoIndisponivel, EmailJaCadastrado

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("auth")

banco = Banco(config.DATABASE_URL, config.SQLITE_PATH)

EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    log.info("auth-service %s subindo (banco=%s, instancia=%s)",
             config.VERSAO, banco.modo, config.INSTANCIA)
    if config.JWT_SECRET_GERADO:
        log.warning("JWT_SECRET nao definida: usando chave aleatoria deste processo "
                    "(ok para desenvolvimento; em producao defina a mesma em todas as replicas)")
    try:
        banco.garantir_esquema()
    except BancoIndisponivel as exc:
        # Nao derruba o processo: o /ready reporta e a primeira requisicao tenta de novo.
        log.warning("banco indisponivel na subida (%s); seguirei tentando", exc)
    yield


api = FastAPI(
    title="Auth Service",
    version=config.VERSAO,
    description="Microsserviço de autenticação: cadastro, login com JWT e verificação de token.",
    lifespan=ciclo_de_vida,
)


# ------------------------------------------------------------------ modelos
class CadastroEntrada(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    email: str = Field(pattern=EMAIL, max_length=200)
    senha: str = Field(min_length=8, max_length=128)


class LoginEntrada(BaseModel):
    email: str = Field(max_length=200)
    senha: str = Field(max_length=128)


class VerificarEntrada(BaseModel):
    token: str


def _publico(usuario: dict[str, Any]) -> dict[str, Any]:
    """Nunca devolve o hash da senha."""
    return {k: usuario[k] for k in ("id", "nome", "email", "criado_em")}


@api.exception_handler(BancoIndisponivel)
async def _banco_fora(_: Request, exc: BancoIndisponivel) -> JSONResponse:
    log.error("banco indisponivel: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "banco de dados indisponível"})


# ------------------------------------------------------------------ operacao
@api.get("/health", tags=["operação"])
def health() -> dict[str, str]:
    """Liveness: responde se o processo esta de pe. Nunca consulta dependencias."""
    return {"status": "ok", "versao": config.VERSAO}


@api.get("/ready", tags=["operação"])
def ready() -> JSONResponse:
    """Readiness: so e 200 quando o banco responde."""
    ok = banco.ping()
    return JSONResponse(status_code=200 if ok else 503,
                        content={"status": "ok" if ok else "indisponível",
                                 "banco": "ok" if ok else "falha"})


@api.get("/api/info", tags=["operação"])
def info() -> dict[str, str]:
    return {
        "aplicacao": "auth-service",
        "versao": config.VERSAO,
        "banco": banco.modo,
        "instancia": config.INSTANCIA,
    }


# --------------------------------------------------------------- autenticacao
@api.post("/auth/register", status_code=201, tags=["autenticação"])
def cadastrar(entrada: CadastroEntrada) -> dict[str, Any]:
    email = entrada.email.strip().lower()
    try:
        usuario = banco.criar_usuario(
            entrada.nome.strip(), email, security.hash_senha(entrada.senha)
        )
    except EmailJaCadastrado:
        raise HTTPException(status_code=409, detail="e-mail já cadastrado") from None
    log.info("usuario %s cadastrado", usuario["id"])
    return _publico(usuario)


@api.post("/auth/login", tags=["autenticação"])
def login(entrada: LoginEntrada) -> dict[str, Any]:
    usuario = banco.buscar_por_email(entrada.email.strip().lower())
    # Sempre verifica um hash, mesmo sem usuario: mesmo tempo e mesma resposta.
    hash_ = usuario["senha_hash"] if usuario else security.HASH_FALSO
    senha_ok = security.verificar_senha(entrada.senha, hash_)
    if usuario is None or not senha_ok:
        raise HTTPException(
            status_code=401,
            detail="e-mail ou senha inválidos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = security.criar_token(usuario, config.JWT_SECRET, config.TOKEN_TTL)
    return {"access_token": token, "token_type": "bearer", "expires_in": config.TOKEN_TTL}


def _usuario_do_token(authorization: str | None) -> dict[str, Any]:
    nao_autorizado = HTTPException(
        status_code=401, detail="token ausente ou inválido",
        headers={"WWW-Authenticate": "Bearer"},
    )
    esquema, _, token = (authorization or "").partition(" ")
    if esquema.lower() != "bearer" or not token:
        raise nao_autorizado
    try:
        claims = security.validar_token(token, config.JWT_SECRET)
        usuario = banco.buscar_por_id(int(claims["sub"]))
    except (security.TokenInvalido, ValueError):
        raise nao_autorizado from None
    if usuario is None:
        raise nao_autorizado
    return usuario


@api.get("/auth/me", tags=["autenticação"])
def eu(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    return _publico(_usuario_do_token(authorization))


@api.post("/auth/verify", tags=["autenticação"])
def verificar(entrada: VerificarEntrada) -> dict[str, Any]:
    """Para outros microsservicos: o token e valido? De quem e?"""
    try:
        claims = security.validar_token(entrada.token, config.JWT_SECRET)
    except security.TokenInvalido:
        return {"valido": False}
    return {"valido": True, "usuario_id": int(claims["sub"]), "email": claims["email"],
            "expira_em": claims["exp"]}
