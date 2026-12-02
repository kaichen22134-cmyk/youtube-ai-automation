@echo off
setlocal
cd /d "%~dp0.."
py -3 -m unittest discover -s tests -p test_local_video.py -v
set "STATUS=%ERRORLEVEL%"
pause
exit /b %STATUS%
