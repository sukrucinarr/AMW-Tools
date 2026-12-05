@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 首次运行：正在创建 .venv 并安装图像依赖...
  call npm run setup
  if errorlevel 1 (
    echo 依赖安装没有完成，请手动运行 npm run setup 查看原因。
    pause
    exit /b 1
  )
)
echo 启动 RuiC-2D：http://127.0.0.1:8796
call npm start
pause
