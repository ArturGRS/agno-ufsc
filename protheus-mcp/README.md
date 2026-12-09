# Servidor MCP — Protheus Alltech (somente leitura)

Ponte entre agentes de IA (Claude, VS Code, Grok…) e o banco do Protheus.
Os agentes não recebem senha nem escrevem SQL: chamam **ferramentas** com parâmetros,
e o servidor executa as consultas validadas (pedidos de venda, compra e títulos).

| Setor | Ferramenta | Para que serve |
|---|---|---|
| geral | `listar_empresas` | Empresas disponíveis e ambiente (homologação/produção) |
| geral | `diagnostico` | Conexão, data do último pedido e mapa de tabelas (SX2) |
| vendas | `pedido_venda` | Tudo sobre um pedido: itens, liberação, NF, situação |
| vendas | `listar_pedidos_venda` | Lista com filtros (situação, cliente, vendedor, período, intercompany) |
| vendas | `resumo_carteira_vendas` | Totais por situação + aberto por TES (separa locação e remessas) |
| compras | `pedido_compra` | Tudo sobre um pedido: aprovação, recebimento, moeda, situação |
| compras | `listar_pedidos_compra` | Lista com filtros (atrasados, aguardando aprovação, comprador, aprovador…) |
| compras | `resumo_compras` | Totais por situação + aberto por comprador |
| financeiro | `titulos_pedido_venda` | Parcelas a receber do pedido (pago / vencido / a vencer) |
| cadastros | `buscar_cliente`, `buscar_fornecedor` | Acha código pelo nome ou CNPJ |

Proteções embutidas: só aceita `SELECT`, valores sempre como parâmetro, empresas permitidas
por lista, limite de linhas, timeout, leitura sem travar o ERP, log de cada chamada em `logs\`.

---

## 1. Pré-requisitos (Windows)

1. **Python 3.11 ou superior** — https://www.python.org/downloads/ (marque *Add python.exe to PATH*).
2. **Driver ODBC do SQL Server**. Confira no PowerShell:
   ```powershell
   Get-OdbcDriver | Where-Object Name -like "*SQL Server*" | Select-Object Name
   ```
   Se não aparecer "ODBC Driver 18 for SQL Server" (ou 17), instale o *Microsoft ODBC Driver 18 for SQL Server*.
3. Acesso de rede da máquina ao SQL Server (192.168.7.10, porta 1433) — o mesmo que o SSMS/VS Code já usa.

## 2. Instalação

```powershell
# 1. Copie a pasta para C:\protheus-mcp e entre nela
cd C:\protheus-mcp

# 2. Ambiente isolado + dependências
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 3. Configuração
copy .env.example .env
notepad .env        # preencha servidor, banco, usuário e senha
```

Se usar o driver 17, ajuste `ODBC_DRIVER=ODBC Driver 17 for SQL Server` no `.env`.

## 3. Teste

```powershell
.venv\Scripts\python testar_conexao.py 07
.venv\Scripts\python server.py --listar
```

Todos os passos devem dar `[OK]`. Confira no "Mapa SX2" se aparecem, para a 07,
`SA1010`, `SE4010`, `SA3010` e `SB1070` — é o compartilhamento real da base.

---

## 4. Modo LOCAL (testes, mesma máquina)

### Claude desktop
Em **Configurações > Desenvolvedor > Editar configuração**, abra o `claude_desktop_config.json`
(fica em `%APPDATA%\Claude\`) e inclua:

```json
{
  "mcpServers": {
    "protheus": {
      "command": "C:\\protheus-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\protheus-mcp\\server.py"]
    }
  }
}
```

Feche e abra o Claude desktop. As ferramentas aparecem no menu de conectores da conversa.
Teste: *"Qual a situação do pedido de venda 007514 da empresa 07?"*

### VS Code (Copilot / agentes)
Crie `.vscode\mcp.json` no projeto:

```json
{
  "servers": {
    "protheus": {
      "type": "stdio",
      "command": "C:\\protheus-mcp\\.venv\\Scripts\\python.exe",
      "args": ["C:\\protheus-mcp\\server.py"]
    }
  }
}
```

### Claude Code
```powershell
claude mcp add protheus -- C:\protheus-mcp\.venv\Scripts\python.exe C:\protheus-mcp\server.py
```

---

## 5. Modo HTTP (outras máquinas da rede)

1. No `.env` do servidor:
   ```
   MCP_HOST=0.0.0.0
   MCP_PORTA=8765
   MCP_TOKEN=<gere com: python -c "import secrets; print(secrets.token_urlsafe(32))">
   ```
2. Rode: `.venv\Scripts\python server.py --http`
   Endereço: `http://NOME-DO-SERVIDOR:8765/mcp` — teste de vida (sem token): `http://NOME-DO-SERVIDOR:8765/saude`
3. Libere a porta só para a rede interna:
   ```powershell
   New-NetFirewallRule -DisplayName "Protheus MCP" -Direction Inbound -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -Action Allow
   ```

Toda chamada precisa do cabeçalho `Authorization: Bearer <MCP_TOKEN>`.

