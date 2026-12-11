#!/usr/bin/env sh
set -e
cd "$(dirname "$0")"
if ! docker info >/dev/null 2>&1; then
  echo "Docker не запущен. Запустите Docker и повторите ./start.sh"
  exit 1
fi
[ -f .env ] || docker run --rm -v "$(pwd):/work" -w /work --user "$(id -u):$(id -g)" python:3.13-slim python scripts/init_secrets.py --env-only
echo "Сборка и запуск FoodHub в Docker Compose. Первый запуск занимает 3-5 минут."
docker compose up -d --build --wait --wait-timeout 600
echo
echo "FoodHub запущен:"
echo "  Сайт         http://127.0.0.1:3300"
echo "  Swagger      http://127.0.0.1:8300/docs"
echo "  Grafana      http://127.0.0.1:3301"
echo "  RabbitMQ     http://127.0.0.1:15675"
echo "  Пароли       в файле .env"
