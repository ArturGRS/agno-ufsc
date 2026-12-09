"""AgentOS (Agno) com o agente de consulta ao Protheus — SOMENTE LEITURA.

O agente não acessa o banco diretamente: usa as ferramentas do servidor MCP em ../protheus-mcp.
Todas as proteções daquele servidor continuam valendo: só SELECT, parâmetros, empresas permitidas,
limite de linhas, timeout e log.

Dois modos de ligar o MCP:
  * local (padrão): MCP_URL vazio -> inicia ../protheus-mcp/server.py como subprocesso (stdio).
    O container precisa alcançar o SQL Server (rede interna ou VPN).
  * remoto: MCP_URL=https://.../mcp e MCP_TOKEN=... -> chama um protheus-mcp rodando em HTTP
    dentro da empresa. A senha do banco não sai de lá.

Execução (dentro do container):  uvicorn app:app --host 0.0.0.0 --port 7777
"""
from __future__ import annotations

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from agno.tools.mcp.params import StreamableHTTPClientParams

MCP_PYTHON = os.getenv("MCP_PYTHON", "/opt/mcp/bin/python")
MCP_SERVER = os.getenv("MCP_SERVER", "/app/protheus-mcp/server.py")
MCP_URL = os.getenv("MCP_URL", "").strip()
MCP_TIMEOUT = int(os.getenv("MCP_TIMEOUT_SEG", "120"))  # consultas podem levar até TIMEOUT_CONSULTA_SEG


def _modelo():
    provedor = os.getenv("MODEL_PROVIDER", "openai").strip().lower()
    modelo_id = os.getenv("MODEL_ID", "").strip()
    if provedor == "openai":
        from agno.models.openai import OpenAIResponses
        return OpenAIResponses(id=modelo_id or "gpt-5.5")
    if provedor == "anthropic":
        from agno.models.anthropic import Claude
        return Claude(id=modelo_id or "claude-sonnet-5-5")
    if provedor == "xai":
        from agno.models.xai import xAI
        return xAI(id=modelo_id or "grok-4")
    raise SystemExit(f"MODEL_PROVIDER inválido: {provedor!r} (use anthropic, openai ou xai)")


def _env_do_mcp() -> dict[str, str]:
    """Ambiente do subprocesso MCP: tudo, menos chaves de IA e segredos do AgentOS (ele não precisa deles).
    O MCPTools só repassa ao subprocesso o que estiver aqui (mais PATH/HOME)."""
    return {k: v for k, v in os.environ.items()
            if not k.endswith("_API_KEY") and k not in ("OS_SECURITY_KEY", "BASIC_AUTH_HASH")}


def _ferramentas_protheus() -> MCPTools:
    if MCP_URL:
        token = os.getenv("MCP_TOKEN", "").strip()
        cabecalhos = {"Authorization": f"Bearer {token}"} if token else None
        return MCPTools(
            transport="streamable-http",
            url=MCP_URL,
            server_params=StreamableHTTPClientParams(url=MCP_URL, headers=cabecalhos),
            timeout_seconds=MCP_TIMEOUT,
            refresh_connection=True,  # reconecta se o servidor remoto reiniciar
        )
    return MCPTools(
        command=f"{MCP_PYTHON} {MCP_SERVER}",
        env=_env_do_mcp(),
        timeout_seconds=MCP_TIMEOUT,
        refresh_connection=True,  # reabre o subprocesso se ele cair
    )


protheus = _ferramentas_protheus()

INSTRUCOES = """
Você é o assistente de CONSULTA ao ERP TOTVS Protheus do Grupo Alltech. Responda em português.
Você só lê dados: não existe ferramenta de escrita e você não deve prometer alterar nada no ERP.

Como trabalhar:
- Use sempre as ferramentas do Protheus; nunca invente números, pedidos, clientes ou valores.
- Sempre informe a empresa (código e nome). Se o usuário não disser qual, pergunte ou use listar_empresas.
- Para achar código de cliente ou fornecedor pelo nome ou CNPJ, use buscar_cliente / buscar_fornecedor.
- Valores: use as colunas *_REAIS. VALOR_ITEM está na moeda original (veja DESC_MOEDA). Se ORIGEM_TAXA for
  'Cotação do dia (SM2)', diga que o valor em reais é estimado.
- Pedidos de venda com TES de LOCAÇÃO são parcelas de contrato, não carteira. Remessas (TES_GERA_DUPLICATA = 'N')
  não têm efeito financeiro. Separe isso ao falar de carteira ou faturamento.
- INTERCOMPANY = 'S' indica venda para outra empresa do grupo.
- Se a resposta vier com 'truncado': true, avise que há mais registros e sugira filtros.
- Se a ferramenta devolver 'erro', mostre a mensagem ao usuário de forma clara.
- Apresente listas em tabelas Markdown, com valores no formato brasileiro (R$ 1.234,56) e datas DD/MM/AAAA.
- Diga o ambiente (HOMOLOGACAO ou PRODUCAO) quando relevante, para ninguém confundir as bases.
""".strip()

db = SqliteDb(db_file=os.getenv("AGNO_DB_FILE", "/data/agno.db"))

agente = Agent(
    id="protheus-consulta",
    name="Consulta Protheus",
    description="Consulta somente leitura ao Protheus: pedidos de venda e compra, títulos, clientes e fornecedores.",
    model=_modelo(),
    tools=[protheus],
    instructions=INSTRUCOES,
    db=db,
    markdown=True,
    add_datetime_to_context=True,
    add_history_to_context=True,
    num_history_runs=5,
)

# A Agent UI chama o AgentOS direto do navegador. Atrás do Caddy (mesmo domínio) não há CORS;
# UI_ORIGINS serve para acesso direto por outra origem. localhost:3000 já é liberado pelo Agno.
_origens = [o.strip() for o in os.getenv("UI_ORIGINS", "").split(",") if o.strip()]

agent_os = AgentOS(
    id="protheus-os",
    description="Protheus Alltech — consulta (somente leitura)",
    agents=[agente],
    cors_allowed_origins=_origens or None,
    telemetry=False,
)
app = agent_os.get_app()

# Publicado sob um caminho (ex.: https://dominio/agno)? Aceita a URL com ou sem o prefixo,
# seja o proxy (Easypanel/Traefik, Caddy) quem corta o prefixo ou não.
_PREFIXO = os.getenv("PREFIXO_URL", "").strip().rstrip("/")
if _PREFIXO:
    _app_agno = app
    _prefixo_bytes = _PREFIXO.encode()

    async def app(scope, receive, send):  # noqa: F811 - envolve o app do AgentOS
        if scope["type"] in ("http", "websocket"):
            caminho = scope.get("path", "")
            if caminho == _PREFIXO or caminho.startswith(_PREFIXO + "/"):
                scope = dict(scope)
                scope["path"] = caminho[len(_PREFIXO):] or "/"
                bruto = scope.get("raw_path")
                if bruto and bruto.startswith(_prefixo_bytes):
                    scope["raw_path"] = bruto[len(_prefixo_bytes):] or b"/"
        await _app_agno(scope, receive, send)
