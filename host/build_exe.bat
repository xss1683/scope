@echo off
rem 一键 PyInstaller 打包脚本
cd /d "%~dp0"
echo [1/2] Packaging Scope Host GUI...
python -m PyInstaller --noconfirm --noconsole --onefile -n ScopeHost scope_host_main.py ^
  --hidden-import=PyQt5.QtCore --hidden-import=PyQt5.QtGui --hidden-import=PyQt5.QtWidgets ^
  --hidden-import=pyqtgraph
if errorlevel 1 (
    echo [ERROR] ScopeHost build failed
    exit /b 1
)

echo [2/2] Packaging MCU Simulator...
python -m PyInstaller --noconfirm --console --onefile -n McuSimulator mcu_simulator_main.py
if errorlevel 1 (
    echo [ERROR] McuSimulator build failed
    exit /b 1
)

echo.
echo [OK] Built executables:
dir /b dist\*.exe
