@echo off
setlocal
cd /d "%~dp0"

rem ---- Find a Python that ACTUALLY works ----
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3" && goto found
python -c "import sys" >nul 2>nul && set "PY=python" && goto found

rem Folders where installers usually put Python (even when it is not on PATH)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%LOCALAPPDATA%\Python\pythoncore-3*") do (
  if exist "%%~D\python.exe" set "PY="%%~D\python.exe""
)
if defined PY goto found
if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PY="%LOCALAPPDATA%\Python\bin\python.exe"" && goto found

echo Python was not found on this PC.
echo Installing it with winget. If it asks you to accept the terms, type Y and press Enter.
echo.
winget install -e --id Python.Python.3.13
if errorlevel 1 goto failed
echo.
echo Python installed! Close this window and open start.bat again.
pause
exit /b 0

:failed
echo.
echo Could not install it automatically.
echo Download it from https://www.python.org/downloads/ and check "Add python.exe to PATH".
pause
exit /b 1

:found
echo Using Python: %PY%
%PY% -m pip show vgamepad >nul 2>nul
if not errorlevel 1 goto run
echo Installing vgamepad...
%PY% -m pip install vgamepad
if errorlevel 1 (
  pause
  exit /b 1
)

:run
%PY% receiver.py %*
if not errorlevel 3 goto end

echo.
echo Installing the ViGEmBus driver (virtual controller). Accept the Windows prompt.
echo If winget asks you to accept the terms, type Y and press Enter.
winget install -e --id ViGEm.ViGEmBus
if errorlevel 1 (
  echo.
  echo winget failed. Download and install ViGEmBus_*.exe from:
  echo https://github.com/nefarius/ViGEmBus/releases
  pause
  exit /b 1
)
echo.
echo Driver installed! Close this window and open start.bat again.
echo If it still fails, restart the PC.

:end
pause
