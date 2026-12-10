# Contexto de build: a pasta Server_Protheus (ver docker-compose.yml), para copiar o protheus-mcp.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ACCEPT_EULA=Y

# Driver ODBC 18 do SQL Server (Microsoft)
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && curl -fsSL https://packages.microsoft.com/config/debian/12/prod.list -o /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends msodbcsql18 \
 && apt-get purge -y gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

# Servidor MCP do Protheus em venv próprio (usa mcp 2.x; o Agno 2.x usa o cliente mcp 1.x)
COPY protheus-mcp/requirements.txt /tmp/mcp-requirements.txt
RUN python -m venv /opt/mcp && /opt/mcp/bin/pip install --no-cache-dir -r /tmp/mcp-requirements.txt

# AgentOS
COPY agno-os/agent-os/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Só o código: o .env (senha) NÃO entra na imagem, vem por env_file no compose
COPY protheus-mcp/*.py protheus-mcp/tela_consulta.html /app/protheus-mcp/
COPY agno-os/agent-os/app.py /app/app.py

RUN useradd --create-home agno && mkdir -p /data/logs && chown -R agno:agno /data
USER agno
WORKDIR /app
VOLUME ["/data"]
EXPOSE 7777

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7777/health', timeout=4)" || exit 1

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7777"]