**Clientes nas outras máquinas**

- **VS Code** (`.vscode\mcp.json`):
  ```json
  { "servers": { "protheus": {
      "type": "http",
      "url": "http://NOME-DO-SERVIDOR:8765/mcp",
      "headers": { "Authorization": "Bearer ${input:protheus_token}" } } },
    "inputs": [ { "id": "protheus_token", "type": "promptString", "description": "Token MCP Protheus", "password": true } ] }
  ```
- **Claude Code**:
  ```powershell
  claude mcp add --transport http protheus http://NOME-DO-SERVIDOR:8765/mcp --header "Authorization: Bearer SEU_TOKEN"
  ```
- **Claude desktop** em outra máquina (via ponte local `mcp-remote`, requer Node.js):
  ```json
  { "mcpServers": { "protheus": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://NOME-DO-SERVIDOR:8765/mcp", "--allow-http",
               "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer SEU_TOKEN" } } } }
  ```
- **Bot do Grok / scripts próprios**: chamar `http://NOME-DO-SERVIDOR:8765/mcp` com o mesmo cabeçalho,
  se o bot rodar dentro da rede. A xAI chamando direto pela internet exige a Fase 2 (abaixo).

---

## 6. Rodar como serviço do Windows (sobe sozinho)

Com o [NSSM](https://nssm.cc/) (executar como administrador):

```powershell
nssm install ProtheusMCP C:\protheus-mcp\.venv\Scripts\python.exe "C:\protheus-mcp\server.py --http"
nssm set ProtheusMCP AppDirectory C:\protheus-mcp
nssm set ProtheusMCP AppStdout C:\protheus-mcp\logs\servico.log
nssm set ProtheusMCP AppStderr C:\protheus-mcp\logs\servico.log
nssm set ProtheusMCP Start SERVICE_AUTO_START
nssm start ProtheusMCP
```

Parar/reiniciar: `nssm restart ProtheusMCP` (necessário após alterar o `.env` ou o código).

---

## 7. Segurança — checklist

- [ ] Login de banco **exclusivo** para o MCP, somente leitura (`db_datareader`), sem acesso a outros bancos.
- [ ] `.env` legível apenas pelo usuário do serviço (contém a senha).
- [ ] `MCP_TOKEN` longo e aleatório; trocar se vazar. Um token por grupo de usuários, se precisar revogar separado.
- [ ] Porta 8765 liberada só para a rede interna. **Nunca** expor a porta 1433 do SQL Server.
- [ ] Separar setores: um serviço por setor com `MCP_SETORES` diferente (ex.: porta 8766 só `compras`).
- [ ] Acompanhar `logs\protheus_mcp.log` (quem chamou o quê, quanto tempo, erros).

## 8. Passar para PRODUÇÃO

No `.env`: `PROTHEUS_DATABASE=<base de produção>`, `AMBIENTE=PRODUCAO` e o login dedicado.
Rode `testar_conexao.py` de novo e reinicie o serviço. As consultas são as mesmas.

## 9. Fase 2 — conector da organização no Claude (web, celular, todos os usuários)

O Claude chama conectores remotos **a partir da nuvem**, então o servidor precisa de
**endereço HTTPS público com login OAuth** (o token fixo deste servidor não serve para isso).
Caminho sugerido: Cloudflare Tunnel (sem abrir portas) + Cloudflare Access ou outro provedor
OAuth (ex.: Microsoft Entra ID) na frente do `/mcp`. Depois, um Owner cadastra em
**Configurações da organização > Conectores > Adicionar > Personalizado > Web**.
O mesmo endereço atende o bot do Grok (MCP remoto da xAI).

---

## Estrutura

| Arquivo | Conteúdo |
|---|---|
| `server.py` | Ferramentas, registro por setor, modos stdio/HTTP, autenticação |
| `consultas.py` | SQL validado (vendas, compras, títulos, cadastros) — nível de compatibilidade 100 |
| `dicionario.py` | Lê o SX2 e descobre a tabela física de cada cadastro por empresa (cache 6 h) |
| `banco.py` | Conexão ODBC, bloqueio de comandos de escrita, limite e timeout |
| `config.py` | Leitura do `.env` |
| `testar_conexao.py` | Teste da instalação |

**Nova ferramenta:** escreva o SQL em `consultas.py` usando `{ALIAS}` para tabelas
(e acrescente o alias em `dicionario.ALIASES`), crie a função `async` em `server.py`
com docstring clara (é o que o agente lê) e inclua-a no setor certo em `SETORES`.

## Limitações conhecidas

- A coluna `SITUACAO` é calculada pelo servidor (combina quantidades, bloqueios, aprovação e resíduo).
  Confira alguns pedidos contra a legenda das telas do Protheus antes de liberar para a equipe.
- Na homologação os dados vão até nov/2026 e a cotação de moedas (SM2) não é diária.
- Os períodos padrão das listas são os últimos 365 dias; consultas muito amplas na produção podem levar
  alguns segundos (timeout padrão: 60 s).
