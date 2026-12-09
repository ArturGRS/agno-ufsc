# Ponte Windows: PC da empresa ↔ VPS do Agno

Este PC fica na rede da empresa, alcança o SQL Server e **abre um túnel SSH de saída** até a VPS.
Nenhuma porta é aberta na empresa. A senha do banco fica só neste PC.

```
VPS: agent-os ──► http://ponte:8765/mcp ──► [container ponte :2222] ◄══ túnel SSH (saída) ══ PC: protheus-mcp 127.0.0.1:8765 ──► SQL Server 192.168.7.10
```

| O quê | Proteção |
|---|---|
| protheus-mcp | escuta só em `127.0.0.1`; exige `MCP_TOKEN`; aceita só os hosts `ponte:8765` e locais; só leitura |
| túnel SSH | só a chave deste PC entra; o usuário `ponte` não tem shell e só pode abrir a porta 8765 |
| porta 8765 na VPS | só na rede interna do Docker; não é publicada na internet |

Não precisa de administrador. Arquivos locais (venv, chave, logs) em `%LOCALAPPDATA%\ProtheusPonte`.

## Instalar neste PC

```powershell
cd ponte-windows
powershell -ExecutionPolicy Bypass -File .\instalar-ponte.ps1
```

Isso prepara o Python, gera a chave SSH `ponte_ed25519` e cria o `protheus-mcp\.env` com um `MCP_TOKEN`.
Depois:

1. Preencha `PROTHEUS_PASSWORD` (e confira usuário/banco) no `protheus-mcp\.env` e teste:
   ```powershell
   & "$env:LOCALAPPDATA\ProtheusPonte\venv\Scripts\python.exe" ..\protheus-mcp\testar_conexao.py 07
   ```
2. No `agno-os/.env` da VPS:
   - `PONTE_CHAVE_PUBLICA` = conteúdo de `%LOCALAPPDATA%\ProtheusPonte\ponte_ed25519.pub`
   - `MCP_TOKEN` = o mesmo do `protheus-mcp\.env`
   - `MCP_URL=http://ponte:8765/mcp`
3. Com a VPS no ar (porta 2222 liberada no firewall dela):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\instalar-ponte.ps1 -VpsHost IP_OU_DOMINIO_DA_VPS
   Start-ScheduledTask -TaskName 'Protheus Ponte'
   ```

A tarefa **Protheus Ponte** sobe sozinha quando este usuário entra no Windows e religa o MCP e o túnel se caírem.

## Operar

| Ação | Comando |
|---|---|
| Ver o que está acontecendo | `Get-Content "$env:LOCALAPPDATA\ProtheusPonte\logs\ponte.log" -Tail 20` |
| Erros do túnel | `Get-Content "$env:LOCALAPPDATA\ProtheusPonte\logs\tunel-erros.log" -Tail 20` |
| Consultas feitas pelo agente | `Get-Content "$env:LOCALAPPDATA\ProtheusPonte\logs\protheus_mcp.log" -Tail 20` |
| Parar | `powershell -ExecutionPolicy Bypass -File .\parar-ponte.ps1` |
| Iniciar | `Start-ScheduledTask -TaskName 'Protheus Ponte'` |
| Remover | parar + `Unregister-ScheduledTask -TaskName 'Protheus Ponte' -Confirm:$false` |

Na VPS, para ver se o PC está conectado: `docker compose logs ponte` (deve mostrar `Accepted publickey for ponte`).

## Cuidados

- **O PC precisa ficar ligado, com este usuário logado e sem suspender.** Se ele dormir, o agente perde o banco.
  Em Configurações > Sistema > Energia, ponha "Suspender" em **Nunca** (na tomada). Bloquear a tela pode;
  sair da conta ou desligar, não.
- Na primeira conexão, o PC grava a impressão digital da VPS (`known_hosts`). Confira com a que aparece em
  `docker compose logs ponte`. Se recriar o volume `ponte-keys` na VPS, apague
  `%LOCALAPPDATA%\ProtheusPonte\known_hosts` neste PC.
- O `protheus-mcp\.env` (com a senha) está numa pasta do OneDrive e é sincronizado com a nuvem
  corporativa. O git o ignora. Se não quiser a senha no OneDrive, mova a pasta do repositório para fora dele.
- Trocar a chave: apague `ponte_ed25519*` em `%LOCALAPPDATA%\ProtheusPonte`, rode o instalador e atualize
  `PONTE_CHAVE_PUBLICA` na VPS (`docker compose up -d ponte`).
