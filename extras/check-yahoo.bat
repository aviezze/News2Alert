@echo off
rem Tests whether yfinance works on this computer. Needs no Docker.
rem Everything it downloads stays in the .tools folder here. Delete that folder to undo it.
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
set "LOG=logs\check-yahoo.txt"
set "TOOLS=%CD%\.tools"
set "UV=%TOOLS%\uv.exe"
set "UV_CACHE_DIR=%TOOLS%\cache"
set "UV_PYTHON_INSTALL_DIR=%TOOLS%\python"
set "UV_PROJECT_ENVIRONMENT=%TOOLS%\venv"
set "PYTHONUTF8=1"
set "WHEEL=%TOOLS%\uv.zip"
set "SHA=855632ee1d2a8491986efa54c562b806cd32477761889a1e13624b519d98a45e"

>"%LOG%" echo Checked %date% %time%
where docker >> "%LOG%" 2>&1
if errorlevel 1 >>"%LOG%" echo Docker is not installed

if exist "%UV%" goto run
echo Step 1 of 2: getting the uv tool, about 27 MB...
if not exist "%TOOLS%" mkdir "%TOOLS%"
"%SystemRoot%\System32\curl.exe" -fsSL -o "%WHEEL%" "https://files.pythonhosted.org/packages/57/60/a645cca710448004268b7731c4dc6fc7d084a7c620fc73ecc2127cb61661/uv-0.11.32-py3-none-win_amd64.whl" >> "%LOG%" 2>&1
if errorlevel 1 goto failed
"%SystemRoot%\System32\certutil.exe" -hashfile "%WHEEL%" SHA256 | findstr /i "%SHA%" > nul
if errorlevel 1 (
  >>"%LOG%" echo The uv download does not match its published checksum, so it was not used.
  del "%WHEEL%"
  goto failed
)
"%SystemRoot%\System32\tar.exe" -xf "%WHEEL%" -C "%TOOLS%" --strip-components=2 "uv-0.11.32.data/scripts/uv.exe" >> "%LOG%" 2>&1
if errorlevel 1 goto failed
del "%WHEEL%"

:run
echo Step 2 of 2: getting Python and yfinance, then asking Yahoo for three prices...
"%UV%" run --project backend --frozen --no-dev --python 3.12 news2alert check-yahoo >> "%LOG%" 2>&1
set "CODE=%errorlevel%"
>>"%LOG%" echo Exit code %CODE%
echo.
type "%LOG%"
echo.
echo Finished. The result is saved in logs\check-yahoo.txt.
pause
exit /b %CODE%

:failed
>>"%LOG%" echo Setup failed
echo.
type "%LOG%"
echo.
pause
exit /b 1
