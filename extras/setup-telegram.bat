@echo off
rem Sets or changes the Telegram bot. The token is saved only in the .env file of this folder.
setlocal
cd /d "%~dp0.."
docker info > nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running. Open it, wait until it says it is running, then try again.
  pause
  exit /b 1
)
if not exist .env type nul > .env
echo 1. In Telegram, open @BotFather and send /mybots. For a new bot, send /newbot.
echo 2. Choose your bot, then API Token, and copy the token.
echo.
set "TOKEN="
set /p "TOKEN=Paste the token here and press Enter: "
if not defined TOKEN goto failed
set "TELEGRAM_BOT_TOKEN=%TOKEN%"
docker compose run --rm -T --no-deps worker news2alert check-bot
if errorlevel 1 goto failed
findstr /v /b "TELEGRAM_" .env > .env.new
>>.env.new echo TELEGRAM_BOT_TOKEN=%TOKEN%
move /y .env.new .env > nul
docker compose up -d
echo.
echo Done. Now everyone can connect their own Telegram on the Account page of the site.
pause
exit /b 0

:failed
echo.
echo That did not work, and nothing was changed. Close this window and try again.
pause
exit /b 1
