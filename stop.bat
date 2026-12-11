@echo off
chcp 65001 >nul
cd /d "%~dp0"
docker compose down
echo FoodHub остановлен. Данные сохранены; чтобы удалить и их, выполните: docker compose down -v
pause
