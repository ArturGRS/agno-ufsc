"""Acesso ao banco do Protheus — SOMENTE LEITURA.

Toda consulta passa por `consultar()`, que:
  * recusa qualquer comando que não seja SELECT/WITH;
  * usa parâmetros (?) — nunca concatena valores vindos do usuário;
  * aplica timeout e limite de linhas;
  * converte Decimal/data para tipos que viram JSON.
"""
from __future__ import annotations

import datetime as _dt
import decimal
import re
from typing import Any, Callable

from config import CONFIG

_SQL_PERMITIDO = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
_SQL_PROIBIDO = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|REVOKE|DENY|BACKUP|RESTORE|SHUTDOWN|DBCC)\b",
    re.IGNORECASE,
)


class ErroConsulta(Exception):
    """Erro de consulta com mensagem segura para devolver ao agente."""


def _valor_json(v: Any) -> Any:
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    if isinstance(v, str):
        return v.rstrip()
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return v


def _validar_sql(sql: str) -> None:
    if not _SQL_PERMITIDO.match(sql):
        raise ErroConsulta("Somente consultas SELECT são permitidas.")
    # Remove literais entre aspas antes de procurar comandos proibidos
    sem_literais = re.sub(r"'[^']*'", "''", sql)
    if _SQL_PROIBIDO.search(sem_literais):
        raise ErroConsulta("Comando não permitido na consulta.")


def _executar_pyodbc(sql: str, params: list[Any], max_linhas: int) -> tuple[list[str], list[tuple]]:
    try:
        import pyodbc  # importado aqui para o servidor subir mesmo sem driver (útil em testes)
    except ImportError as e:
        raise ErroConsulta("Pacote pyodbc não instalado. Rode: pip install -r requirements.txt") from e

    try:
        con = pyodbc.connect(CONFIG.conexao, autocommit=True, timeout=15)
    except pyodbc.Error as e:  # noqa: BLE001
        raise ErroConsulta(f"Falha ao conectar no banco: {e.args[-1] if e.args else e}") from e
    try:
        con.timeout = CONFIG.timeout_consulta
        cur = con.cursor()
        if CONFIG.leitura_sem_bloqueio:
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
        cur.execute(sql, params)
        colunas = [c[0] for c in cur.description] if cur.description else []
        linhas = cur.fetchmany(max_linhas) if max_linhas else cur.fetchall()
        return colunas, linhas
    except pyodbc.Error as e:  # noqa: BLE001
        raise ErroConsulta(f"Erro no banco: {e.args[-1] if e.args else e}") from e
    finally:
        con.close()


# Pode ser trocado nos testes por uma função falsa
executor: Callable[[str, list[Any], int], tuple[list[str], list[tuple]]] = _executar_pyodbc


def consultar(sql: str, params: list[Any] | None = None, max_linhas: int = 0) -> list[dict[str, Any]]:
    """Executa um SELECT parametrizado e devolve lista de dicionários."""
    params = list(params or [])
    _validar_sql(sql)
    if sql.count("?") != len(params):
        raise ErroConsulta(f"Parâmetros incompatíveis ({sql.count('?')} marcadores, {len(params)} valores).")
    colunas, linhas = executor(sql, params, max_linhas)
    return [{c: _valor_json(v) for c, v in zip(colunas, linha)} for linha in linhas]
