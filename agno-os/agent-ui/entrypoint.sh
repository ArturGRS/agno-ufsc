#!/bin/sh
# Aplica AGENT_OS_URL e OS_SECURITY_KEY no build do Next.js a cada start.
set -e
URL="${AGENT_OS_URL:-http://localhost:7777}"
URL="${URL%/}"
CHAVE="${OS_SECURITY_KEY:-${NEXT_PUBLIC_OS_SECURITY_KEY:-}}"

# Limpa só o conteúdo: a pasta /app em si é do root e o processo roda como "node".
find /app/.next -mindepth 1 -delete
cp -r /app/.next-base/. /app/.next/
grep -rl -e "__AGENT_OS_URL__" -e "__OS_SECURITY_KEY__" /app/.next | while read -r f; do
  sed -i -e "s#__AGENT_OS_URL__#${URL}#g" -e "s#__OS_SECURITY_KEY__#${CHAVE}#g" "$f"
done
echo "Agent UI -> AgentOS em ${URL} (chave: $([ -n "$CHAVE" ] && echo definida || echo vazia))"
exec "$@"
