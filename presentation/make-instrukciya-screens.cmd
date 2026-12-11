@echo off
chcp 65001 >nul
set "DEST=%~dp0instrukciya-screens"
if not exist "%DEST%" mkdir "%DEST%"

set "LOGO_SRC=C:\IT\nspk-brics-presentation\logo-ao-nk.png"
if not exist "%LOGO_SRC%" set "LOGO_SRC=C:\IT\LEGO\frontend\src\assets\logo.png"
set "MEDIA=C:\IT\DRC\frontend\public\methodology-media"
set "PRES=%~dp0screens"

if exist "%LOGO_SRC%" (
  copy /Y "%LOGO_SRC%" "%DEST%\logo-ao-nk.png" >nul
) else (
  echo WARN: AO NK logo not found
)

for %%f in (overview step1 step2 step3 step4 step5 step6 step7) do (
  if exist "%MEDIA%\%%f.png" copy /Y "%MEDIA%\%%f.png" "%DEST%\%%f.png" >nul
)

for %%f in (drc-home.png drc-methodology.png drc-card.png drc-garm.png drc-brics.png drc-steps.png) do (
  if exist "%PRES%\%%f" copy /Y "%PRES%\%%f" "%DEST%\%%f" >nul
)

set "EDGE86=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
set "CHROME_LA=%LocalAppData%\Google\Chrome\Application\chrome.exe"
set "BROWSER="
if exist "%EDGE86%" set "BROWSER=%EDGE86%"
if not defined BROWSER if exist "%EDGE%" set "BROWSER=%EDGE%"
if not defined BROWSER if exist "%CHROME%" set "BROWSER=%CHROME%"
if not defined BROWSER if exist "%CHROME_LA%" set "BROWSER=%CHROME_LA%"

if defined BROWSER (
  "%BROWSER%" --headless --disable-gpu --screenshot="%DEST%\00-login.png" --window-size=1400,900 "https://drc.ao-nk.ru/login"
  "%BROWSER%" --headless --disable-gpu --screenshot="%DEST%\00-home.png" --window-size=1400,900 "https://drc.ao-nk.ru/"
  "%BROWSER%" --headless --disable-gpu --screenshot="%DEST%\00-methodology.png" --window-size=1400,900 "https://drc.ao-nk.ru/methodology/development"
) else (
  echo WARN: Edge/Chrome not found — skipping URL screenshots.
)

echo.
echo Files in %DEST%:
for %%A in ("%DEST%\*") do echo   %%~nxA  %%~zA bytes
