@echo off
rem Puts News2Alert on its own server on the internet. It runs there day and night, without this computer.
rem Run it again later to bring a newer version there. Accounts stay.
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
if not exist .env type nul > .env
if exist logs\open.txt del logs\open.txt
set "TOOL=mcr.microsoft.com/azure-cli"

docker info > nul 2>&1
if not errorlevel 1 goto ready
echo Starting Docker Desktop. This can take a few minutes.
set "DESKTOP=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if exist "%DESKTOP%" start "" "%DESKTOP%"
set WAITED=0
:wait
timeout /t 5 /nobreak > nul
docker info > nul 2>&1
if not errorlevel 1 goto ready
set /a WAITED+=1
if %WAITED% lss 60 goto wait
echo Docker did not start. Open Docker Desktop yourself, wait until it says it is running, then try again.
pause
exit /b 1
:ready

echo Getting Microsoft's Azure tool. Docker shows the progress. This happens once.
set TRY=0
:get
docker image inspect %TOOL% > nul 2>&1
if not errorlevel 1 goto have
set /a TRY+=1
if %TRY% gtr 4 goto failed
docker pull %TOOL%
goto get
:have

echo.
docker run --rm -it -v "%cd%:/project:ro" -v "%cd%\logs:/logs" -v news2alert_azure:/root/.azure %TOOL% python3 /project/deploy/azure.py
if errorlevel 1 goto failed
if not exist logs\open.txt goto failed

rem One Telegram bot can serve one copy only. From now on that is the server, so the copy on this computer lets go of it.
findstr /v /b "TELEGRAM_BOT_TOKEN= COMPOSE_PROFILES=" .env > .env.new
>>.env.new echo TELEGRAM_BOT_TOKEN=
>>.env.new echo COMPOSE_PROFILES=off
move /y .env.new .env > nul
for /f %%c in ('docker compose ps -q bot 2^>nul') do docker compose up -d bot

set "SITE="
set "LINK="
set /p SITE=<logs\site.txt
set /p LINK=<logs\open.txt
del logs\open.txt
> "News2Alert online.url" echo [InternetShortcut]
>>"News2Alert online.url" echo URL=%SITE%
start "" "%LINK%"
echo.
echo You can close this window and switch this computer off. The site stays on.
echo The file "News2Alert online" in this folder opens it.
pause
exit /b 0

:failed
echo.
echo The site is not online yet. Take a screenshot of this window, then you can run this file again.
pause
exit /b 1
