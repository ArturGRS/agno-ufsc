"""Servidor MCP — Protheus Alltech (somente leitura).

Modos de execução:
    python server.py                 -> local (stdio), para Claude desktop / VS Code na mesma máquina
    python server.py --http          -> HTTP (http://MCP_HOST:MCP_PORTA/mcp), para outras máquinas
    python server.py --listar        -> mostra as ferramentas habilitadas e sai
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as _dt
import hmac
import json
import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from typing import Any, Literal

import anyio

import banco
import consultas as Q
import dicionario
from config import CONFIG, NOMES_EMPRESAS, PASTA

from mcp.server.apps import Apps, ResourcePermissions
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

# --------------------------------------------------------------------------
# Log (nunca em stdout: no modo stdio, stdout é o canal do protocolo)
# --------------------------------------------------------------------------
CONFIG.pasta_logs.mkdir(parents=True, exist_ok=True)
log = logging.getLogger("protheus_mcp")
log.setLevel(logging.INFO)
log.propagate = False
_arq = RotatingFileHandler(CONFIG.pasta_logs / "protheus_mcp.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
_arq.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
log.addHandler(_arq)
_err = logging.StreamHandler(sys.stderr)
_err.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
log.addHandler(_err)

SO_LEITURA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

INSTRUCOES = f"""
Ferramentas de CONSULTA (somente leitura) ao ERP TOTVS Protheus do Grupo Alltech.
Ambiente: {CONFIG.ambiente}. Empresas disponíveis: {", ".join(f"{e} = {NOMES_EMPRESAS.get(e, e)}" for e in CONFIG.empresas)}.

Regras para responder:
- Sempre informe a empresa (código e nome). Se o usuário não disser, pergunte ou use listar_empresas.
- Valores: use as colunas *_REAIS (já convertidas pela taxa do pedido ou cotação do dia). VALOR_ITEM está na moeda
  original do pedido (veja DESC_MOEDA). Se ORIGEM_TAXA = 'Cotação do dia (SM2)', diga que o valor em reais é estimado.
- Pedidos de venda com DESC_TES de LOCAÇÃO são parcelas de contrato, não carteira de vendas. Remessas
  (TES_GERA_DUPLICATA = 'N') não têm efeito financeiro. Separe isso ao falar de carteira ou faturamento.
