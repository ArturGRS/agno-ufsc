"""Consultas SQL validadas na base Protheus da Alltech (SQL Server, nível de compatibilidade 100).

Os nomes de tabela entram como {SC5}, {SA1}... e são preenchidos pelo mapa do SX2
(dicionario.tabelas). Valores vindos do usuário SEMPRE entram como parâmetro (?).
Nada de TRY_CONVERT, IIF, CONCAT, STRING_AGG ou FORMAT (o banco roda em nível 100).
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from config import CONFIG

# --------------------------------------------------------------------------
# Situações (iguais às validadas nos blocos B e C)
# --------------------------------------------------------------------------
SITUACOES_VENDA = (
    "Em aberto - não liberado",
    "Liberado - apto a faturar",
    "Bloqueado por crédito",
    "Bloqueado por estoque",
    "Faturado parcial",
    "Faturado",
    "Eliminado por resíduo",
)
SITUACOES_VENDA_ABERTAS = SITUACOES_VENDA[:5]

SITUACOES_COMPRA = (
    "Em aberto",
    "Em aberto - atrasado",
    "Aguardando aprovação",
    "Reprovado",
    "Bloqueado - sem aprovador pendente",
    "Recebido parcial",
    "Recebido",
    "Recebido a maior",
    "Eliminado por resíduo",
)
SITUACOES_COMPRA_ABERTAS = SITUACOES_COMPRA[:6]


# --------------------------------------------------------------------------
# Utilitários
# --------------------------------------------------------------------------
def data_protheus(valor: str | None, padrao: _dt.date | None = None) -> str | None:
    """Converte 'AAAA-MM-DD' (ou 'AAAAMMDD', 'DD/MM/AAAA') para 'AAAAMMDD'."""
    if not valor:
        return padrao.strftime("%Y%m%d") if padrao else None
    v = valor.strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y"):
        try:
            return _dt.datetime.strptime(v, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    raise ValueError(f"Data inválida: '{valor}'. Use AAAA-MM-DD.")


def codigo(valor: str | None, tamanho: int) -> str | None:
    """Normaliza códigos do Protheus (pedido, cliente...) com zeros à esquerda."""
    if valor is None or str(valor).strip() == "":
        return None
    v = str(valor).strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}", v):
        raise ValueError(f"Código inválido: '{valor}'.")
    return v.zfill(tamanho) if v.isdigit() else v


def texto_busca(valor: str) -> str:
    """Escapa curingas do LIKE e devolve '%texto%'."""
    v = (valor or "").strip()
    if len(v) < 3:
        raise ValueError("Informe pelo menos 3 caracteres para a busca.")
    v = v.replace("[", "[[]").replace("%", "[%]").replace("_", "[_]")
    return f"%{v}%"


def _raizes_sql() -> str:
    raizes = [r for r in CONFIG.raizes_grupo if re.fullmatch(r"[0-9]{8}", r)]
    return ",".join(f"'{r}'" for r in raizes) or "''"


def montar(sql: str, tab: dict[str, str]) -> str:
    return sql.format(RAIZES=_raizes_sql(), **tab)


# --------------------------------------------------------------------------
# PEDIDOS DE VENDA — uma linha por item (bloco B validado)
# --------------------------------------------------------------------------
VENDAS_BASE = """
SELECT
    '{EMP}'                                      AS EMPRESA,
    RTRIM(C5.C5_FILIAL)                          AS FILIAL,
    C5.C5_NUM                                    AS PEDIDO,
    C6.C6_ITEM                                   AS ITEM,
    C5.C5_TIPO                                   AS TIPO_PEDIDO,
    CASE C5.C5_TIPO WHEN 'N' THEN 'Normal' WHEN 'D' THEN 'Devolução de compra'
                    WHEN 'B' THEN 'Beneficiamento' WHEN 'C' THEN 'Complemento de preço'
                    WHEN 'I' THEN 'Complemento de ICMS' WHEN 'P' THEN 'Complemento de IPI'
                    ELSE C5.C5_TIPO END          AS DESC_TIPO,
    CASE WHEN ISDATE(C5.C5_EMISSAO) = 1 THEN CONVERT(date, C5.C5_EMISSAO) END AS EMISSAO,
    C5.C5_CLIENTE                                AS CLIENTE,
    C5.C5_LOJACLI                                AS LOJA,
    RTRIM(CASE WHEN C5.C5_TIPO IN ('D','B') THEN A2.A2_NOME ELSE A1.A1_NOME END) AS NOME_CLIENTE,
    RTRIM(CASE WHEN C5.C5_TIPO IN ('D','B') THEN A2.A2_CGC  ELSE A1.A1_CGC  END) AS CNPJ_CPF,
    RTRIM(CASE WHEN C5.C5_TIPO IN ('D','B') THEN A2.A2_MUN  ELSE A1.A1_MUN  END) AS MUNICIPIO,
    CASE WHEN C5.C5_TIPO IN ('D','B') THEN A2.A2_EST ELSE A1.A1_EST END          AS UF,
    CASE WHEN LEFT(CASE WHEN C5.C5_TIPO IN ('D','B') THEN A2.A2_CGC ELSE A1.A1_CGC END, 8)
              IN ({RAIZES}) THEN 'S' ELSE 'N' END AS INTERCOMPANY,
    RTRIM(C5.C5_VEND1)                           AS VENDEDOR,
    RTRIM(A3.A3_NOME)                            AS NOME_VENDEDOR,
    RTRIM(C5.C5_CONDPAG)                         AS COND_PAGTO,
    RTRIM(E4.E4_DESCRI)                          AS DESC_COND_PAGTO,
    RTRIM(C5.C5_TRANSP)                          AS TRANSPORTADORA,
    RTRIM(A4.A4_NOME)                            AS NOME_TRANSPORTADORA,
    C5.C5_TPFRETE                                AS TIPO_FRETE,
    C5.C5_FRETE                                  AS FRETE,
    C5.C5_MOEDA                                  AS MOEDA,
    RTRIM(MOE.X6_CONTEUD)                        AS DESC_MOEDA,
    T.TX                                         AS TAXA_MOEDA,
    T.ORIGEM                                     AS ORIGEM_TAXA,
    LTRIM(RTRIM(C6.C6_PRODUTO))                  AS PRODUTO,
    LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(C6.C6_DESCRI, CHAR(9), ' '), CHAR(13), ' '), CHAR(10), ' '))) AS DESCRICAO,
    B1.B1_TIPO                                   AS TIPO_PRODUTO,
    RTRIM(B1.B1_GRUPO)                           AS GRUPO,
    RTRIM(B1.B1_POSIPI)                          AS NCM,
    C6.C6_UM                                     AS UM,
    C6.C6_LOCAL                                  AS ARMAZEM,
    C6.C6_TES                                    AS TES,
    RTRIM(F4.F4_TEXTO)                           AS DESC_TES,
    F4.F4_DUPLIC                                 AS TES_GERA_DUPLICATA,
    F4.F4_ESTOQUE                                AS TES_MOVIMENTA_ESTOQUE,
    RTRIM(C6.C6_CF)                              AS CFOP,
    RTRIM(C6.C6_PEDCLI)                          AS PEDIDO_DO_CLIENTE,
    C6.C6_QTDVEN                                 AS QTD_VENDIDA,
    C6.C6_PRCVEN                                 AS PRECO_UNIT,
    C6.C6_VALDESC                                AS DESCONTO,
    C6.C6_VALOR                                  AS VALOR_ITEM,
    C6.C6_VALOR * T.TX                           AS VALOR_ITEM_REAIS,
    CASE WHEN ISDATE(C6.C6_ENTREG) = 1 THEN CONVERT(date, C6.C6_ENTREG) END AS ENTREGA,
    ISNULL(LIB.QTD_LIBERADA, 0)                  AS QTD_LIBERADA,
    LIB.BLOQ_CREDITO                             AS COD_BLOQ_CREDITO,
    LIB.BLOQ_ESTOQUE                             AS COD_BLOQ_ESTOQUE,
    C6.C6_QTDENT                                 AS QTD_FATURADA,
    CASE WHEN C6.C6_QTDVEN > C6.C6_QTDENT AND C6.C6_BLQ <> 'R'
         THEN C6.C6_QTDVEN - C6.C6_QTDENT ELSE 0 END                         AS SALDO_QTD,
    CASE WHEN C6.C6_QTDVEN > C6.C6_QTDENT AND C6.C6_BLQ <> 'R'
         THEN (C6.C6_QTDVEN - C6.C6_QTDENT) * C6.C6_PRCVEN * T.TX ELSE 0 END AS SALDO_VALOR_REAIS,
    ISNULL(FAT.QTD_NFS, 0)                       AS QTD_NOTAS,
    RTRIM(FAT.ULTIMA_NF)                         AS ULTIMA_NF,
    RTRIM(FAT.SERIE_NF)                          AS SERIE_NF,
    CASE WHEN ISDATE(FAT.DT_ULTIMA_NF) = 1 THEN CONVERT(date, FAT.DT_ULTIMA_NF) END AS DATA_ULTIMA_NF,
    ISNULL(FAT.VALOR_FATURADO, 0)                AS VALOR_FATURADO,
    CASE WHEN C6.C6_BLQ = 'R'                    THEN 'Eliminado por resíduo'
         WHEN C6.C6_QTDENT >= C6.C6_QTDVEN       THEN 'Faturado'
         WHEN LIB.BLOQ_CREDITO IS NOT NULL       THEN 'Bloqueado por crédito'
         WHEN LIB.BLOQ_ESTOQUE IS NOT NULL       THEN 'Bloqueado por estoque'
         WHEN ISNULL(LIB.QTD_LIBERADA, 0) > 0    THEN 'Liberado - apto a faturar'
         WHEN C6.C6_QTDENT > 0                   THEN 'Faturado parcial'
         ELSE 'Em aberto - não liberado' END     AS SITUACAO
