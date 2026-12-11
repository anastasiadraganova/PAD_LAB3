# syntax=docker/dockerfile:1.7
# FoodHub frontend: static SPA + reverse proxy of /api to the API Gateway.
#   docker build -t foodhub/frontend:1.0.0 frontend
# nginx-unprivileged runs as UID 101 and listens on 8080 (ports < 1024 need root).
FROM nginxinc/nginx-unprivileged:1.27-alpine

LABEL org.opencontainers.image.title="foodhub-frontend" \
      org.opencontainers.image.version="1.0.0"

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY public/ /usr/share/nginx/html/

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
