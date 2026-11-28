@echo off
rem ===========================================================================
rem  Utility Box - A / B  ->  20 slots, shipped as UtilityBox20_P.pak
rem
rem  Double-click this file. It finds a working Python, reads the part tables
rem  straight out of your Motor Town install, raises both Utility Boxes to
rem  20 slots and writes UtilityBox20_P.pak next to this script.
rem
rem  Needs Python 3.10+ (nothing else; repak is installed on first run).
rem  Override the game folder if auto-detect misses it:
rem      MakeBox20.cmd "D:\Steam\steamapps\common\Motor Town"
rem  Change the slot count / price:
rem      set BOX_SLOTS=50
rem      set BOX_COST=800
rem ===========================================================================
setlocal
cd /d "%~dp0"

set GAME=%~1
set SLOTS=20
set COST=
if not "%BOX_SLOTS%"=="" set SLOTS=%BOX_SLOTS%
if not "%BOX_COST%"=="" set COST=--cost %BOX_COST%

echo.
echo === Utility Box mod builder ===========================================
echo.

rem --- find a real Python 3 ------------------------------------------------
rem  "python" in a fresh Windows install is a Microsoft Store alias that only
rem  prints "Python" and opens the Store, so test it before trusting it.
set PY=
py -3 -c "import sys" >nul 2>nul && set PY=py -3
if "%PY%"=="" (
  python -c "import sys, platform; assert sys.version_info>=(3,10), sys.version" >nul 2>nul && set PY=python
)
if "%PY%"=="" (
  python3 -c "import sys; assert sys.version_info>=(3,10)" >nul 2>nul && set PY=python3
)
if "%PY%"=="" (
  echo ERROR: no working Python 3.10+ found.
  echo.
  echo   1. Install Python from https://www.python.org/downloads/
  echo      IMPORTANT: tick "Add python.exe to PATH" on the first screen.
  echo   2. Close this window and run this file again.
  echo.
  echo   If Python is already installed but only this window cannot see it,
  echo   open a new Command Prompt and run:   py -3 -m pip install repak
  goto :end
)

for /f "delims=" %%v in ('%PY% -c "import platform;print(platform.python_version())"') do set PYVER=%%v
echo Python %PYVER% found (%PY%)
echo.

%PY% -c "import repak" >nul 2>nul
if errorlevel 1 (
  echo Installing the 'repak' module ^(one time, needs internet^)...
  %PY% -m pip install --quiet --disable-pip-version-check repak
  %PY% -c "import repak" >nul 2>nul
  if errorlevel 1 (
    echo ERROR: could not install repak.
    echo        Try manually:   %PY% -m pip install repak
    goto :end
  )
)

if "%GAME%"=="" (
  set FLAGS=--game-auto
) else (
  set FLAGS=--game "%GAME%"
)

echo Building UtilityBox%SLOTS%_P.pak ...
echo.
%PY% utility_box_patch.py %FLAGS% --slots %SLOTS% %COST% ^
      --out UtilityBox%SLOTS%_P.pak --work build\box%SLOTS%
if errorlevel 1 goto :failed

echo.
echo DONE  -^>  %~dp0UtilityBox%SLOTS%_P.pak
echo.
echo Copy it into:
echo    ...\Motor Town\MotorTown\Content\Paks\~mods\
echo (create the ~mods folder if it is missing^) and start the game.
goto :end

:failed
echo.
echo The pak was NOT built. Read the messages above.
echo.
echo If it says the part tables could not be located, run this instead and
echo send the output back:
echo    %PY% utility_box_patch.py --game-auto --report

:end
echo.
pause
endlocal
