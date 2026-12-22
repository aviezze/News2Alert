@echo off
rem For a forgotten password, yours or somebody else's. What you type does not show on the screen.
setlocal
cd /d "%~dp0.."
docker compose exec api news2alert new-password
if errorlevel 1 echo Nothing was changed. If News2Alert is not running, start it and try again.
pause
