@echo off
chcp 65001 >nul
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Docker не запущен. Запустите Docker Desktop, дождитесь зелёного статуса и запустите start.bat ещё раз.
  pause
  exit /b 1
)
if not exist .env (
  echo Создаю .env со случайными паролями...
  docker run --rm -v "%cd%:/work" -w /work python:3.13-slim python scripts/init_secrets.py --env-only
)
echo Сборка и запуск FoodHub в Docker Compose. Первый запуск занимает 3-5 минут.
docker compose up -d --build --wait --wait-timeout 600
if errorlevel 1 (
  echo Что-то не запустилось. Посмотрите логи командой: docker compose logs
  pause
  exit /b 1
)
echo.
echo FoodHub запущен:
echo   Сайт         http://127.0.0.1:3300
echo   Swagger      http://127.0.0.1:8300/docs
echo   Grafana      http://127.0.0.1:3301
echo   RabbitMQ     http://127.0.0.1:15675
echo   Пароли       в файле .env
start "" http://127.0.0.1:3300
pause
