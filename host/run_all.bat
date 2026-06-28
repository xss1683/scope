@echo off
rem 一键启动：先开仿真器，再开 GUI
cd /d "%~dp0"
start "MCU Simulator" cmd /k python -m mcu_sim.simulator --tcp 127.0.0.1:5555
timeout /t 2 /nobreak > nul
start "Scope Host" cmd /k python -m scope_host.gui --target tcp://127.0.0.1:5555