- INTERCOMPANY = 'S' indica venda para outra empresa do grupo.
- Para achar o código de um cliente ou fornecedor pelo nome ou CNPJ, use buscar_cliente / buscar_fornecedor.
- Se a resposta vier com 'truncado': true, avise que há mais registros e sugira filtros.
- Não invente dados: se a ferramenta não trouxe, diga que não encontrou.
- Se o usuário pedir a tela, o painel ou quiser consultar por conta própria, use abrir_tela_consulta.
""".strip()


# --------------------------------------------------------------------------
# Execução com log, limite e tratamento de erro
# --------------------------------------------------------------------------
def _limite(valor: int | None) -> int:
    if not valor or valor < 1:
        return min(100, CONFIG.limite_linhas)
    return min(int(valor), CONFIG.limite_linhas)


async def _rodar(nome: str, args: dict[str, Any], fn) -> dict[str, Any]:
    inicio = time.perf_counter()
    try:
        resultado = await anyio.to_thread.run_sync(fn)
        ms = int((time.perf_counter() - inicio) * 1000)
        log.info("ferramenta=%s args=%s linhas=%s ms=%s", nome, json.dumps(args, ensure_ascii=False, default=str),
                 resultado.get("total_linhas", "-"), ms)
        resultado.setdefault("ambiente", CONFIG.ambiente)
        return resultado
    except (banco.ErroConsulta, ValueError) as e:
        log.warning("ferramenta=%s args=%s erro=%s", nome, json.dumps(args, ensure_ascii=False, default=str), e)
        return {"erro": str(e)}
    except Exception:  # noqa: BLE001
        log.exception("ferramenta=%s falhou", nome)
        return {"erro": "Falha inesperada ao consultar o Protheus. Verifique o log do servidor."}


def _lista(linhas: list[dict[str, Any]], limite: int, **extra) -> dict[str, Any]:
    truncado = len(linhas) > limite
    linhas = linhas[:limite]
    return {"total_linhas": len(linhas), "truncado": truncado, **extra, "linhas": linhas}


def _soma(linhas, campo):
    return round(sum((l.get(campo) or 0) for l in linhas), 2)


def _periodo(data_de: str | None, data_ate: str | None, dias_padrao: int = 365) -> tuple[str, str]:
    hoje = _dt.date.today()
    ate = Q.data_protheus(data_ate, hoje)
    de = Q.data_protheus(data_de, hoje - _dt.timedelta(days=dias_padrao))
    if de > ate:
        raise ValueError("data_de maior que data_ate.")
    return de, ate


SituacaoVenda = Literal[
    "Em aberto - não liberado", "Liberado - apto a faturar", "Bloqueado por crédito",
    "Bloqueado por estoque", "Faturado parcial", "Faturado", "Eliminado por resíduo",
]
SituacaoCompra = Literal[
    "Em aberto", "Em aberto - atrasado", "Aguardando aprovação", "Reprovado",
    "Bloqueado - sem aprovador pendente", "Recebido parcial", "Recebido", "Recebido a maior",
    "Eliminado por resíduo",
]


# ==========================================================================
# GERAL
# ==========================================================================
async def listar_empresas() -> dict[str, Any]:
    """Lista as empresas do grupo disponíveis para consulta (código e nome) e o ambiente do banco."""
    return {
        "ambiente": CONFIG.ambiente,
        "empresas": [{"codigo": e, "nome": NOMES_EMPRESAS.get(e, e)} for e in CONFIG.empresas],
    }


async def diagnostico(empresa: str) -> dict[str, Any]:
    """Verifica a conexão com o Protheus: banco, hora do servidor, data do último pedido de venda e de compra
    e o mapa de tabelas físicas (SX2) usado para a empresa. Use para checar se os dados estão atualizados."""
    def fn():
        emp = dicionario.validar_empresa(empresa)
        dicionario.limpar_cache()
        tab = dicionario.tabelas(emp)
        info = banco.consultar(Q.montar(Q.DIAGNOSTICO, tab))[0]
        return {"empresa": emp, "nome_empresa": NOMES_EMPRESAS.get(emp, emp), **info,
                "tabelas": {k: v for k, v in tab.items() if k != "EMP"}}
    return await _rodar("diagnostico", {"empresa": empresa}, fn)


Aba = Literal["vendas", "compras", "financeiro", "cadastros", "diagnostico"]


async def abrir_tela_consulta(empresa: str | None = None, aba: Aba | None = None, numero: str | None = None) -> dict[str, Any]:
    """Abre a TELA interativa de consulta ao Protheus dentro da conversa: formulários de pedidos de venda e de
    compra (pedido, lista com filtros, resumo), títulos a receber, busca de clientes/fornecedores e diagnóstico,
    com tabelas ordenáveis e cópia para o Excel. Use quando o usuário pedir a tela, o painel, ou quiser
    consultar por conta própria. Os parâmetros são opcionais e só pré-preenchem a tela.

    Args:
        empresa: código da empresa já selecionada (ex.: '07').
        aba: aba inicial.
        numero: número de pedido para abrir direto (aba vendas, compras ou financeiro).
    """
    def fn():
        emp = None
        if empresa:
            emp = dicionario.validar_empresa(empresa)
        setores = [s for s in ("vendas", "compras", "financeiro", "cadastros") if s in CONFIG.setores]
        return {
            "mensagem": "Tela de consulta aberta. O usuário faz as consultas na própria tela.",
            "ambiente": CONFIG.ambiente,
            "empresas": [{"codigo": e, "nome": NOMES_EMPRESAS.get(e, e)} for e in CONFIG.empresas],
            "setores": setores,
            "inicial": {"empresa": emp, "aba": aba, "numero": (numero or "").strip() or None},
        }
    return await _rodar("abrir_tela_consulta", {"empresa": empresa, "aba": aba, "numero": numero}, fn)


# ==========================================================================
# VENDAS
# ==========================================================================
async def pedido_venda(empresa: str, numero: str, filial: str | None = None) -> dict[str, Any]:
    """Situação completa de UM pedido de venda: itens, cliente, vendedor, condição de pagamento, TES,
    liberação de crédito/estoque, notas fiscais emitidas, valores em reais e situação de cada item.

    Args:
        empresa: código da empresa (ex.: '07').
        numero: número do pedido (ex.: '007514').
        filial: código da filial, se o mesmo número existir em mais de uma filial.
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        num = Q.codigo(numero, 6)
        if not num:
            raise ValueError("Informe o número do pedido.")
        filtro, p = Q.filtros_venda(numero=num, filial=Q.codigo(filial, 2))
        sql = Q.montar(Q.VENDAS_BASE, dicionario.tabelas(emp)) + filtro + "\nORDER BY C5.C5_FILIAL, C6.C6_ITEM"
        linhas = banco.consultar(sql, p, max_linhas=CONFIG.limite_linhas + 1)
        if not linhas:
            return {"total_linhas": 0, "mensagem": f"Pedido de venda {num} não encontrado na empresa {emp}."}
        return _lista(
            linhas, CONFIG.limite_linhas,
            resumo={
                "valor_total_reais": _soma(linhas, "VALOR_ITEM_REAIS"),
                "saldo_a_faturar_reais": _soma(linhas, "SALDO_VALOR_REAIS"),
                "situacoes": sorted({l["SITUACAO"] for l in linhas}),
                "notas_fiscais": sorted({l["ULTIMA_NF"] for l in linhas if l.get("ULTIMA_NF")}),
            },
        )
    return await _rodar("pedido_venda", {"empresa": empresa, "numero": numero, "filial": filial}, fn)


