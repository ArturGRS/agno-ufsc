#!/bin/sh
set -eu

if [ -z "${PONTE_CHAVE_PUBLICA:-}" ]; then
  echo "ERRO: defina PONTE_CHAVE_PUBLICA no .env (conteúdo do arquivo ponte_ed25519.pub do PC-ponte)." >&2
  exit 1
fi

# Chave do servidor persistente (volume), para o PC não acusar troca de identidade a cada rebuild
[ -f /keys/ssh_host_ed25519_key ] || ssh-keygen -q -t ed25519 -N "" -f /keys/ssh_host_ed25519_key

printf '%s\n' "$PONTE_CHAVE_PUBLICA" > /etc/ssh/authorized_keys/ponte
chmod 644 /etc/ssh/authorized_keys/ponte

echo "Ponte pronta. Impressão digital do servidor (confira no PC na primeira conexão):"
ssh-keygen -l -f /keys/ssh_host_ed25519_key.pub
exec /usr/sbin/sshd -D -e