FROM {SC5} C5
JOIN {SC6} C6 ON C6.C6_FILIAL = C5.C5_FILIAL AND C6.C6_NUM = C5.C5_NUM AND C6.D_E_L_E_T_ = ' '
LEFT JOIN {SA1} A1 ON C5.C5_TIPO NOT IN ('D','B') AND A1.A1_FILIAL IN (C5.C5_FILIAL, ' ')
                  AND A1.A1_COD = C5.C5_CLIENTE AND A1.A1_LOJA = C5.C5_LOJACLI AND A1.D_E_L_E_T_ = ' '
LEFT JOIN {SA2} A2 ON C5.C5_TIPO IN ('D','B') AND A2.A2_FILIAL IN (C5.C5_FILIAL, ' ')
                  AND A2.A2_COD = C5.C5_CLIENTE AND A2.A2_LOJA = C5.C5_LOJACLI AND A2.D_E_L_E_T_ = ' '
LEFT JOIN {SB1} B1 ON B1.B1_FILIAL IN (C6.C6_FILIAL, ' ') AND B1.B1_COD = C6.C6_PRODUTO AND B1.D_E_L_E_T_ = ' '
LEFT JOIN {SE4} E4 ON E4.E4_FILIAL IN (C5.C5_FILIAL, ' ') AND E4.E4_CODIGO = C5.C5_CONDPAG AND E4.D_E_L_E_T_ = ' '
LEFT JOIN {SA3} A3 ON A3.A3_FILIAL IN (C5.C5_FILIAL, ' ') AND A3.A3_COD = C5.C5_VEND1 AND A3.D_E_L_E_T_ = ' '
LEFT JOIN {SF4} F4 ON F4.F4_FILIAL IN (C6.C6_FILIAL, ' ') AND F4.F4_CODIGO = C6.C6_TES AND F4.D_E_L_E_T_ = ' '
LEFT JOIN {SA4} A4 ON A4.A4_FILIAL IN (C5.C5_FILIAL, ' ') AND A4.A4_COD = C5.C5_TRANSP AND A4.D_E_L_E_T_ = ' '
OUTER APPLY (
    SELECT TOP 1 X6.X6_CONTEUD FROM {SX6} X6
    WHERE X6.X6_VAR = 'MV_MOEDA' + CAST(C5.C5_MOEDA AS varchar(2)) AND X6.D_E_L_E_T_ = ' '
    ORDER BY X6.X6_FIL
) MOE
OUTER APPLY (
    SELECT SUM(C9.C9_QTDLIB) AS QTD_LIBERADA,
           MAX(CASE WHEN C9.C9_BLCRED NOT IN (' ', '10') THEN C9.C9_BLCRED END) AS BLOQ_CREDITO,
           MAX(CASE WHEN C9.C9_BLEST  NOT IN (' ', '10') THEN C9.C9_BLEST  END) AS BLOQ_ESTOQUE
    FROM {SC9} C9
    WHERE C9.C9_FILIAL = C6.C6_FILIAL AND C9.C9_PEDIDO = C6.C6_NUM AND C9.C9_ITEM = C6.C6_ITEM
      AND C9.C9_NFISCAL = ' ' AND C9.D_E_L_E_T_ = ' '
) LIB
OUTER APPLY (
    SELECT COUNT(DISTINCT D2.D2_DOC) AS QTD_NFS, MAX(D2.D2_DOC) AS ULTIMA_NF,
           MAX(D2.D2_SERIE) AS SERIE_NF, MAX(D2.D2_EMISSAO) AS DT_ULTIMA_NF,
           SUM(D2.D2_TOTAL) AS VALOR_FATURADO
    FROM {SD2} D2
    WHERE D2.D2_FILIAL = C6.C6_FILIAL AND D2.D2_PEDIDO = C6.C6_NUM AND D2.D2_ITEMPV = C6.C6_ITEM
      AND D2.D_E_L_E_T_ = ' '
) FAT
OUTER APPLY (
    SELECT TOP 1 CASE C5.C5_MOEDA WHEN 2 THEN M2.M2_MOEDA2 WHEN 3 THEN M2.M2_MOEDA3
                                  WHEN 4 THEN M2.M2_MOEDA4 WHEN 5 THEN M2.M2_MOEDA5 END AS TAXA
    FROM {SM2} M2
    WHERE M2.M2_DATA <= C5.C5_EMISSAO AND M2.D_E_L_E_T_ = ' '
      AND CASE C5.C5_MOEDA WHEN 2 THEN M2.M2_MOEDA2 WHEN 3 THEN M2.M2_MOEDA3
                           WHEN 4 THEN M2.M2_MOEDA4 WHEN 5 THEN M2.M2_MOEDA5 END > 0
    ORDER BY M2.M2_DATA DESC
) COT
CROSS APPLY (
    SELECT CASE WHEN C5.C5_MOEDA = 1 THEN 1 WHEN C5.C5_TXMOEDA > 0 THEN C5.C5_TXMOEDA ELSE COT.TAXA END AS TX,
           CASE WHEN C5.C5_MOEDA = 1 THEN 'Real' WHEN C5.C5_TXMOEDA > 0 THEN 'Taxa do pedido'
                WHEN COT.TAXA > 0 THEN 'Cotação do dia (SM2)' ELSE 'Sem taxa' END AS ORIGEM
) T
WHERE C5.D_E_L_E_T_ = ' '
"""

COLUNAS_VENDA_RESUMIDAS = (
    "FILIAL, PEDIDO, ITEM, EMISSAO, CLIENTE, NOME_CLIENTE, NOME_VENDEDOR, PRODUTO, DESCRICAO, "
    "DESC_TES, QTD_VENDIDA, QTD_FATURADA, SALDO_QTD, VALOR_ITEM_REAIS, SALDO_VALOR_REAIS, "
    "ENTREGA, ULTIMA_NF, INTERCOMPANY, SITUACAO"
)


def filtros_venda(numero=None, cliente=None, vendedor=None, filial=None, data_de=None, data_ate=None,
                  somente_em_aberto=False) -> tuple[str, list[Any]]:
    cond, p = [], []
    if numero:
        cond.append("C5.C5_NUM = ?"); p.append(numero)
    if cliente:
        cond.append("C5.C5_CLIENTE = ?"); p.append(cliente)
    if vendedor:
        cond.append("C5.C5_VEND1 = ?"); p.append(vendedor)
    if filial:
        cond.append("C5.C5_FILIAL = ?"); p.append(filial)
    if data_de:
        cond.append("C5.C5_EMISSAO >= ?"); p.append(data_de)
    if data_ate:
        cond.append("C5.C5_EMISSAO <= ?"); p.append(data_ate)
    if somente_em_aberto:
        cond.append("C6.C6_QTDVEN > C6.C6_QTDENT AND C6.C6_BLQ <> 'R'")
    return "".join(f"\n  AND {c}" for c in cond), p


# --------------------------------------------------------------------------
# PEDIDOS DE COMPRA — uma linha por item (bloco C validado)
# --------------------------------------------------------------------------
COMPRAS_BASE = """
SELECT
    '{EMP}'                                      AS EMPRESA,
    RTRIM(C7.C7_FILIAL)                          AS FILIAL,
    C7.C7_NUM                                    AS PEDIDO,
    C7.C7_ITEM                                   AS ITEM,
    CASE WHEN ISDATE(C7.C7_EMISSAO) = 1 THEN CONVERT(date, C7.C7_EMISSAO) END AS EMISSAO,
    C7.C7_FORNECE                                AS FORNECEDOR,
    C7.C7_LOJA                                   AS LOJA,
    RTRIM(A2.A2_NOME)                            AS NOME_FORNECEDOR,
    RTRIM(A2.A2_CGC)                             AS CNPJ_CPF,
    RTRIM(A2.A2_MUN)                             AS MUNICIPIO,
    A2.A2_EST                                    AS UF,
    RTRIM(C7.C7_USER)                            AS COD_USUARIO_COMPRADOR,
    RTRIM(COMP.Y1_NOME)                          AS COMPRADOR,
    RTRIM(C7.C7_COND)                            AS COND_PAGTO,
    RTRIM(E4.E4_DESCRI)                          AS DESC_COND_PAGTO,
    C7.C7_MOEDA                                  AS MOEDA,
    RTRIM(MOE.X6_CONTEUD)                        AS DESC_MOEDA,
    T.TX                                         AS TAXA_MOEDA,
    T.ORIGEM                                     AS ORIGEM_TAXA,
    LTRIM(RTRIM(C7.C7_PRODUTO))                  AS PRODUTO,
    LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(C7.C7_DESCRI, CHAR(9), ' '), CHAR(13), ' '), CHAR(10), ' '))) AS DESCRICAO,
    B1.B1_TIPO                                   AS TIPO_PRODUTO,
    RTRIM(B1.B1_GRUPO)                           AS GRUPO,
    C7.C7_UM                                     AS UM,
    C7.C7_LOCAL                                  AS ARMAZEM,
    RTRIM(C7.C7_CC)                              AS CENTRO_CUSTO,
    RTRIM(CTT.CTT_DESC01)                        AS DESC_CENTRO_CUSTO,
    RTRIM(C7.C7_CONTA)                           AS CONTA_CONTABIL,
    C7.C7_QUANT                                  AS QTD_PEDIDA,
    C7.C7_PRECO                                  AS PRECO_UNIT,
    C7.C7_VLDESC                                 AS DESCONTO,
    C7.C7_VALIPI                                 AS IPI,
    C7.C7_TOTAL                                  AS VALOR_ITEM,
    C7.C7_TOTAL * T.TX                           AS VALOR_ITEM_REAIS,
    CASE WHEN ISDATE(C7.C7_DATPRF) = 1 THEN CONVERT(date, C7.C7_DATPRF) END AS ENTREGA_PREVISTA,
    RTRIM(C7.C7_NUMSC)                           AS SOLICITACAO,
    RTRIM(SC.C1_SOLICIT)                         AS SOLICITANTE,
    CASE WHEN ISDATE(SC.C1_EMISSAO) = 1 THEN CONVERT(date, SC.C1_EMISSAO) END AS DATA_SOLICITACAO,
    C7.C7_CONAPRO                                AS STATUS_APROVACAO,
    CASE WHEN C7.C7_CONAPRO = 'B' THEN RTRIM(APR.CR_APROV) END AS COD_APROVADOR_PENDENTE,
    CASE WHEN C7.C7_CONAPRO = 'B' THEN RTRIM(APR.AK_NOME)  END AS APROVADOR_PENDENTE,
    CASE WHEN C7.C7_CONAPRO = 'B' THEN APR.CR_NIVEL        END AS NIVEL_PENDENTE,
    CASE WHEN ISDATE(LIBR.DT_LIBERACAO) = 1 THEN CONVERT(date, LIBR.DT_LIBERACAO) END AS DATA_ULTIMA_APROVACAO,
    C7.C7_QUJE                                   AS QTD_RECEBIDA,
    CASE WHEN C7.C7_QUANT > C7.C7_QUJE AND C7.C7_RESIDUO = ' '
         THEN C7.C7_QUANT - C7.C7_QUJE ELSE 0 END                                   AS SALDO_QTD,
    CASE WHEN C7.C7_QUANT > C7.C7_QUJE AND C7.C7_RESIDUO = ' '
         THEN (C7.C7_QUANT - C7.C7_QUJE) * C7.C7_PRECO * T.TX ELSE 0 END            AS SALDO_VALOR_REAIS,
    ISNULL(REC.QTD_NFS, 0)                       AS QTD_NOTAS_ENTRADA,
    RTRIM(REC.ULTIMA_NF)                         AS ULTIMA_NF_ENTRADA,
    CASE WHEN ISDATE(REC.DT_ULTIMA_NF) = 1 THEN CONVERT(date, REC.DT_ULTIMA_NF) END AS DATA_ULTIMO_RECEBIMENTO,
    CASE WHEN C7.C7_RESIDUO <> ' '               THEN 'Eliminado por resíduo'
         WHEN C7.C7_QUJE >  C7.C7_QUANT          THEN 'Recebido a maior'
         WHEN C7.C7_QUJE >= C7.C7_QUANT          THEN 'Recebido'
         WHEN C7.C7_CONAPRO = 'B' AND ISNULL(REJ.QTD, 0) > 0 THEN 'Reprovado'
         WHEN C7.C7_CONAPRO = 'B' AND APR.CR_APROV IS NULL   THEN 'Bloqueado - sem aprovador pendente'
         WHEN C7.C7_CONAPRO = 'B'                THEN 'Aguardando aprovação'
         WHEN C7.C7_QUJE > 0                     THEN 'Recebido parcial'
         WHEN C7.C7_DATPRF < CONVERT(char(8), GETDATE(), 112) THEN 'Em aberto - atrasado'
         ELSE 'Em aberto' END                    AS SITUACAO
