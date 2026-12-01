@echo off
rem Potato Pipeline - start the GUI from the .venv next to this script (spec 14 section 3.12).
rem A pipeline file can be given as argument or dropped on this file.
setlocal EnableExtensions DisableDelayedExpansion

set "APB=%~dp0.venv\Scripts\apb.exe"
if exist "%APB%" goto start
echo Potato Pipeline is not installed in this folder yet: run install.bat first.
echo.
pause
exit /b 1

:start
"%APB%" gui %*
set "CODE=%ERRORLEVEL%"
if "%CODE%"=="0" exit /b 0
echo.
echo The tool ended with an error (exit code %CODE%). See the messages above.
pause
exit /b %CODE%
