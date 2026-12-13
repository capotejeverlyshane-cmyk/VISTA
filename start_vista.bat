@echo off
color 0B
echo =======================================================
echo          STARTING VISTA SYSTEM (DEFENSE MODE)
echo =======================================================
echo.
echo [1/2] Starting Frontend Web Server...
start "VISTA Frontend (Port 8085)" cmd /k "cd frontend && python -m http.server 8085 --bind 127.0.0.1"

echo [2/2] Starting Python Backend Server...
set "VISTA_PYTHON=python"
if exist backend\Scripts\python.exe set "VISTA_PYTHON=Scripts\python.exe"
if exist backend\venv\Scripts\python.exe set "VISTA_PYTHON=venv\Scripts\python.exe"
if exist backend\.venv\Scripts\python.exe set "VISTA_PYTHON=.venv\Scripts\python.exe"
start "VISTA Backend (Port 8001)" cmd /k "cd backend && %VISTA_PYTHON% -m uvicorn app:app --reload --port 8001"

echo.
echo -------------------------------------------------------
echo SYSTEM IS RUNNING
echo -------------------------------------------------------
echo Citizen Portal: http://127.0.0.1:8085/index.html
echo Admin Dashboard:  http://127.0.0.1:8085/admin.html
echo Backend API:      http://127.0.0.1:8001
echo.
echo Note: Keep the two black command prompt windows open.
echo Closing them will shut down the system.
echo -------------------------------------------------------
echo.
pause
