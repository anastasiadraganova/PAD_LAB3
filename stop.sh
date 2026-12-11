#!/usr/bin/env sh
cd "$(dirname "$0")"
docker compose down
echo "FoodHub остановлен. Данные сохранены; чтобы удалить и их: docker compose down -v"
