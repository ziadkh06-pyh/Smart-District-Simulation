@echo off
setlocal
set PYTHON_EXE=C:\Users\EL11_gazy\AppData\Local\Python\pythoncore-3.14-64\python.exe
set VIEWER_PY=%~dp0smart_district_2d_viewer.py

echo Launching Smart District 2D Live SUMO Viewer (S3 Peak, seed=42)...
"%PYTHON_EXE%" "%VIEWER_PY%" --scenario S3 --seed 42 --speed 2x --auto-start
endlocal
