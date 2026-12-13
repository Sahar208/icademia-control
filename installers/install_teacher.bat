@echo off
chcp 65001 > nul
net session >nul 2>&1
if %errorLevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
if not exist "%~dp0TeacherApp.exe" (
    echo [ERROR] TeacherApp.exe was not found next to this script!
    pause
    exit /b 1
)
set "APP_DIR=%LOCALAPPDATA%\iCademiaTeacher"
taskkill /f /im TeacherApp.exe >nul 2>&1
if not exist "%APP_DIR%" mkdir "%APP_DIR%"
netsh advfirewall firewall delete rule name="iCademia_Teacher_TCP" >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Teacher_TCP" dir=in action=allow protocol=TCP localport=44557 profile=any >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Teacher_UDP" dir=in action=allow protocol=UDP localport=44555 profile=any >nul 2>&1
copy /y "%~dp0TeacherApp.exe" "%APP_DIR%\" >nul
start "" "%APP_DIR%\TeacherApp.exe"
exit
