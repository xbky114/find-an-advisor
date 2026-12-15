@echo off
setlocal DisableDelayedExpansion
if defined FAA_PYTHON goto launch
if exist "%USERPROFILE%\.conda\environments.txt" (
    for /f "usebackq delims=" %%D in ("%USERPROFILE%\.conda\environments.txt") do (
        if /i "%%~nxD"=="find-an-advisor" if exist "%%D\python.exe" set "FAA_PYTHON=%%D\python.exe"
    )
)
if not defined FAA_PYTHON if exist "%~dp0.venv\Scripts\python.exe" set "FAA_PYTHON=%~dp0.venv\Scripts\python.exe"
:launch
if not exist "%FAA_PYTHON%" (
    echo Set FAA_PYTHON to the full path of python.exe or install the find-an-advisor environment. See README.md. 1>&2
    if "%~1"=="" pause
    exit /b 1
)
for %%P in ("%FAA_PYTHON%") do set "PATH=%%~dpP;%%~dpPScripts;%%~dpPLibrary\bin;%PATH%"
"%FAA_PYTHON%" "%~dp0run.py" %*
exit /b %errorlevel%
