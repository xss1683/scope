@echo off
rem 端到端 exe 联调脚本：自动启动两个 exe 并验证通信
setlocal
cd /d "%~dp0"

set PORT=5557

rem 1. 启动 McuSimulator.exe（后台）
echo [1/3] Starting McuSimulator.exe on port %PORT%...
start "MCU Sim Test" /b cmd /c "dist\McuSimulator.exe --tcp 127.0.0.1:%PORT% > sim_test.log 2>&1"
timeout /t 2 /nobreak > nul

rem 2. 跑 verify_exe.py 做协议级握手
echo [2/3] Running protocol verification...
python verify_exe.py %PORT% > verify_test.log 2>&1
set RC=%errorlevel%

rem 3. 收尾
echo [3/3] Cleaning up...
taskkill /F /IM McuSimulator.exe > nul 2>&1

echo.
echo ===== Simulator stdout =====
type sim_test.log
echo.
echo ===== Verify stdout =====
type verify_test.log
echo.
if %RC% == 0 (
    echo [PASS] exe end-to-end verification OK
) else (
    echo [FAIL] verify_exe.py returned %RC%
)
exit /b %RC%
