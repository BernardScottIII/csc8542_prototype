@echo off

echo Starting containers...

docker compose up --build -d

echo.
echo Application should be available at:
echo http://localhost:8000
echo.
echo Mailpit UI:
echo http://localhost:8025

pause