async def listar_pedidos_venda(
    empresa: str,
    situacao: SituacaoVenda | None = None,
    somente_em_aberto: bool = False,
    cliente: str | None = None,
    vendedor: str | None = None,
    filial: str | None = None,
    data_de: str | None = None,
    data_ate: str | None = None,
    incluir_intercompany: bool = True,
    detalhado: bool = False,
    limite: int = 100,
) -> dict[str, Any]:
    """Lista itens de pedidos de venda com filtros. Uma linha por item.

    Args:
        empresa: código da empresa (ex.: '07').
        situacao: filtra por situação do item.
        somente_em_aberto: só itens com saldo a faturar.
        cliente: código do cliente (use buscar_cliente para achar pelo nome).
        vendedor: código do vendedor.
        filial: código da filial.
        data_de / data_ate: período de emissão, AAAA-MM-DD (padrão: últimos 365 dias).
        incluir_intercompany: False para excluir vendas a empresas do grupo.
        detalhado: True traz todas as colunas; False traz as principais.
        limite: máximo de linhas (padrão 100).
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        lim = _limite(limite)
        de, ate = _periodo(data_de, data_ate)
        filtro, p_in = Q.filtros_venda(cliente=Q.codigo(cliente, 6), vendedor=Q.codigo(vendedor, 6),
                                       filial=Q.codigo(filial, 2), data_de=de, data_ate=ate,
                                       somente_em_aberto=somente_em_aberto)
        base = Q.montar(Q.VENDAS_BASE, dicionario.tabelas(emp)) + filtro
        colunas = "*" if detalhado else Q.COLUNAS_VENDA_RESUMIDAS
        cond, p_out = ["1 = 1"], []
        if situacao:
            cond.append("X.SITUACAO = ?"); p_out.append(situacao)
        if not incluir_intercompany:
            cond.append("X.INTERCOMPANY = 'N'")
        sql = (f"SELECT TOP (?) {colunas} FROM ({base}\n) X WHERE {' AND '.join(cond)} "
               "ORDER BY X.EMISSAO DESC, X.PEDIDO, X.ITEM")
        linhas = banco.consultar(sql, [lim + 1] + p_in + p_out)
        return _lista(linhas, lim, periodo={"de": de, "ate": ate})
    args = {k: v for k, v in locals().items() if k != "fn"}
    return await _rodar("listar_pedidos_venda", args, fn)


async def resumo_carteira_vendas(
    empresa: str,
    data_de: str | None = None,
    data_ate: str | None = None,
    incluir_intercompany: bool = True,
) -> dict[str, Any]:
    """Resumo dos pedidos de venda por situação (pedidos, itens, valor e saldo em reais) e, para o que está
    em aberto, quebra por TES (separa locação, remessas e venda). Use para 'qual a carteira?',
    'quanto está bloqueado por crédito?', 'quanto está apto a faturar?'.

    Args:
        empresa: código da empresa.
        data_de / data_ate: período de emissão, AAAA-MM-DD (padrão: últimos 365 dias).
        incluir_intercompany: False para excluir vendas a empresas do grupo.
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        de, ate = _periodo(data_de, data_ate)
        filtro, p = Q.filtros_venda(data_de=de, data_ate=ate)
        base = Q.montar(Q.VENDAS_BASE, dicionario.tabelas(emp)) + filtro
        cond = "" if incluir_intercompany else " WHERE X.INTERCOMPANY = 'N'"
        por_situacao = banco.consultar(
            "SELECT X.SITUACAO, COUNT(DISTINCT X.FILIAL + X.PEDIDO) AS PEDIDOS, COUNT(*) AS ITENS, "
            "ROUND(SUM(X.VALOR_ITEM_REAIS), 2) AS VALOR_REAIS, ROUND(SUM(X.SALDO_VALOR_REAIS), 2) AS SALDO_REAIS "
            f"FROM ({base}\n) X{cond} GROUP BY X.SITUACAO ORDER BY SALDO_REAIS DESC", p)
        abertas = ",".join("?" for _ in Q.SITUACOES_VENDA_ABERTAS)
        cond2 = f" WHERE X.SITUACAO IN ({abertas})" + ("" if incluir_intercompany else " AND X.INTERCOMPANY = 'N'")
        por_tes = banco.consultar(
            "SELECT X.TES, X.DESC_TES, X.TES_GERA_DUPLICATA, COUNT(DISTINCT X.FILIAL + X.PEDIDO) AS PEDIDOS, "
            "COUNT(*) AS ITENS, ROUND(SUM(X.SALDO_VALOR_REAIS), 2) AS SALDO_REAIS "
            f"FROM ({base}\n) X{cond2} GROUP BY X.TES, X.DESC_TES, X.TES_GERA_DUPLICATA ORDER BY SALDO_REAIS DESC",
            p + list(Q.SITUACOES_VENDA_ABERTAS))
        return {"empresa": emp, "periodo": {"de": de, "ate": ate}, "total_linhas": len(por_situacao),
                "por_situacao": por_situacao, "em_aberto_por_tes": por_tes}
    args = {"empresa": empresa, "data_de": data_de, "data_ate": data_ate, "incluir_intercompany": incluir_intercompany}
    return await _rodar("resumo_carteira_vendas", args, fn)


