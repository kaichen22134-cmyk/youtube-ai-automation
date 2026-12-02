@echo off
setlocal
cd /d "%~dp0.."
py -3 -m shorts.local_video --config "local-comfyui\config.json" run %*
exit /b %errorlevel%
