@echo off
REM Khởi động "camera relay" (webcam Windows -> WSL qua HTTP MJPEG).
REM   - Bấm đúp file này: chạy với port mặc định 8090, camera index 0
REM   - Hoặc: start_cam_relay.cmd 8091 2   (port 8091, camera index 2)
REM
REM Vi sao co tham so CAMERA: 12-12 nguoi dung cam CAM ROI vao may. Camera laptop (index 0) bi
REM che kin => anh den thui (mean 0.0), camera roi la index 1 (mean 146 = co hinh). Khong co tham
REM so nay thi relay LUON mo index 0 va chay bao nhieu lan cung den.
REM Log ghi vào data\_relay.log. Dừng: (WSL) ./run relay stop
setlocal
set PORT=%~1
if "%PORT%"=="" set PORT=8090
set CAM=%~2
if "%CAM%"=="" set CAM=0
set VENV_PY=%LOCALAPPDATA%\wincam-venv\Scripts\python.exe
if not exist "%VENV_PY%" (
  echo [LOI] Chua cai moi truong Windows. Chay 1 lan:
  echo       powershell -ExecutionPolicy Bypass -File D:\DOAN-NAB\tools\setup_cam_relay.ps1
  exit /b 1
)
"%VENV_PY%" "D:\DOAN-NAB\scripts\win_camera_relay.py" --port %PORT% --camera %CAM% > "D:\DOAN-NAB\data\_relay.log" 2>&1
