@echo off
cd /d %~dp0
echo 正在检查运行所需的组件（缺了会自动安装，只需一次）...
python -c "import matplotlib, shapely, requests, pyproj, rasterio, numpy, scipy, laspy" 2>nul || pip install -r requirements.txt
python web_ui.py
pause
