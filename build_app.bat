@echo off
rem Builds Scrapper.exe (the one Scrapper app) and updates shortcuts.
rem Run it again after changing scrapper\studio.py or scrapper\web.
rem
rem The .exe is only the window. Every job runs the scraper from this folder's .venv, so the browser
rem and its libraries are not packed into the .exe and it stays small. Keep the .exe here.
setlocal
cd /d "%~dp0"
set APP=Scrapper

if not exist ".venv\Scripts\python.exe" (
    echo Setting up the Python environment...
    uv sync || goto :failed
)
uv sync --group dev >nul || goto :failed

echo Making sure the browser is installed...
.venv\Scripts\python -m playwright install chromium || goto :failed

echo Drawing the icon...
.venv\Scripts\python -m scrapper.icon assets\scrapper.ico >nul || goto :failed

rem An open copy locks the file, so wait for it to be closed before replacing it.
:wait_closed
tasklist /fi "imagename eq %APP%.exe" | find /i "%APP%.exe" >nul
if not errorlevel 1 (
    echo Please close %APP% so the new version can be built. Waiting...
    timeout /t 5 /nobreak >nul
    goto :wait_closed
)

echo Building the app. This takes a minute...
.venv\Scripts\pyinstaller --noconfirm --clean --onefile --windowed ^
    --name "%APP%" ^
    --icon "%CD%\assets\scrapper.ico" ^
    --distpath . ^
    --workpath build\work ^
    --specpath build ^
    --add-data "%CD%\scrapper\web;scrapper\web" ^
    --exclude-module playwright --exclude-module PIL --exclude-module numpy ^
    scrapper\studio.py || goto :failed

echo Creating shortcuts...
.venv\Scripts\python -m scrapper.studio --install-shortcut "%CD%\%APP%.exe" || goto :failed

echo.
echo Done. Start it from the "Scrapper" icon on your desktop or launch %APP%.exe directly.
exit /b 0

:failed
echo.
echo The build failed. See the messages above.
exit /b 1