FROM {SC7} C7
LEFT JOIN {SA2} A2  ON A2.A2_FILIAL IN (C7.C7_FILIAL, ' ') AND A2.A2_COD = C7.C7_FORNECE
                   AND A2.A2_LOJA = C7.C7_LOJA AND A2.D_E_L_E_T_ = ' '
LEFT JOIN {CTT} CTT ON CTT.CTT_FILIAL IN (C7.C7_FILIAL, ' ') AND CTT.CTT_CUSTO = C7.C7_CC AND CTT.D_E_L_E_T_ = ' '
LEFT JOIN {SB1} B1  ON B1.B1_FILIAL IN (C7.C7_FILIAL, ' ') AND B1.B1_COD = C7.C7_PRODUTO AND B1.D_E_L_E_T_ = ' '
LEFT JOIN {SE4} E4  ON E4.E4_FILIAL IN (C7.C7_FILIAL, ' ') AND E4.E4_CODIGO = C7.C7_COND AND E4.D_E_L_E_T_ = ' '
OUTER APPLY (
    SELECT TOP 1 Y1.Y1_NOME FROM {SY1} Y1
    WHERE Y1.Y1_FILIAL IN (C7.C7_FILIAL, ' ') AND Y1.Y1_USER = C7.C7_USER AND Y1.D_E_L_E_T_ = ' '
) COMP
OUTER APPLY (
    SELECT TOP 1 C1.C1_SOLICIT, C1.C1_EMISSAO FROM {SC1} C1
    WHERE C1.C1_FILIAL = C7.C7_FILIAL AND C1.C1_NUM = C7.C7_NUMSC AND C1.C1_ITEM = C7.C7_ITEMSC
      AND C7.C7_NUMSC <> ' ' AND C1.D_E_L_E_T_ = ' '
) SC
OUTER APPLY (
    SELECT TOP 1 CR.CR_APROV, CR.CR_NIVEL, AK.AK_NOME
    FROM {SCR} CR
    LEFT JOIN {SAK} AK ON AK.AK_FILIAL IN (CR.CR_FILIAL, ' ') AND AK.AK_COD = CR.CR_APROV AND AK.D_E_L_E_T_ = ' '
    WHERE CR.CR_FILIAL = C7.C7_FILIAL AND CR.CR_TIPO IN ('PC', 'IP') AND CR.CR_NUM = C7.C7_NUM
      AND CR.CR_STATUS = '02' AND CR.D_E_L_E_T_ = ' '
    ORDER BY CR.CR_NIVEL
) APR
OUTER APPLY (
    SELECT COUNT(*) AS QTD FROM {SCR} CR
    WHERE CR.CR_FILIAL = C7.C7_FILIAL AND CR.CR_TIPO IN ('PC', 'IP') AND CR.CR_NUM = C7.C7_NUM
      AND CR.CR_STATUS = '04' AND CR.D_E_L_E_T_ = ' '
) REJ
OUTER APPLY (
    SELECT TOP 1 X6.X6_CONTEUD FROM {SX6} X6
    WHERE X6.X6_VAR = 'MV_MOEDA' + CAST(C7.C7_MOEDA AS varchar(2)) AND X6.D_E_L_E_T_ = ' '
    ORDER BY X6.X6_FIL
) MOE
OUTER APPLY (
    SELECT MAX(CR.CR_DATALIB) AS DT_LIBERACAO FROM {SCR} CR
    WHERE CR.CR_FILIAL = C7.C7_FILIAL AND CR.CR_TIPO IN ('PC', 'IP') AND CR.CR_NUM = C7.C7_NUM
      AND CR.CR_STATUS = '03' AND CR.D_E_L_E_T_ = ' '
) LIBR
OUTER APPLY (
    SELECT COUNT(DISTINCT D1.D1_DOC) AS QTD_NFS, MAX(D1.D1_DOC) AS ULTIMA_NF, MAX(D1.D1_DTDIGIT) AS DT_ULTIMA_NF
    FROM {SD1} D1
    WHERE D1.D1_FILIAL = C7.C7_FILIAL AND D1.D1_PEDIDO = C7.C7_NUM AND D1.D1_ITEMPC = C7.C7_ITEM
      AND D1.D_E_L_E_T_ = ' '
) REC
OUTER APPLY (
    SELECT TOP 1 CASE C7.C7_MOEDA WHEN 2 THEN M2.M2_MOEDA2 WHEN 3 THEN M2.M2_MOEDA3
                                  WHEN 4 THEN M2.M2_MOEDA4 WHEN 5 THEN M2.M2_MOEDA5 END AS TAXA
    FROM {SM2} M2
    WHERE M2.M2_DATA <= C7.C7_EMISSAO AND M2.D_E_L_E_T_ = ' '
      AND CASE C7.C7_MOEDA WHEN 2 THEN M2.M2_MOEDA2 WHEN 3 THEN M2.M2_MOEDA3
                           WHEN 4 THEN M2.M2_MOEDA4 WHEN 5 THEN M2.M2_MOEDA5 END > 0
    ORDER BY M2.M2_DATA DESC
) COT
CROSS APPLY (
    SELECT CASE WHEN C7.C7_MOEDA = 1 THEN 1 WHEN C7.C7_TXMOEDA > 0 THEN C7.C7_TXMOEDA ELSE COT.TAXA END AS TX,
           CASE WHEN C7.C7_MOEDA = 1 THEN 'Real' WHEN C7.C7_TXMOEDA > 0 THEN 'Taxa do pedido'
                WHEN COT.TAXA > 0 THEN 'Cotação do dia (SM2)' ELSE 'Sem taxa' END AS ORIGEM
) T
WHERE C7.D_E_L_E_T_ = ' '
"""

COLUNAS_COMPRA_RESUMIDAS = (
    "FILIAL, PEDIDO, ITEM, EMISSAO, FORNECEDOR, NOME_FORNECEDOR, COMPRADOR, DESCRICAO, DESC_CENTRO_CUSTO, "
    "QTD_PEDIDA, QTD_RECEBIDA, DESC_MOEDA, VALOR_ITEM_REAIS, SALDO_VALOR_REAIS, ENTREGA_PREVISTA, "
    "APROVADOR_PENDENTE, SITUACAO"
)


def filtros_compra(numero=None, fornecedor=None, centro_custo=None, filial=None, data_de=None,
                   data_ate=None, somente_em_aberto=False) -> tuple[str, list[Any]]:
    cond, p = [], []
    if numero:
        cond.append("C7.C7_NUM = ?"); p.append(numero)
    if fornecedor:
        cond.append("C7.C7_FORNECE = ?"); p.append(fornecedor)
    if centro_custo:
        cond.append("C7.C7_CC = ?"); p.append(centro_custo)
    if filial:
        cond.append("C7.C7_FILIAL = ?"); p.append(filial)
    if data_de:
        cond.append("C7.C7_EMISSAO >= ?"); p.append(data_de)
    if data_ate:
        cond.append("C7.C7_EMISSAO <= ?"); p.append(data_ate)
    if somente_em_aberto:
        cond.append("C7.C7_QUANT > C7.C7_QUJE AND C7.C7_RESIDUO = ' '")
    return "".join(f"\n  AND {c}" for c in cond), p


# --------------------------------------------------------------------------
# TÍTULOS A RECEBER de um pedido de venda (bloco D validado)
# --------------------------------------------------------------------------
TITULOS_PEDIDO = """
SELECT DISTINCT
    D2.D2_PEDIDO                                 AS PEDIDO,
    RTRIM(F2.F2_DOC)                             AS NOTA_FISCAL,
    RTRIM(F2.F2_SERIE)                           AS SERIE,
    RTRIM(E1.E1_PREFIXO)                         AS PREFIXO,
    E1.E1_NUM                                    AS TITULO,
    E1.E1_PARCELA                                AS PARCELA,
    E1.E1_TIPO                                   AS TIPO,
    CASE WHEN ISDATE(E1.E1_EMISSAO) = 1 THEN CONVERT(date, E1.E1_EMISSAO) END AS EMISSAO,
    CASE WHEN ISDATE(E1.E1_VENCREA) = 1 THEN CONVERT(date, E1.E1_VENCREA) END AS VENCIMENTO,
    E1.E1_VALOR                                  AS VALOR,
    E1.E1_SALDO                                  AS SALDO,
    CASE WHEN ISDATE(E1.E1_BAIXA) = 1 THEN CONVERT(date, E1.E1_BAIXA) END AS DATA_BAIXA,
    CASE WHEN E1.E1_SALDO = 0 THEN 'Pago'
         WHEN E1.E1_VENCREA < CONVERT(char(8), GETDATE(), 112) THEN 'Vencido'
         ELSE 'A vencer' END                     AS SITUACAO_TITULO
