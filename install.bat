@echo off
rem Potato Pipeline - install on Windows (spec 14 section 3.12).
rem
rem   install.bat            the tool, without the FE view block
rem   install.bat --fem      the tool with the FE view block ([fem], about 800 MB more)
rem   install.bat --yes      no question and no wait at the end (CI); combines with --fem
rem
rem Always installs into .venv in the folder of this script, whatever the current folder.
rem Paths are only used outside parenthesised blocks, so folders such as
rem "C:\Program Files (x86)" work.
setlocal EnableExtensions DisableDelayedExpansion

set "HERE=%~dp0"
set "SRC=%HERE:~0,-1%"
set "VENV=%HERE%.venv"
set "FEM=no"
set "EXTRA="
set "YES=no"
set "CODE=0"

:args
if "%~1"=="" goto args_done
if /i "%~1"=="--fem" set "FEM=yes"& set "EXTRA=[fem]"& shift & goto args
if /i "%~1"=="--yes" set "YES=yes"& shift & goto args
if /i "%~1"=="-y" set "YES=yes"& shift & goto args
echo Unknown option: %~1
echo Usage: install.bat [--fem] [--yes]
set "CODE=2"
goto finish
:args_done

rem --- 1. Is this a Potato Pipeline folder? ------------------------------------------------
if exist "%HERE%pyproject.toml" goto have_project
echo This install.bat is not in a Potato Pipeline folder: there is no pyproject.toml next to it.
echo Run the install.bat that comes with the downloaded tool. Nothing was changed.
set "CODE=1"
goto finish
:have_project

rem --- 2. Find Python 3.12 or later -----------------------------------------------------------
set "PY="
set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
python -c "%CHECK%" >nul 2>&1
if not errorlevel 1 for /f "delims=" %%i in ('python -c "import sys; print(sys.executable)"') do set "PY=%%i"
if defined PY goto have_python
py -3 -c "%CHECK%" >nul 2>&1
if not errorlevel 1 for /f "delims=" %%i in ('py -3 -c "import sys; print(sys.executable)"') do set "PY=%%i"
if defined PY goto have_python
echo Python 3.12 or later was not found (tried "python" and "py -3").
echo Install it from https://www.python.org/downloads/ and run install.bat again.
set "CODE=1"
goto finish
:have_python
for /f "delims=" %%i in ('call "%PY%" -c "import platform; print(platform.python_version())"') do set "PYVER=%%i"

"%PY%" -c "import sys, tomllib; sys.exit(tomllib.load(open(sys.argv[1], 'rb'))['project']['name'] != 'analysis-pipeline-builder')" "%HERE%pyproject.toml" >nul 2>&1
if not errorlevel 1 goto right_project
echo The pyproject.toml next to this install.bat is not the one of Potato Pipeline.
echo Run the install.bat that comes with the downloaded tool. Nothing was changed.
set "CODE=1"
goto finish
:right_project

rem --- 3. Say what will be done and ask -------------------------------------------------------
set "STATE=(new)"
if exist "%VENV%\Scripts\python.exe" set "STATE=(exists, will be updated)"
echo.
echo Potato Pipeline will be installed in:
echo   %VENV%   %STATE%
echo Python: %PY% (%PYVER%)
echo FE view [fem]: %FEM%
echo.
if "%YES%"=="yes" goto confirmed
set "ANSWER="
set /p "ANSWER=Continue? [Y/N] "
if /i "%ANSWER%"=="Y" goto confirmed
echo Cancelled. Nothing was changed.
goto finish
:confirmed

rem --- 4. Install ------------------------------------------------------------------------
if exist "%VENV%\Scripts\python.exe" goto have_venv
echo Creating the virtual environment ...
"%PY%" -m venv "%VENV%"
if errorlevel 1 goto failed
:have_venv
set "VPY=%VENV%\Scripts\python.exe"

echo Updating pip ...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto failed

echo Installing Potato Pipeline%EXTRA% ...
"%VPY%" -m pip install "%SRC%%EXTRA%"
if errorlevel 1 goto failed

echo.
"%VENV%\Scripts\apb.exe" --version
if errorlevel 1 goto failed
echo.
echo Installed. Start the tool with apb-gui.bat (double-click, or drop a pipeline file on it),
echo or from a terminal:
echo   "%VENV%\Scripts\apb" gui "%HERE%examples\test_case.apb.json"
goto finish

:failed
set "CODE=%ERRORLEVEL%"
echo.
echo The install stopped at the step above (exit code %CODE%). See the messages above.

:finish
if "%YES%"=="yes" goto leave
echo.
pause
:leave
exit /b %CODE%
