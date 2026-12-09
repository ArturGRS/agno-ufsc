"""Teste rápido da instalação: conexão, mapa SX2 e uma consulta de cada tipo.

Uso:  python testar_conexao.py 07
"""
import sys
import time

import banco
import consultas as Q
import dicionario
from config import CONFIG, NOMES_EMPRESAS


def passo(titulo, fn):
    inicio = time.perf_counter()
    try:
        r = fn()
        print(f"[OK]   {titulo} ({time.perf_counter() - inicio:.1f}s) {r if r is not None else ''}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[ERRO] {titulo}: {e}")
        return False


def main():
    emp = sys.argv[1] if len(sys.argv) > 1 else CONFIG.empresas[0]
    print(f"Banco: {CONFIG.banco_nome} | Ambiente: {CONFIG.ambiente} | Empresa: {emp} ({NOMES_EMPRESAS.get(emp, '?')})\n")
    if not passo("Conexão", lambda: banco.consultar("SELECT DB_NAME() AS BANCO, SUSER_SNAME() AS LOGIN")[0]):
        print("\nVerifique o .env (servidor, banco, usuário, senha) e o driver ODBC.")
        return
    tab = {}
    passo("Mapa SX2", lambda: tab.update(dicionario.tabelas(emp)) or {k: v for k, v in tab.items() if k in ("SA1", "SE4", "SA3", "SY1", "SB1", "SM2")})
    passo("Diagnóstico", lambda: banco.consultar(Q.montar(Q.DIAGNOSTICO, tab))[0])
    de = time.strftime("%Y%m01")
    passo("Pedidos de venda (mês atual, 5 itens)", lambda: len(banco.consultar(
        "SELECT TOP 5 * FROM (" + Q.montar(Q.VENDAS_BASE, tab) + "\n  AND C5.C5_EMISSAO >= ?\n) X", [de])))
    passo("Pedidos de compra (mês atual, 5 itens)", lambda: len(banco.consultar(
        "SELECT TOP 5 * FROM (" + Q.montar(Q.COMPRAS_BASE, tab) + "\n  AND C7.C7_EMISSAO >= ?\n) X", [de])))
    passo("Busca de cliente ('LTDA')", lambda: len(banco.consultar(
        Q.montar(Q.BUSCAR_CLIENTE, tab), [3, "%LTDA%", "%LTDA%", "-", "LTDA"])))
    print("\nSe todos os passos deram OK, o servidor está pronto. Próximo: python server.py --listar")


if __name__ == "__main__":
    main()