FROM {SD2} D2
JOIN {SF2} F2 ON F2.F2_FILIAL = D2.D2_FILIAL AND F2.F2_DOC = D2.D2_DOC AND F2.F2_SERIE = D2.D2_SERIE
             AND F2.F2_CLIENTE = D2.D2_CLIENTE AND F2.F2_LOJA = D2.D2_LOJA AND F2.D_E_L_E_T_ = ' '
JOIN {SE1} E1 ON E1.E1_FILIAL IN (F2.F2_FILIAL, ' ') AND E1.E1_PREFIXO = F2.F2_PREFIXO
             AND E1.E1_NUM = F2.F2_DOC AND E1.E1_CLIENTE = F2.F2_CLIENTE AND E1.E1_LOJA = F2.F2_LOJA
             AND E1.D_E_L_E_T_ = ' '
WHERE D2.D_E_L_E_T_ = ' '
  AND D2.D2_PEDIDO = ?
"""

# --------------------------------------------------------------------------
# CADASTROS
# --------------------------------------------------------------------------
BUSCAR_CLIENTE = """
SELECT TOP (?) A1_COD AS CODIGO, A1_LOJA AS LOJA, RTRIM(A1_NOME) AS NOME, RTRIM(A1_NREDUZ) AS FANTASIA,
       RTRIM(A1_CGC) AS CNPJ_CPF, RTRIM(A1_MUN) AS MUNICIPIO, A1_EST AS UF,
       CASE WHEN A1_MSBLQL = '1' THEN 'Bloqueado' ELSE 'Ativo' END AS STATUS_CADASTRO
