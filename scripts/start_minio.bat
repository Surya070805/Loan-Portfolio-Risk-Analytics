@echo off
echo Starting MinIO Server...
if "%MINIO_ROOT_USER%"=="" (
    echo ERROR: Set MINIO_ROOT_USER and MINIO_ROOT_PASSWORD before launching MinIO.
    pause
    exit /b 1
)
C:\MinIO\server\minio.exe server C:\MinIO\data --console-address ":9001"
pause
