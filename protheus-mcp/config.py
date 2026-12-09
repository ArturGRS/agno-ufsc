"""Configuração do servidor MCP Protheus.

Lê variáveis de ambiente e, se existir, o arquivo .env na mesma pasta
(sem sobrescrever variáveis já definidas no sistema).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PASTA = Path(__file__).resolve().parent


def _carregar_env(caminho: Path) -> None:
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave, valor = chave.strip(), valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        os.environ.setdefault(chave, valor)


_carregar_env(PASTA / ".env")


def _lista(nome: str, padrao: str) -> list[str]:
    return [p.strip() for p in os.environ.get(nome, padrao).split(",") if p.strip()]


def _bool(nome: str, padrao: bool) -> bool:
    v = os.environ.get(nome)
    if v is None:
        return padrao
    return v.strip().lower() in ("1", "s", "sim", "true", "yes", "y")


NOMES_EMPRESAS = {
    "01": "Alltech Tools",
    "02": "Alltech Steel",
    "03": "Alltech Máquinas",
    "04": "Steelmach",
    "05": "Alltech Robótica",
    "06": "Alltech Participações",
    "07": "Allservice",
    "08": "CarbideTools",
    "10": "Allmobility",
    "11": "NCAM",
    "12": "Semearh",
    "13": "New Mobility Joinville",
    "14": "New Mobility Jaraguá",
    "15": "Gholias",
    "16": "Alltech Lab",
    "17": "AWS Recharge",
}

# Raízes de CNPJ (8 primeiros dígitos) das empresas do grupo, para marcar intercompany
RAIZES_CNPJ_GRUPO_PADRAO = (
    "12450324,04465866,07884692,07370862,07884700,14899724,19599330,"
    "20551904,34357100,34159114,37011099,36277498,36504327,41543925,"
    "44962476,18787765"
)


def _string_conexao() -> str:
    pronta = os.environ.get("PROTHEUS_CONN", "").strip()
    if pronta:
        return pronta
    senha = os.environ.get("PROTHEUS_PASSWORD", "").replace("}", "}}")
    partes = [
        f"DRIVER={{{os.environ.get('ODBC_DRIVER', 'ODBC Driver 18 for SQL Server')}}}",
        f"SERVER={os.environ.get('PROTHEUS_SERVER', '')}",
        f"DATABASE={os.environ.get('PROTHEUS_DATABASE', '')}",
        f"UID={os.environ.get('PROTHEUS_USER', '')}",
        f"PWD={{{senha}}}",
        f"Encrypt={os.environ.get('PROTHEUS_ENCRYPT', 'no')}",
        f"TrustServerCertificate={os.environ.get('PROTHEUS_TRUST_CERT', 'yes')}",
        "ApplicationIntent=ReadOnly",
        "APP=Protheus MCP",
    ]
    return ";".join(partes) + ";"


@dataclass(frozen=True)
class Config:
    conexao: str = field(default_factory=_string_conexao, repr=False)
    banco_nome: str = field(default_factory=lambda: os.environ.get("PROTHEUS_DATABASE", "(definido em PROTHEUS_CONN)"))
    empresas: tuple[str, ...] = field(default_factory=lambda: tuple(_lista("EMPRESAS_PERMITIDAS", "01,03,05,07")))
    setores: tuple[str, ...] = field(default_factory=lambda: tuple(s.lower() for s in _lista("MCP_SETORES", "vendas,compras,financeiro,cadastros")))
    raizes_grupo: tuple[str, ...] = field(default_factory=lambda: tuple(_lista("RAIZES_CNPJ_GRUPO", RAIZES_CNPJ_GRUPO_PADRAO)))
    limite_linhas: int = field(default_factory=lambda: int(os.environ.get("LIMITE_LINHAS", "300")))
    timeout_consulta: int = field(default_factory=lambda: int(os.environ.get("TIMEOUT_CONSULTA_SEG", "60")))
    leitura_sem_bloqueio: bool = field(default_factory=lambda: _bool("LEITURA_SEM_BLOQUEIO", True))
    ambiente: str = field(default_factory=lambda: os.environ.get("AMBIENTE", "HOMOLOGACAO"))
    # HTTP
    http_host: str = field(default_factory=lambda: os.environ.get("MCP_HOST", "127.0.0.1"))
    http_porta: int = field(default_factory=lambda: int(os.environ.get("MCP_PORTA", "8765")))
    http_token: str = field(default_factory=lambda: os.environ.get("MCP_TOKEN", ""), repr=False)
    http_hosts_permitidos: tuple[str, ...] = field(default_factory=lambda: tuple(_lista("MCP_HOSTS_PERMITIDOS", "")))
    pasta_logs: Path = field(default_factory=lambda: Path(os.environ.get("PASTA_LOGS", str(PASTA / "logs"))))


CONFIG = Config()