# ==========================================================================
# COMPRAS
# ==========================================================================
async def pedido_compra(empresa: str, numero: str, filial: str | None = None) -> dict[str, Any]:
    """Situação completa de UM pedido de compra: itens, fornecedor, comprador, centro de custo, solicitação
    de origem, aprovação (aprovador pendente, reprovação), recebimento (notas de entrada), valores em reais
    e situação de cada item.

    Args:
        empresa: código da empresa (ex.: '07').
        numero: número do pedido de compra (ex.: '014869').
        filial: código da filial, se necessário.
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        num = Q.codigo(numero, 6)
        if not num:
            raise ValueError("Informe o número do pedido.")
        filtro, p = Q.filtros_compra(numero=num, filial=Q.codigo(filial, 2))
        sql = Q.montar(Q.COMPRAS_BASE, dicionario.tabelas(emp)) + filtro + "\nORDER BY C7.C7_FILIAL, C7.C7_ITEM"
        linhas = banco.consultar(sql, p, max_linhas=CONFIG.limite_linhas + 1)
        if not linhas:
            return {"total_linhas": 0, "mensagem": f"Pedido de compra {num} não encontrado na empresa {emp}."}
        return _lista(
            linhas, CONFIG.limite_linhas,
            resumo={
                "valor_total_reais": _soma(linhas, "VALOR_ITEM_REAIS"),
                "saldo_a_receber_reais": _soma(linhas, "SALDO_VALOR_REAIS"),
                "moedas": sorted({f"{l.get('DESC_MOEDA')} ({l.get('ORIGEM_TAXA')})" for l in linhas}),
                "situacoes": sorted({l["SITUACAO"] for l in linhas}),
                "aprovadores_pendentes": sorted({l["APROVADOR_PENDENTE"] for l in linhas if l.get("APROVADOR_PENDENTE")}),
            },
        )
    return await _rodar("pedido_compra", {"empresa": empresa, "numero": numero, "filial": filial}, fn)


async def listar_pedidos_compra(
    empresa: str,
    situacao: SituacaoCompra | None = None,
    somente_em_aberto: bool = False,
    fornecedor: str | None = None,
    comprador: str | None = None,
    aprovador: str | None = None,
    centro_custo: str | None = None,
    filial: str | None = None,
    data_de: str | None = None,
    data_ate: str | None = None,
    detalhado: bool = False,
    limite: int = 100,
) -> dict[str, Any]:
    """Lista itens de pedidos de compra com filtros. Uma linha por item.

    Args:
        empresa: código da empresa.
        situacao: ex.: 'Em aberto - atrasado', 'Aguardando aprovação', 'Reprovado'.
        somente_em_aberto: só itens com saldo a receber.
        fornecedor: código do fornecedor (use buscar_fornecedor para achar pelo nome).
        comprador: parte do nome do comprador (ex.: 'PEDRO').
        aprovador: parte do nome do aprovador pendente (ex.: 'Rigon').
        centro_custo: código do centro de custo.
        filial: código da filial.
        data_de / data_ate: período de emissão, AAAA-MM-DD (padrão: últimos 365 dias).
        detalhado: True traz todas as colunas.
        limite: máximo de linhas (padrão 100).
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        lim = _limite(limite)
        de, ate = _periodo(data_de, data_ate)
        filtro, p_in = Q.filtros_compra(fornecedor=Q.codigo(fornecedor, 6), centro_custo=Q.codigo(centro_custo, 1),
                                        filial=Q.codigo(filial, 2), data_de=de, data_ate=ate,
                                        somente_em_aberto=somente_em_aberto)
        base = Q.montar(Q.COMPRAS_BASE, dicionario.tabelas(emp)) + filtro
        colunas = "*" if detalhado else Q.COLUNAS_COMPRA_RESUMIDAS
        cond, p_out = ["1 = 1"], []
        if situacao:
            cond.append("X.SITUACAO = ?"); p_out.append(situacao)
        if comprador:
            cond.append("X.COMPRADOR LIKE ?"); p_out.append(Q.texto_busca(comprador))
        if aprovador:
            cond.append("X.APROVADOR_PENDENTE LIKE ?"); p_out.append(Q.texto_busca(aprovador))
        sql = (f"SELECT TOP (?) {colunas} FROM ({base}\n) X WHERE {' AND '.join(cond)} "
               "ORDER BY X.EMISSAO DESC, X.PEDIDO, X.ITEM")
        linhas = banco.consultar(sql, [lim + 1] + p_in + p_out)
        return _lista(linhas, lim, periodo={"de": de, "ate": ate})
    args = {k: v for k, v in locals().items() if k != "fn"}
    return await _rodar("listar_pedidos_compra", args, fn)


