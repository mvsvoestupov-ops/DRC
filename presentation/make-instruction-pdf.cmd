@echo off
chcp 65001 >nul
REM Скриншоты уже есть — повторный захват: make-instrukciya-screens.cmd
if not exist "%~dp0instrukciya-screens\logo-ao-nk.png" call "%~dp0make-instrukciya-screens.cmd"

set "HTML=%~dp0instruction-development.html"
set "PDF=%~dp0instruction-development.pdf"
set "URI=file:///%HTML:\=/%"

set "EDGE86=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
set "CHROME_LA=%LocalAppData%\Google\Chrome\Application\chrome.exe"
set "BROWSER="
if exist "%EDGE86%" set "BROWSER=%EDGE86%"
if not defined BROWSER if exist "%EDGE%" set "BROWSER=%EDGE%"
if not defined BROWSER if exist "%CHROME%" set "BROWSER=%CHROME%"
if not defined BROWSER if exist "%CHROME_LA%" set "BROWSER=%CHROME_LA%"

if not defined BROWSER (
  echo Edge/Chrome not found. Open instruction-development.html and Print - Save as PDF.
  start "" "%HTML%"
  exit /b 1
)

echo Building PDF...
"%BROWSER%" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="%PDF%" "%URI%"
if exist "%PDF%" (
  echo OK: %PDF%
  start "" "%PDF%"
) else (
  echo PDF was not created. Opening HTML for manual print.
  start "" "%HTML%"
  exit /b 1
)
