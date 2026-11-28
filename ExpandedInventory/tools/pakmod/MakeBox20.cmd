@echo off
rem ===========================================================================
rem  Utility Box - A / B  ->  20 slots, shipped as UtilityBox20_P.pak
rem
rem  Double-click this file. It reads the part tables straight out of your
rem  Motor Town install, raises both Utility Boxes to 20 slots and writes
rem  UtilityBox20_P.pak next to this script.
rem
rem  Needs Python 3.10+ with repak:      pip install repak
rem  Override the game folder if auto-detect misses it:
rem      MakeBox20.cmd "D:\Steam\steamapps\common\Motor Town"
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

where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python was not found in PATH.
  echo        Install it from https://www.python.org/downloads/ and tick
  echo        "Add python.exe to PATH", then run this file again.
  goto :end
)

python -c "import repak" >nul 2>nul
if errorlevel 1 (
  echo Installing the 'repak' module...
  python -m pip install --quiet repak
  if errorlevel 1 (
    echo ERROR: could not install repak. Run:  python -m pip install repak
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
python utility_box_patch.py %FLAGS% --slots %SLOTS% %COST% ^
       --out UtilityBox%SLOTS%_P.pak --work build\box%SLOTS%
if errorlevel 1 goto :failed

echo.
echo DONE.
echo Copy UtilityBox%SLOTS%_P.pak into:
echo    ...\Motor Town\MotorTown\Content\Paks\~mods\
echo and start the game.
goto :end

:failed
echo.
echo The pak was NOT built. Read the messages above.
echo If it says the tables could not be located, extract them with FModel and
echo run:  python utility_box_patch.py --src ^<export folder^> --report
echo then send that output back for a look.

:end
echo.
pause
endlocal
