# Server Protheus — agentes de IA com consulta ao Protheus (somente leitura)

| Pasta | O que é |
|---|---|
| [protheus-mcp/](protheus-mcp/) | Servidor MCP com as ferramentas de consulta ao Protheus (Claude, VS Code, Grok…) |
| [agno-os/](agno-os/) | AgentOS + Agent UI do Agno em Docker, com o agente que usa essas ferramentas (deploy na VPS) |
| [ponte-windows/](ponte-windows/) | Faz de um PC da empresa a ponte (túnel SSH de saída) entre a VPS e o Protheus |

Segredos (`.env`) nunca entram no repositório. Cada pasta tem um `.env.example`.
