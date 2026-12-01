# Egress proxy: the only way out of the b1-internal network, and it only allows openrouter.ai (HTTPS CONNECT).
FROM alpine:3.20
RUN apk add --no-cache tinyproxy
COPY tinyproxy.conf filter /etc/tinyproxy/
CMD ["tinyproxy", "-d", "-c", "/etc/tinyproxy/tinyproxy.conf"]
