"""Acesso ao banco: PostgreSQL (``DATABASE_URL``) ou SQLite (modo autonomo e testes).

O SQL e escrito uma vez com o marcador ``?`` e convertido para ``%s`` no PostgreSQL.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

log = logging.getLogger("auth.banco")


class BancoIndisponivel(Exception):
    """O banco nao respondeu (servico fora, rede, credencial errada)."""


class EmailJaCadastrado(Exception):
    pass


_ESQUEMA = {
    "postgresql": """
        CREATE TABLE IF NOT EXISTS usuarios (
            id         SERIAL PRIMARY KEY,
            nome       TEXT NOT NULL,
            email      TEXT NOT NULL UNIQUE,
            senha_hash TEXT NOT NULL,
            criado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """,
    "sqlite": """
        CREATE TABLE IF NOT EXISTS usuarios (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            nome       TEXT NOT NULL,
            email      TEXT NOT NULL UNIQUE,
            senha_hash TEXT NOT NULL,
            criado_em  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """,
}


def _normalizar(linha: dict[str, Any]) -> dict[str, Any]:
    saida = dict(linha)
    if isinstance(saida.get("criado_em"), datetime):
        saida["criado_em"] = saida["criado_em"].isoformat()
    return saida


class Banco:
    def __init__(self, database_url: str, sqlite_path: str) -> None:
        self.url = database_url
        self.sqlite_path = sqlite_path
        self.modo = "postgresql" if database_url else "sqlite"
        self._esquema_pronto = False
        self._trava = threading.Lock()

    @contextmanager
    def conexao(self) -> Iterator[Any]:
        if self.modo == "postgresql":
            import psycopg
            from psycopg.rows import dict_row

            try:
                con = psycopg.connect(self.url, connect_timeout=3, row_factory=dict_row)
            except psycopg.OperationalError as exc:
                raise BancoIndisponivel(str(exc).strip()) from exc
            try:
                with con:  # commit se sair sem erro, rollback se levantar excecao
                    yield con
            finally:
                con.close()
        else:
            try:
                con = sqlite3.connect(self.sqlite_path, timeout=5)
            except sqlite3.OperationalError as exc:
                raise BancoIndisponivel(str(exc)) from exc
            con.row_factory = sqlite3.Row
            try:
                yield con
                con.commit()
            except Exception:
                con.rollback()
                raise
            finally:
                con.close()

    def _exec(self, con: Any, sql: str, params: tuple = ()) -> Any:
        if self.modo == "postgresql":
            sql = sql.replace("?", "%s")
        return con.execute(sql, params)

    def garantir_esquema(self) -> None:
        """Cria a tabela se preciso. Idempotente: pode rodar N vezes."""
        if self._esquema_pronto:
            return
        with self._trava:
            if self._esquema_pronto:
                return
            with self.conexao() as con:
                con.execute(_ESQUEMA[self.modo])
            self._esquema_pronto = True
            log.info("banco pronto (modo %s)", self.modo)

    def ping(self) -> bool:
        try:
            with self.conexao() as con:
                con.execute("SELECT 1")
            return True
        except Exception as exc:  # noqa: BLE001 - o ping so informa
            log.warning("banco sem resposta: %s", exc)
            return False

    # ----------------------------------------------------------------- usuarios
    def criar_usuario(self, nome: str, email: str, senha_hash: str) -> dict[str, Any]:
        self.garantir_esquema()
        try:
            with self.conexao() as con:
                self._exec(
                    con,
                    "INSERT INTO usuarios (nome, email, senha_hash) VALUES (?, ?, ?)",
                    (nome, email, senha_hash),
                )
                usuario = self._buscar(con, "email", email)
        except sqlite3.IntegrityError as exc:
            raise EmailJaCadastrado(email) from exc
        except Exception as exc:
            if type(exc).__name__ == "UniqueViolation":  # psycopg.errors.UniqueViolation
                raise EmailJaCadastrado(email) from exc
            raise
        assert usuario is not None
        return usuario

    def _buscar(self, con: Any, campo: str, valor: Any) -> dict[str, Any] | None:
        # `campo` vem sempre do codigo (nunca do usuario), por isso o f-string e seguro.
        cur = self._exec(con, f"SELECT * FROM usuarios WHERE {campo} = ?", (valor,))
        linha = cur.fetchone()
        return _normalizar(dict(linha)) if linha else None

    def buscar_por_email(self, email: str) -> dict[str, Any] | None:
        self.garantir_esquema()
        with self.conexao() as con:
            return self._buscar(con, "email", email)

    def buscar_por_id(self, usuario_id: int) -> dict[str, Any] | None:
        self.garantir_esquema()
        with self.conexao() as con:
            return self._buscar(con, "id", usuario_id)
