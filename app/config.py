"""Configuracao lida do ambiente. Nada e obrigatorio para desenvolver.

Variavel       Exemplo                                    Efeito
DATABASE_URL   postgresql://postgres:senha@banco:5432/auth    usa PostgreSQL (senao, SQLite)
SQLITE_PATH    /tmp/auth.db                               arquivo do SQLite (modo autonomo)
JWT_SECRET     (string longa e aleatoria)                 chave que assina os tokens
TOKEN_TTL      3600                                       validade do token, em segundos
PORT           8000                                       porta (so para ``python -m app``)

Em producao, JWT_SECRET deve ser igual em todas as replicas. Sem ela, o
processo gera uma chave aleatoria so sua: serve para desenvolvimento, mas os
tokens deixam de valer a cada reinicio e nao sao aceitos por outras replicas.
"""

import os
import secrets
import socket

VERSAO = "1.0.0"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_PATH = os.getenv("SQLITE_PATH", "auth.db")
TOKEN_TTL = int(os.getenv("TOKEN_TTL", "3600"))

JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
JWT_SECRET_GERADO = not JWT_SECRET
if JWT_SECRET_GERADO:
    JWT_SECRET = secrets.token_urlsafe(48)

# No Kubernetes o HOSTNAME e o nome do pod: mostra qual replica respondeu.
INSTANCIA = os.getenv("HOSTNAME") or socket.gethostname()
