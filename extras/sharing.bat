@echo off
rem Turns the public address on or off. With it off, only this computer can open the site.
setlocal
cd /d "%~dp0.."
if not exist .env type nul > .env
choice /c 12 /m "Can other people open your site? 1 = yes, 2 = no"
set "MODE=share"
if errorlevel 2 set "MODE=off"
if "%MODE%"=="off" docker compose --profile share stop tunnel
findstr /v /b "COMPOSE_PROFILES=" .env > .env.new
>>.env.new echo COMPOSE_PROFILES=%MODE%
move /y .env.new .env > nul
set "COMPOSE_PROFILES="
docker compose up -d
if errorlevel 1 goto failed
if "%MODE%"=="off" (echo Now only this computer can open the site.) else (docker compose exec -T api news2alert public-address)
pause
exit /b 0

:failed
echo That did not work. Start News2Alert first, then try again.
pause
