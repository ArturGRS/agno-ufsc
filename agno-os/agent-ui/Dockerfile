# Agent UI open source do Agno (https://github.com/agno-agi/agent-ui), Next.js.
# O endereço do AgentOS e a chave entram quando o container INICIA (variáveis de ambiente
# AGENT_OS_URL e OS_SECURITY_KEY), não no build: assim o Easypanel não precisa de build args
# e trocar o valor só pede reiniciar, não reconstruir.
FROM node:22-alpine AS build
# pnpm 9: o lockfile do agent-ui é v9 e usa o campo "pnpm.overrides" (o pnpm 12 recusa).
RUN apk add --no-cache git && corepack enable && corepack prepare pnpm@9.15.9 --activate
ARG AGENT_UI_REF=main
ENV NEXT_TELEMETRY_DISABLED=1 COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /src
RUN git clone --depth 1 --branch ${AGENT_UI_REF} https://github.com/agno-agi/agent-ui.git .
# Marcadores trocados no start pelo entrypoint.sh.
RUN grep -rl "http://localhost:7777" src | xargs -r sed -i "s#http://localhost:7777#__AGENT_OS_URL__#g"
ENV NEXT_PUBLIC_OS_SECURITY_KEY=__OS_SECURITY_KEY__
RUN pnpm install --frozen-lockfile && pnpm build \
 && rm -rf .next/cache && cp -r .next .next-base

FROM node:22-alpine
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY --from=build --chown=node:node /src /app
COPY --chown=node:node entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && chown node:node /app
USER node
EXPOSE 3000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["node_modules/.bin/next", "start", "-p", "3000", "-H", "0.0.0.0"]
