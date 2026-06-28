@echo off
rem 启动 STM32 仿真 MCU
cd /d "%~dp0"
python -m mcu_sim.simulator --tcp 127.0.0.1:5555 %*
