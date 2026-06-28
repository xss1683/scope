@echo off
rem 启动上位机 GUI
cd /d "%~dp0"
python -m scope_host.gui --target tcp://127.0.0.1:5555 %*
