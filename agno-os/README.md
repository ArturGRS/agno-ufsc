# Protheus + Agno na VPS (AgentOS + Agent UI) — somente leitura

| Serviço | Papel |
|---|---|
| `agent-os` | AgentOS do Agno 2.x com o agente **Consulta Protheus** (API, porta interna 7777) |
| `agent-ui` | [Agent UI](https://github.com/agno-agi/agent-ui), a tela de chat open source do Agno (porta interna 3000) |
| `caddy` | Porta pública da tela: HTTPS automático + login. `/` → UI, `/agno/*` → AgentOS |
| `ponte` | Recebe o túnel SSH do PC da empresa (porta 2222) e expõe o protheus-mcp como `ponte:8765` |

```
Navegador ──HTTPS + login──► caddy ──► agent-ui
                                 └──► /agno ──► agent-os ── agente (OpenAI) ── ferramentas protheus-mcp ──► SQL Server
```

O agente **não escreve SQL nem acessa o banco direto**: usa as ferramentas do `protheus-mcp`
(pedidos de venda e compra, carteira, títulos, clientes, fornecedores, diagnóstico), com todas as
proteções de lá: só `SELECT`, parâmetros, empresas permitidas, limite de linhas, timeout e log.
Não existe ferramenta de escrita.

---

## 0. O ponto principal: a VPS precisa chegar ao Protheus

O SQL Server (192.168.7.10) está na rede interna da empresa; uma VPS na internet não o enxerga.

**Padrão: PC-ponte.** Um PC da empresa roda o `protheus-mcp` e abre um túnel SSH de saída até o
serviço `ponte` desta VPS (porta 2222). O agente chama `http://ponte:8765/mcp`. A senha do banco
**nunca sai da empresa**. Instalação do lado Windows: [../ponte-windows/README.md](../ponte-windows/README.md).
No `.env`: `MCP_URL=http://ponte:8765/mcp`, `MCP_TOKEN` e `PONTE_CHAVE_PUBLICA`.

Alternativa: `MCP_URL` vazio; o container roda o `protheus-mcp` e conecta direto no banco. Exige VPN
da VPS para a rede da empresa e o arquivo `../protheus-mcp/.env` **na VPS** (com a senha).

## Deploy no Easypanel (em vez das seções 1 a 3)

Use o arquivo [../docker-compose.easypanel.yml](../docker-compose.easypanel.yml) (sem Caddy: o Easypanel já faz HTTPS e login).

1. No projeto, **+ Serviço > Compose** (não "App"). Fonte **Git**:
   - URL: `https://github.com/ArturGRS/agno-ufsc.git` (público) ou `git@github.com:ArturGRS/agno-ufsc.git`
     (privado: "Gerar Chave SSH" e cadastrar a chave em GitHub > Settings > Deploy keys, só leitura)
   - Ramo: `main` · Caminho de build: `/` · Arquivo Docker Compose: `docker-compose.easypanel.yml`
2. **Environment**: cole o conteúdo do `.env.easypanel` (gerado no PC-ponte, fora do git), preencha
   `DOMAIN` e `OPENAI_API_KEY` e marque **Create .env file**.
3. **Domínios** (o mesmo host nos dois):
   - `DOMINIO`, caminho `/agno` → serviço `agent-os`, porta `7777`
   - `DOMINIO`, caminho `/` → serviço `agent-ui`, porta `3000`
4. **Segurança > Basic Auth**: crie o usuário e a senha da tela.
5. **Deploy**. O aviso de compatibilidade sobre `ports` (2222 da ponte) é esperado: é a porta SSH do túnel.
   Libere a 2222 no firewall da VPS/provedor.
6. Teste: `https://DOMINIO/agno/health` deve responder; a UI abre em `https://DOMINIO`.

Mudou o `DOMAIN`? Faça deploy de novo: a UI embute o endereço no build.

## 1. Preparar a VPS (Ubuntu/Debian)

```bash
curl -fsSL https://get.docker.com | sh          # Docker Engine + plugin compose
sudo usermod -aG docker $USER && newgrp docker
```

- DNS: registro **A** do domínio (ex.: `agente.seudominio.com.br`) para o IP da VPS.
- Firewall da VPS: liberar **80 e 443** (o Caddy precisa da 80 para emitir o certificado) e **2222**
  (túnel do PC-ponte; só aceita a chave dele). Nada mais.
- Memória: 2 GB ou mais (o build da UI usa Node).

## 2. Baixar e configurar

```bash
git clone <URL-DO-REPOSITORIO> protheus && cd protheus/agno-os
cp .env.example .env
docker run --rm caddy:2 caddy hash-password --plaintext 'SENHA_DA_TELA'   # copie o hash
nano .env      # DOMAIN, BASIC_AUTH_USER, BASIC_AUTH_HASH (entre aspas simples), OPENAI_API_KEY, MCP_URL/MCP_TOKEN
```

Modo B: também `cp ../protheus-mcp/.env.example ../protheus-mcp/.env` e preencher o banco.

## 3. Subir

```bash
docker compose up -d --build
docker compose ps                     # 3 serviços "running"; agent-os "healthy"
docker compose logs -f agent-os       # erros de modelo/MCP/banco aparecem aqui
docker compose logs caddy | grep -i certificate   # certificado emitido?
```

Abra `https://SEU_DOMINIO`, entre com o login, e a UI já vem apontada para `https://SEU_DOMINIO/agno`.
Escolha o agente **Consulta Protheus** e pergunte, por exemplo:
*"Qual a situação do pedido de venda 007514 da empresa 07?"*

API documentada: `https://SEU_DOMINIO/agno/docs`.

**Atualizar** (depois de `git pull` ou de mudar o `.env`): `docker compose up -d --build`.
Mudou `DOMAIN`? A UI precisa ser reconstruída, e o mesmo comando já faz isso.

## 4. Dados e logs

Volume `protheus-agno_agno-data` (`/data` no agent-os):
- `agno.db`: histórico das conversas (SQLite).
- `logs/protheus_mcp.log`: no modo B, cada ferramenta chamada (argumentos, linhas, tempo). No modo A,
  esse log fica no servidor da empresa.

```bash
docker compose exec agent-os tail -n 50 /data/logs/protheus_mcp.log
```

## 5. Segurança — checklist

- [ ] `.env` só na VPS, nunca no git (o `.gitignore` já bloqueia). Permissão: `chmod 600 .env`.
- [ ] Senha forte no login do Caddy. Todos usam o mesmo login; para login por pessoa, troque o
      `basic_auth` por um provedor (ex.: Entra ID via oauth2-proxy ou Cloudflare Access).
- [ ] Login do banco **somente leitura** (`db_datareader`). É a garantia final de que nada é escrito.
- [ ] Modo A: `MCP_TOKEN` longo; o endpoint `/mcp` da empresa exposto só via túnel HTTPS.
- [ ] Só 80/443 abertas na VPS. AgentOS e UI não publicam portas (só `expose`).
- [ ] Antes de apontar para PRODUÇÃO, confira as respostas contra as telas do Protheus.

## 6. Versões

- AgentOS travado em **Agno 2.x** (`agent-os/requirements.txt`), porque a branch `main` da Agent UI
  declara suporte ao 2.x. Quando a UI suportar o 3.x, troque a trava e reconstrua.
- A UI é baixada do GitHub no build (`AGENT_UI_REF=main`). Para fixar uma versão, passe uma tag
  em `args: AGENT_UI_REF:` no `docker-compose.yml`.
- Modelo: `MODEL_PROVIDER=openai` com `gpt-5.5` por padrão; mude com `MODEL_ID` ou troque o provedor.

## Teste local (sem domínio)

Com Docker na máquina: `DOMAIN=localhost` no `.env` e `docker compose up -d --build`. O Caddy usa um
certificado próprio (o navegador avisa; aceite) e a UI abre em `https://localhost`.

## Problemas comuns

| Sintoma | Causa provável |
|---|---|
| UI com endpoint vermelho/offline | agent-os caiu (`docker compose logs agent-os`) ou endpoint diferente de `https://DOMINIO/agno` (sem barra no final) |
| Login pedido em loop | hash do `BASIC_AUTH_HASH` sem aspas simples no `.env` (o `$` foi interpretado) |
| Certificado não sai | DNS ainda não aponta para a VPS ou porta 80 fechada |
| Ferramentas não aparecem / erro de MCP | PC-ponte desligado ou túnel fora (`docker compose logs ponte`), ou `MCP_TOKEN` diferente do PC |
| agent-os reiniciando sem parar | ele conecta no MCP ao subir; com a ponte fora, falha e tenta de novo. Ligue a ponte |
| "Falha ao conectar no banco" | o PC-ponte perdeu acesso a 192.168.7.10:1433 ou a senha do `.env` dele mudou |
| Erro de autenticação do modelo | `OPENAI_API_KEY` errada ou `MODEL_PROVIDER` não bate com a chave |
| Consulta longa dá timeout | aumente `MCP_TIMEOUT_SEG` junto com `TIMEOUT_CONSULTA_SEG` |
