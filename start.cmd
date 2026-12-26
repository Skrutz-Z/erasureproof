@echo off
rem Set up if needed, then start ErasureProof and open it in the browser.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  echo Creating a Python environment...
  %PY% -m venv .venv || goto :nopython
)
echo Installing the backend...
.venv\Scripts\python.exe -m pip install -q -e .\backend || goto :failed
if not exist frontend\dist\index.html (
  echo Building the dashboard...
  pushd frontend
  call npm ci || goto :failed
  call npm run build || goto :failed
  popd
)
echo.
echo ErasureProof is starting at http://127.0.0.1:8000
echo Leave this window open. Press Ctrl+C to stop.
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8000"
.venv\Scripts\erasureproof.exe serve
goto :eof
:nopython
echo Python 3.11 or later was not found. Install it from https://www.python.org/downloads/ and run this again.
pause
exit /b 1
:failed
echo Setup did not finish. The message above says why.
pause
exit /b 1
