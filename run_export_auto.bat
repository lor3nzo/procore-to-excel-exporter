@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==================================================
echo Procore Export Runner (auto reauth + archive)
echo Folder: %cd%
echo ==================================================
echo.

rem 0) Load environment variables (company id, client id, client secret)
if not exist "%~dp0procore_env.bat" (
  echo ERROR: procore_env.bat not found in this folder.
  echo Create it with:
  echo   set PROCORE_COMPANY_ID=...
  echo   set PROCORE_CLIENT_ID=...
  echo   set PROCORE_CLIENT_SECRET=...
  goto :finish
)
call "%~dp0procore_env.bat"

rem 1) Run export
set OUTFILE=%~dp0procore_export.xlsx

echo STEP 1: Running export...
python "%~dp0procore_export.py"
set EXITCODE=%ERRORLEVEL%
echo Export exit code: %EXITCODE%
echo.

rem 2) If export failed, run bootstrap (reauth) then retry export
if %EXITCODE% NEQ 0 (
  echo STEP 1 FAILED. Running bootstrap (reauth)...
  echo This will open a browser window.
  python "%~dp0procore_oauth_bootstrap.py"
  echo.

  echo STEP 2: Retrying export...
  python "%~dp0procore_export.py"
  set EXITCODE=%ERRORLEVEL%
  echo Export exit code after reauth: %EXITCODE%
  echo.
)

if %EXITCODE% NEQ 0 (
  echo FINAL STATUS: EXPORT FAILED.
  echo No backup attempted.
  goto :finish
)

rem 3) Confirm output exists
echo FINAL STATUS: EXPORT SUCCEEDED.
if exist "%OUTFILE%" (
  echo Updated file: %OUTFILE%
) else (
  echo WARNING: Export reported success but %OUTFILE% was not found.
  goto :finish
)

rem 4) Create timestamped backup
echo.
echo STEP 3: Creating timestamped backup...

set TS=
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set TS=%%i
if "%TS%"=="" (
  echo PowerShell timestamp failed. Using WMIC fallback...
  for /f %%i in ('wmic os get localdatetime ^| find "."') do set DTS=%%i
  set TS=%DTS:~0,8%_%DTS:~8,6%
)

echo Timestamp: %TS%

set ARCHDIR=%~dp0archive
if not exist "%ARCHDIR%" (
  mkdir "%ARCHDIR%"
  if errorlevel 1 (
    echo ERROR: Could not create archive folder: %ARCHDIR%
    goto :finish
  )
)

set BACKUPFILE=%ARCHDIR%\procore_export_%TS%.xlsx

copy /y "%OUTFILE%" "%BACKUPFILE%"
if errorlevel 1 (
  echo ERROR: Backup copy failed.
  echo Source: %OUTFILE%
  echo Target: %BACKUPFILE%
) else (
  echo Backup created: %BACKUPFILE%
)

:finish
echo.
echo ==================================================
echo DONE - press any key to close
echo ==================================================
pause
endlocal