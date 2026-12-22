@echo off
rem Replays the real HCLTech fall of 14 January 2025, to show the alerts working.
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
if not exist .env type nul > .env
docker info > nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running. Open it, wait until it says it is running, then try again.
  pause
  exit /b 1
)
echo Step 1 of 2: getting that day from Yahoo and checking the alerts. The first time takes about five minutes.
powershell.exe -NoProfile -Command "cmd.exe /c 'docker compose run --rm worker news2alert check-shocks 2>&1' | Tee-Object -FilePath logs\shocks.txt; exit $LASTEXITCODE"
if errorlevel 1 goto failed
echo.
echo Step 2 of 2: starting the replay.
docker compose --env-file .env --env-file demo-crash.env up -d
if errorlevel 1 goto failed
timeout /t 8 /nobreak > nul
start "" http://localhost:3000
echo.
echo Watch for the pop-up at the bottom right. The page shows a DEMO bar while the replay runs.
echo To go back to live prices, double-click start-news2alert.bat.
pause
exit /b 0

:failed
echo.
echo Something went wrong. Take a screenshot of this window.
pause
exit /b 1
