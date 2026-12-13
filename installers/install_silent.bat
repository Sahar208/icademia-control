@echo off
chcp 65001 > nul
title Installing iCademiA StudentAgent v29
rem Optional: install_silent.bat 10.37.243.5   (teacher IP, helps when teacher and student are on different networks)
net session >nul 2>&1
if %errorLevel% neq 0 (
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%~1' -Verb RunAs"
    )
    exit /b
)
echo ====================================================
echo   Installing iCademiA StudentAgent v29...
echo ====================================================

if not exist "%~dp0StudentAgent.exe" (
    echo [ERROR] StudentAgent.exe was not found next to this script!
    pause
    exit /b 1
)

taskkill /f /im StudentAgent.exe >nul 2>&1
timeout /t 1 >nul

netsh advfirewall firewall delete rule name="iCademia_Student_TCP" >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Student_UDP" >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Student_TCP" dir=in action=allow protocol=TCP localport=44557 profile=any >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Student_UDP" dir=in action=allow protocol=UDP localport=44556 profile=any >nul 2>&1

set "TARGET_DIR=%PUBLIC%\iCademiaAgent"
if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

if not "%~1"=="" echo %~1>>"%TARGET_DIR%\teacher_ip.txt"

copy /y "%~dp0StudentAgent.exe" "%TARGET_DIR%\StudentAgent.exe" > nul
reg delete "HKLM\Software\Microsoft\Windows\CurrentVersion\Run" /v "iCademiaStudentAgent" /f >nul 2>&1
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "iCademiaStudentAgent" /t REG_SZ /d "\"%TARGET_DIR%\StudentAgent.exe\"" /f > nul

start "" "%TARGET_DIR%\StudentAgent.exe"
echo [OK] StudentAgent v29 installed and running!
timeout /t 2 > nul
exit /b 0
