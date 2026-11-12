@echo off
cd /d %~dp0
echo 正在检查运行所需的组件（缺了会自动安装，只需一次）...
python -c "import fastapi, uvicorn, dotenv, pydantic, email_validator" 2>nul || pip install -r backend\requirements-local.txt
if not exist generator-venv\.orimap-gen-ok (
  echo 正在安装底图生成引擎的运行环境（只需一次，约几分钟，需要联网）...
  if not exist generator-venv\Scripts\python.exe python -m venv generator-venv
  generator-venv\Scripts\python.exe -m pip install -r generator\requirements.txt -r generator\requirements-extra.txt
  if errorlevel 1 (
    echo [提醒] 生成引擎安装没有成功：编辑器照常打开，只是第一站暂时不能生成底图；联网后重新双击本文件会再装一次。
  ) else (
    echo ok> generator-venv\.orimap-gen-ok
    echo 生成引擎安装完成。
  )
)
python backend\run_local.py
pause
