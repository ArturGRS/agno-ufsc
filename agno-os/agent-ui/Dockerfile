# Agent UI open source do Agno (https://github.com/agno-agi/agent-ui), Next.js.
FROM node:22-alpine AS build
RUN apk add --no-cache git && corepack enable
ARG AGENT_UI_REF=main
# Endpoint do AgentOS que a UI já abre configurado (é o NAVEGADOR que chama esse endereço).
ARG AGENT_OS_URL=http://localhost:7777
# Mesmo valor do OS_SECURITY_KEY do AgentOS (opcional). Variáveis NEXT_PUBLIC_ entram no build.
ARG NEXT_PUBLIC_OS_SECURITY_KEY=
ENV NEXT_PUBLIC_OS_SECURITY_KEY=${NEXT_PUBLIC_OS_SECURITY_KEY} NEXT_TELEMETRY_DISABLED=1
WORKDIR /src
RUN git clone --depth 1 --branch ${AGENT_UI_REF} https://github.com/agno-agi/agent-ui.git .
# Troca o endpoint padrão (http://localhost:7777) pelo do deploy, sem barra no final.
RUN URL="${AGENT_OS_URL%/}" \
 && grep -rl "http://localhost:7777" src | xargs -r sed -i "s#http://localhost:7777#${URL}#g" \
 && echo "Endpoint padrão da UI: ${URL}"
RUN pnpm install --frozen-lockfile && pnpm build

FROM node:22-alpine
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY --from=build --chown=node:node /src /app
USER node
EXPOSE 3000
CMD ["node_modules/.bin/next", "start", "-p", "3000", "-H", "0.0.0.0"]
