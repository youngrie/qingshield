@echo off
chcp 65001 >nul
title 青盾 QingShield
cd /d "%~dp0"
if not exist "data\qingshield.db" (
  echo [1/2] 首次运行，正在生成演示数据……
  python -m app.seed
)
echo [2/2] 启动服务，浏览器将自动打开 http://127.0.0.1:8000
python run.py
pause
