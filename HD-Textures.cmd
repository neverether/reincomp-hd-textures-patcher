@echo off
rem Runs HD-Textures.py with the Python that comes with the game's player.
setlocal DisableDelayedExpansion
set "PYTHON=%~dp0.bunker-player\pods\python\python.exe"
if not exist "%PYTHON%" goto missing
"%PYTHON%" "%~dp0HD-Textures.py" %*
goto end

:missing
echo Game data not found. Put these files next to the game's .exe and start the game once before running this.

:end
echo.
echo Press any key to exit.
pause >nul
