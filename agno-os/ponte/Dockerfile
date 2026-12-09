# Ponte: recebe o túnel SSH reverso do PC da empresa e expõe o protheus-mcp
# como http://ponte:8765 na rede interna do Docker. Não há shell nem outro uso possível.
FROM alpine:3.20
RUN apk add --no-cache openssh-server \
 && adduser -D -H -s /sbin/nologin ponte \
 && sed -i 's/^ponte:!/ponte:*/' /etc/shadow \
 && mkdir -p /etc/ssh/authorized_keys /keys
COPY sshd_config /etc/ssh/sshd_config
COPY entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh
EXPOSE 2222 8765
ENTRYPOINT ["/entrypoint.sh"]