FROM {SA1}
WHERE D_E_L_E_T_ = ' ' AND (A1_NOME LIKE ? OR A1_NREDUZ LIKE ? OR A1_CGC LIKE ? OR A1_COD = ?)
ORDER BY A1_NOME
"""

BUSCAR_FORNECEDOR = """
SELECT TOP (?) A2_COD AS CODIGO, A2_LOJA AS LOJA, RTRIM(A2_NOME) AS NOME, RTRIM(A2_NREDUZ) AS FANTASIA,
       RTRIM(A2_CGC) AS CNPJ_CPF, RTRIM(A2_MUN) AS MUNICIPIO, A2_EST AS UF,
       CASE WHEN A2_MSBLQL = '1' THEN 'Bloqueado' ELSE 'Ativo' END AS STATUS_CADASTRO
FROM {SA2}
WHERE D_E_L_E_T_ = ' ' AND (A2_NOME LIKE ? OR A2_NREDUZ LIKE ? OR A2_CGC LIKE ? OR A2_COD = ?)
ORDER BY A2_NOME
"""

DIAGNOSTICO = """
SELECT DB_NAME() AS BANCO, CONVERT(varchar(19), GETDATE(), 120) AS HORA_SERVIDOR,
       (SELECT MAX(C5_EMISSAO) FROM {SC5} WHERE D_E_L_E_T_ = ' ') AS ULTIMO_PEDIDO_VENDA,
       (SELECT MAX(C7_EMISSAO) FROM {SC7} WHERE D_E_L_E_T_ = ' ') AS ULTIMO_PEDIDO_COMPRA
"""