async def resumo_compras(empresa: str, data_de: str | None = None, data_ate: str | None = None) -> dict[str, Any]:
    """Resumo dos pedidos de compra por situação (pedidos, itens, valor e saldo em reais) e, para o que está
    em aberto, quebra por comprador. Use para 'quanto temos a receber?', 'quanto está atrasado?',
    'o que está parado em aprovação?'.

    Args:
        empresa: código da empresa.
        data_de / data_ate: período de emissão, AAAA-MM-DD (padrão: últimos 365 dias).
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        de, ate = _periodo(data_de, data_ate)
        filtro, p = Q.filtros_compra(data_de=de, data_ate=ate)
        base = Q.montar(Q.COMPRAS_BASE, dicionario.tabelas(emp)) + filtro
        por_situacao = banco.consultar(
            "SELECT X.SITUACAO, COUNT(DISTINCT X.FILIAL + X.PEDIDO) AS PEDIDOS, COUNT(*) AS ITENS, "
            "ROUND(SUM(X.VALOR_ITEM_REAIS), 2) AS VALOR_REAIS, ROUND(SUM(X.SALDO_VALOR_REAIS), 2) AS SALDO_REAIS "
            f"FROM ({base}\n) X GROUP BY X.SITUACAO ORDER BY SALDO_REAIS DESC", p)
        abertas = ",".join("?" for _ in Q.SITUACOES_COMPRA_ABERTAS)
        por_comprador = banco.consultar(
            "SELECT ISNULL(X.COMPRADOR, '(sem comprador)') AS COMPRADOR, COUNT(DISTINCT X.FILIAL + X.PEDIDO) AS PEDIDOS, "
            "COUNT(*) AS ITENS, ROUND(SUM(X.SALDO_VALOR_REAIS), 2) AS SALDO_REAIS "
            f"FROM ({base}\n) X WHERE X.SITUACAO IN ({abertas}) "
            "GROUP BY ISNULL(X.COMPRADOR, '(sem comprador)') ORDER BY SALDO_REAIS DESC",
            p + list(Q.SITUACOES_COMPRA_ABERTAS))
        return {"empresa": emp, "periodo": {"de": de, "ate": ate}, "total_linhas": len(por_situacao),
                "por_situacao": por_situacao, "em_aberto_por_comprador": por_comprador}
    return await _rodar("resumo_compras", {"empresa": empresa, "data_de": data_de, "data_ate": data_ate}, fn)


# ==========================================================================
# FINANCEIRO
# ==========================================================================
async def titulos_pedido_venda(empresa: str, numero: str) -> dict[str, Any]:
    """Títulos a receber (parcelas) gerados pelas notas fiscais de um pedido de venda: vencimento, valor,
    saldo, data de baixa e situação (Pago / Vencido / A vencer). Use para 'o pedido X já foi pago?'.

    Args:
        empresa: código da empresa.
        numero: número do pedido de venda.
    """
    def fn():
        emp = dicionario.validar_empresa(empresa)
        num = Q.codigo(numero, 6)
        if not num:
            raise ValueError("Informe o número do pedido.")
        sql = Q.montar(Q.TITULOS_PEDIDO, dicionario.tabelas(emp)) + "\nORDER BY 5, 6"
        linhas = banco.consultar(sql, [num], max_linhas=CONFIG.limite_linhas + 1)
        if not linhas:
            return {"total_linhas": 0,
                    "mensagem": f"Nenhum título encontrado para o pedido {num} na empresa {emp} (pode não ter sido faturado)."}
        return _lista(linhas, CONFIG.limite_linhas, resumo={
            "valor_total": _soma(linhas, "VALOR"), "saldo_em_aberto": _soma(linhas, "SALDO"),
            "situacoes": sorted({l["SITUACAO_TITULO"] for l in linhas})})
    return await _rodar("titulos_pedido_venda", {"empresa": empresa, "numero": numero}, fn)


# ==========================================================================
# CADASTROS
# ==========================================================================
def _buscar(sql_modelo: str, empresa: str, texto: str, limite: int):
    emp = dicionario.validar_empresa(empresa)
    lim = min(_limite(limite), 50)
    padrao = Q.texto_busca(texto)
    doc = "".join(ch for ch in texto if ch.isdigit())
    padrao_doc = f"%{doc}%" if len(doc) >= 5 else "-"
    cod = texto.strip().upper()[:6]
    linhas = banco.consultar(Q.montar(sql_modelo, dicionario.tabelas(emp)), [lim + 1, padrao, padrao, padrao_doc, cod])
    return _lista(linhas, lim)


async def buscar_cliente(empresa: str, texto: str, limite: int = 20) -> dict[str, Any]:
    """Procura clientes por parte do nome, nome fantasia, CNPJ/CPF ou código. Devolve código e loja para
    usar nas outras ferramentas. (O cadastro de clientes é compartilhado entre as empresas do grupo.)"""
    return await _rodar("buscar_cliente", {"empresa": empresa, "texto": texto},
                        lambda: _buscar(Q.BUSCAR_CLIENTE, empresa, texto, limite))


async def buscar_fornecedor(empresa: str, texto: str, limite: int = 20) -> dict[str, Any]:
    """Procura fornecedores por parte do nome, nome fantasia, CNPJ ou código. Devolve código e loja para
    usar nas outras ferramentas."""
    return await _rodar("buscar_fornecedor", {"empresa": empresa, "texto": texto},
                        lambda: _buscar(Q.BUSCAR_FORNECEDOR, empresa, texto, limite))


# --------------------------------------------------------------------------
# Registro das ferramentas por setor (MCP_SETORES no .env)
# --------------------------------------------------------------------------
SETORES = {
    "geral": [listar_empresas, diagnostico],
    "vendas": [pedido_venda, listar_pedidos_venda, resumo_carteira_vendas],
    "compras": [pedido_compra, listar_pedidos_compra, resumo_compras],
    "financeiro": [titulos_pedido_venda],
    "cadastros": [buscar_cliente, buscar_fornecedor],
}

# Tela interativa (MCP App): o Claude desktop renderiza tela_consulta.html, e a tela chama as ferramentas acima.
URI_TELA = "ui://protheus/consulta.html"
apps = Apps()
apps.tool(resource_uri=URI_TELA, annotations=SO_LEITURA)(abrir_tela_consulta)
apps.add_html_resource(
    URI_TELA,
    (PASTA / "tela_consulta.html").read_text(encoding="utf-8"),
    name="tela_consulta_protheus",
    title="Consulta Protheus",
    description="Tela de consulta de pedidos, títulos e cadastros do Protheus",
    permissions=ResourcePermissions(clipboard_write={}),
    prefers_border=True,
)

mcp = MCPServer(name="protheus-alltech", title="Protheus Alltech (consulta)", instructions=INSTRUCOES,
                version="0.2.0", extensions=[apps])

for _setor, _ferramentas in SETORES.items():
    if _setor == "geral" or _setor in CONFIG.setores:
        for _f in _ferramentas:
            mcp.tool(annotations=SO_LEITURA)(_f)


# --------------------------------------------------------------------------
# Modo HTTP: autenticação por token (Authorization: Bearer <MCP_TOKEN>)
# --------------------------------------------------------------------------
class AutenticacaoToken:
    """Middleware ASGI: exige o token em todas as rotas, exceto /saude."""

    def __init__(self, app, token: str):
        self.app = app
        self.esperado = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope.get("path") == "/saude":
            return await self._responder(send, 200, {"status": "ok", "ambiente": CONFIG.ambiente})
        recebido = dict(scope.get("headers") or []).get(b"authorization", b"")
        if not (self.esperado and hmac.compare_digest(recebido, self.esperado)):
            cliente = (scope.get("client") or ("?",))[0]
            log.warning("HTTP 401 de %s em %s", cliente, scope.get("path"))
            return await self._responder(send, 401, {"erro": "não autorizado"})
        return await self.app(scope, receive, send)

    @staticmethod
    async def _responder(send, status: int, corpo: dict):
        dados = json.dumps(corpo).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(dados)).encode())]})
        await send({"type": "http.response.body", "body": dados})


def app_http():
    from mcp.server.transport_security import TransportSecuritySettings

    host = CONFIG.http_host
    local = host in ("127.0.0.1", "localhost", "::1")
    if not local and len(CONFIG.http_token) < 24:
        raise SystemExit("Para escutar fora do localhost, defina MCP_TOKEN com pelo menos 24 caracteres no .env.")
    seguranca = None
    if CONFIG.http_hosts_permitidos:
        # Também vale em 127.0.0.1: pelo túnel SSH da ponte, as requisições chegam com Host "ponte:8765".
        seguranca = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(CONFIG.http_hosts_permitidos),
            allowed_origins=[f"https://{h}" for h in CONFIG.http_hosts_permitidos]
            + [f"http://{h}" for h in CONFIG.http_hosts_permitidos],
        )
    elif not local:
        seguranca = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    app = mcp.streamable_http_app(host=host, stateless_http=True, transport_security=seguranca)
    if CONFIG.http_token:
        app = AutenticacaoToken(app, CONFIG.http_token)
    elif not local:
        raise SystemExit("MCP_TOKEN obrigatório fora do localhost.")
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor MCP Protheus Alltech (somente leitura)")
    parser.add_argument("--http", action="store_true", help="roda em HTTP (padrão: stdio local)")
    parser.add_argument("--listar", action="store_true", help="lista as ferramentas habilitadas e sai")
    a = parser.parse_args()

    if a.listar:
        ferramentas = asyncio.run(mcp.list_tools())
        for t in ferramentas:
            print(f"- {t.name}")
        return

    if a.http:
        import uvicorn
        log.info("Iniciando HTTP em http://%s:%s/mcp (ambiente %s, setores %s)",
                 CONFIG.http_host, CONFIG.http_porta, CONFIG.ambiente, ",".join(CONFIG.setores))
        uvicorn.run(app_http(), host=CONFIG.http_host, port=CONFIG.http_porta, log_level="warning")
    else:
        log.info("Iniciando stdio (ambiente %s, setores %s)", CONFIG.ambiente, ",".join(CONFIG.setores))
        mcp.run("stdio")


if __name__ == "__main__":
    main()
