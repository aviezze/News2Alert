@echo off
rem The only file you need. Starts Docker, News2Alert with everything in it, its public address, and opens the site.
setlocal
cd /d "%~dp0"
if not exist logs mkdir logs
set "LOG=logs\start-log.txt"
>"%LOG%" echo Started %date% %time%
if not exist .env type nul > .env

docker info > nul 2>&1
if not errorlevel 1 goto ready
echo Starting Docker Desktop. This can take a few minutes.
set "DESKTOP=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if exist "%DESKTOP%" start "" "%DESKTOP%"
set WAITED=0
:wait
timeout /t 5 /nobreak > nul
docker info > nul 2>> "%LOG%"
if not errorlevel 1 goto ready
set /a WAITED+=1
if %WAITED% lss 60 goto wait
echo Docker did not start. Open Docker Desktop yourself, wait until it says it is running, then try again.
>>"%LOG%" echo Docker is not running
pause
exit /b 1
:ready

findstr /b "COMPOSE_PROFILES=" .env > nul
if not errorlevel 1 goto profile
>>.env echo.
>>.env echo COMPOSE_PROFILES=share
:profile

findstr /b "TELEGRAM_BOT_TOKEN=" .env > nul
if not errorlevel 1 goto token
echo.
echo Your Telegram bot needs its token, this once.
echo   1. In Telegram, open @BotFather and send /mybots. For a new bot, send /newbot.
echo   2. Choose your bot, then API Token, and copy the token.
echo   3. Paste it here and press Enter. Or press Enter alone to do without Telegram for now.
echo.
set "TOKEN="
set /p "TOKEN=Bot token: "
setlocal enabledelayedexpansion
>>.env echo.
>>.env echo TELEGRAM_BOT_TOKEN=!TOKEN!
endlocal
echo.
:token

echo Step 1 of 4: getting the ready-made parts. Docker shows the progress.
docker compose pull db redis web tunnel
if errorlevel 1 echo Could not look for newer parts. Going on with the ones that are already here.

echo Step 2 of 4: building News2Alert. The output is also saved in logs\build-log.txt.
set TRY=0
:build
set /a TRY+=1
if %TRY% gtr 1 echo That did not finish. Trying again, attempt %TRY% of 4. Finished downloads are kept.
powershell.exe -NoProfile -Command "cmd.exe /c 'docker compose --progress plain build worker 2>&1 && docker compose --progress plain build frontend 2>&1' | Tee-Object -FilePath logs\build-log.txt; exit $LASTEXITCODE"
if not errorlevel 1 goto built
if %TRY% lss 4 goto build
goto failed
:built

echo Step 3 of 4: asking Yahoo for three prices.
docker compose run --rm worker news2alert check-yahoo > logs\check-yahoo.txt 2>&1
type logs\check-yahoo.txt

echo Step 4 of 4: starting.
docker compose up -d --remove-orphans
if errorlevel 1 goto failed
docker compose ps >> "%LOG%" 2>&1
>>"%LOG%" echo Running
start "" http://localhost:3000
echo.
echo News2Alert is running: prices, news, alerts, signals, login and the Telegram bot.
echo.
echo   You, on this computer:  http://localhost:3000
docker compose exec -T api news2alert public-address > logs\address.txt 2>&1
type logs\address.txt
docker compose exec -T bot news2alert check-bot > logs\bot.txt 2>&1
type logs\bot.txt
echo.
echo Make your own account first. The first account owns the site.
echo To stop everything, use the stop button next to news2alert in Docker Desktop.

echo.
echo Testing the news sources and closing prices. This takes about a minute.
>logs\checks.txt echo Checked %date% %time%
docker compose exec -T news news2alert check-news >> logs\checks.txt 2>&1
docker compose exec -T worker news2alert check-close >> logs\checks.txt 2>&1
type logs\checks.txt

echo.
echo The first time, two sentiment models download, 239 MB in total. News2Alert already works meanwhile.
echo You may close this window. The download goes on by itself.
powershell.exe -NoProfile -Command "cmd.exe /c 'docker compose exec -T news news2alert wait-models 2>&1' | Tee-Object -FilePath logs\models.txt; exit $LASTEXITCODE"
set "MODELS=%errorlevel%"
docker compose logs --tail 60 news > logs\news-log.txt 2>&1
echo.
if "%MODELS%"=="0" (echo Both sentiment models are ready.) else (echo Only this progress display has stopped. The download goes on inside Docker. The Data sources page shows how far it is.)
pause
exit /b 0

:failed
>>"%LOG%" echo Failed
docker compose ps -a >> "%LOG%" 2>&1
docker compose logs --tail 80 >> "%LOG%" 2>&1
echo.
echo Something went wrong. Take a screenshot of this window.
pause
exit /b 1
