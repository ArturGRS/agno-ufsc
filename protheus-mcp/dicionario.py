"""Mapa de tabelas físicas por empresa, lido do dicionário SX2.

No Protheus, cada empresa pode usar a própria tabela (SB1070) ou uma tabela
compartilhada de outra empresa (SA1010). O SX2 diz qual é qual (X2_ARQUIVO).
Na Alltech isso varia: na 07 a condição de pagamento é SE4010, na 05 os
compradores são SY1010 etc. Por isso NUNCA montamos o nome só pelo sufixo.
"""
from __future__ import annotations

import re
import threading
import time

import banco
from config import CONFIG

_NOME_FISICO = re.compile(r"^[A-Z][A-Z0-9]{2}[0-9]{2}0$")
_EMPRESA = re.compile(r"^[0-9]{2}$")
_CACHE_SEGUNDOS = 6 * 3600

_cache: dict[str, tuple[float, dict[str, str]]] = {}
_trava = threading.Lock()

# Tabelas usadas pelas consultas
ALIASES = (
    "SC5", "SC6", "SC9", "SD2", "SF2", "SE1", "SA1", "SA2", "SA3", "SA4", "SB1",
    "SE4", "SF4", "SM2", "SC7", "SC1", "SCR", "SAK", "SY1", "SD1", "CTT",
)


def validar_empresa(empresa: str) -> str:
    empresa = (empresa or "").strip().zfill(2)
    if not _EMPRESA.match(empresa) or empresa not in CONFIG.empresas:
        permitidas = ", ".join(CONFIG.empresas)
        raise banco.ErroConsulta(f"Empresa '{empresa}' não permitida. Use uma de: {permitidas}.")
    return empresa


def _ler_sx2(empresa: str) -> dict[str, str]:
    marcadores = ",".join("?" for _ in ALIASES)
    sql = (
        f"SELECT X2_CHAVE, X2_ARQUIVO FROM SX2{empresa}0 "
        f"WHERE D_E_L_E_T_ = ' ' AND X2_CHAVE IN ({marcadores})"
    )
    mapa: dict[str, str] = {}
    for linha in banco.consultar(sql, list(ALIASES)):
        chave = (linha.get("X2_CHAVE") or "").strip().upper()
        arquivo = (linha.get("X2_ARQUIVO") or "").strip().upper()
        if chave in ALIASES and _NOME_FISICO.match(arquivo):
            mapa[chave] = arquivo
    return mapa


def tabelas(empresa: str) -> dict[str, str]:
    """Devolve {alias: tabela física} para a empresa, com cache de 6 horas."""
    empresa = validar_empresa(empresa)
    agora = time.time()
    with _trava:
        em_cache = _cache.get(empresa)
        if em_cache and agora - em_cache[0] < _CACHE_SEGUNDOS:
            return em_cache[1]
    lidas = _ler_sx2(empresa)
    mapa = {alias: lidas.get(alias, f"{alias}{empresa}0") for alias in ALIASES}
    # Tabelas fora do SX2
    mapa["SX6"] = f"SX6{empresa}0"
    mapa["EMP"] = empresa
    with _trava:
        _cache[empresa] = (agora, mapa)
    return mapa


def limpar_cache() -> None:
    with _trava:
        _cache.clear()
