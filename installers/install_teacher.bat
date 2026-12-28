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
rem Stops TeacherApp (and any leftover update script that keeps killing it) until it is really gone. Decoded script: see installers/README.md
powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnAAoARwBlAHQALQBTAGMAaABlAGQAdQBsAGUAZABUAGEAcwBrACAAfAAgAFcAaABlAHIAZQAtAE8AYgBqAGUAYwB0ACAAewAgACQAXwAuAFQAYQBzAGsATgBhAG0AZQAgAC0AbQBhAHQAYwBoACAAJwBpAEMAYQBkAGUAbQBpAGEAVABlAGEAYwBoAGUAcgB8AFQAZQBhAGMAaABlAHIAQQBwAHAAJwAgAH0AIAB8ACAAVQBuAHIAZQBnAGkAcwB0AGUAcgAtAFMAYwBoAGUAZAB1AGwAZQBkAFQAYQBzAGsAIAAtAEMAbwBuAGYAaQByAG0AOgAkAGYAYQBsAHMAZQAKAGYAbwByACgAJABpAD0AMAA7ACAAJABpACAALQBsAHQAIAAyADAAOwAgACQAaQArACsAKQB7AAoAIAAgAEcAZQB0AC0AQwBpAG0ASQBuAHMAdABhAG4AYwBlACAAVwBpAG4AMwAyAF8AUAByAG8AYwBlAHMAcwAgAHwAIABXAGgAZQByAGUALQBPAGIAagBlAGMAdAAgAHsAIAAkAF8ALgBOAGEAbQBlACAALQBtAGEAdABjAGgAIAAnAF4AYwBtAGQAXAAuAGUAeABlACQAJwAgAC0AYQBuAGQAIAAkAF8ALgBDAG8AbQBtAGEAbgBkAEwAaQBuAGUAIAAtAG0AYQB0AGMAaAAgACcAaQBjAGEAZABfAHUAcABkAF8AJwAgAC0AYQBuAGQAIAAkAF8ALgBDAG8AbQBtAGEAbgBkAEwAaQBuAGUAIAAtAG0AYQB0AGMAaAAgACcAVABlAGEAYwBoAGUAcgBBAHAAcAAnACAAfQAgAHwAIABGAG8AcgBFAGEAYwBoAC0ATwBiAGoAZQBjAHQAIAB7ACAAUwB0AG8AcAAtAFAAcgBvAGMAZQBzAHMAIAAtAEkAZAAgACQAXwAuAFAAcgBvAGMAZQBzAHMASQBkACAALQBGAG8AcgBjAGUAIAB9AAoAIAAgACQAcAAgAD0AIABHAGUAdAAtAFAAcgBvAGMAZQBzAHMAIAB8ACAAVwBoAGUAcgBlAC0ATwBiAGoAZQBjAHQAIAB7ACAAJABfAC4ATgBhAG0AZQAgAC0AbQBhAHQAYwBoACAAJwBeAFQAZQBhAGMAaABlAHIAQQBwAHAAJwAgAH0ACgAgACAAaQBmACgALQBuAG8AdAAgACQAcAApAHsAIABiAHIAZQBhAGsAIAB9AAoAIAAgACQAcAAgAHwAIABTAHQAbwBwAC0AUAByAG8AYwBlAHMAcwAgAC0ARgBvAHIAYwBlAAoAIAAgAFMAdABhAHIAdAAtAFMAbABlAGUAcAAgAC0ATQBpAGwAbABpAHMAZQBjAG8AbgBkAHMAIAA1ADAAMAAKAH0ACgAkAHIAdQBuAEsAZQB5AHMAIAA9ACAAQAAoACcASABLAEwATQA6AFwAUwBvAGYAdAB3AGEAcgBlAFwATQBpAGMAcgBvAHMAbwBmAHQAXABXAGkAbgBkAG8AdwBzAFwAQwB1AHIAcgBlAG4AdABWAGUAcgBzAGkAbwBuAFwAUgB1AG4AJwAsACcASABLAEwATQA6AFwAUwBvAGYAdAB3AGEAcgBlAFwAVwBPAFcANgA0ADMAMgBOAG8AZABlAFwATQBpAGMAcgBvAHMAbwBmAHQAXABXAGkAbgBkAG8AdwBzAFwAQwB1AHIAcgBlAG4AdABWAGUAcgBzAGkAbwBuAFwAUgB1AG4AJwApAAoAZgBvAHIAZQBhAGMAaAAoACQAaAAgAGkAbgAgAEcAZQB0AC0AQwBoAGkAbABkAEkAdABlAG0AIABSAGUAZwBpAHMAdAByAHkAOgA6AEgASwBFAFkAXwBVAFMARQBSAFMAKQB7ACAAJAByAHUAbgBLAGUAeQBzACAAKwA9ACAAKAAnAFIAZQBnAGkAcwB0AHIAeQA6ADoAJwAgACsAIAAkAGgALgBOAGEAbQBlACAAKwAgACcAXABTAG8AZgB0AHcAYQByAGUAXABNAGkAYwByAG8AcwBvAGYAdABcAFcAaQBuAGQAbwB3AHMAXABDAHUAcgByAGUAbgB0AFYAZQByAHMAaQBvAG4AXABSAHUAbgAnACkAIAB9AAoAZgBvAHIAZQBhAGMAaAAoACQAawAgAGkAbgAgACQAcgB1AG4ASwBlAHkAcwApAHsAIABpAGYAKABUAGUAcwB0AC0AUABhAHQAaAAgACQAawApAHsAIAAkAHAAIAA9ACAARwBlAHQALQBJAHQAZQBtAFAAcgBvAHAAZQByAHQAeQAgACQAawA7ACAAZgBvAHIAZQBhAGMAaAAoACQAbgAgAGkAbgAgACQAcAAuAFAAUwBPAGIAagBlAGMAdAAuAFAAcgBvAHAAZQByAHQAaQBlAHMALgBOAGEAbQBlACkAewAgAGkAZgAoACQAbgAgAC0AbQBhAHQAYwBoACAAJwBpAEMAYQBkAGUAbQBpAGEAVABlAGEAYwBoAGUAcgB8AFQAZQBhAGMAaABlAHIAQQBwAHAAJwApAHsAIABSAGUAbQBvAHYAZQAtAEkAdABlAG0AUAByAG8AcABlAHIAdAB5ACAALQBQAGEAdABoACAAJABrACAALQBOAGEAbQBlACAAJABuACAAfQAgAH0AIAB9ACAAfQAKAA== >nul 2>&1
if not exist "%APP_DIR%" mkdir "%APP_DIR%"
rem Like Veyon: allow the program itself. First remove its old rules, because Windows creates block rules by itself and they win over any allow rule.
netsh advfirewall firewall delete rule name=all dir=in program="%APP_DIR%\TeacherApp.exe" >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Teacher_App" >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Teacher_App" dir=in action=allow program="%APP_DIR%\TeacherApp.exe" enable=yes profile=any >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Teacher_TCP" >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Teacher_TCP" dir=in action=allow protocol=TCP localport=44557 profile=any >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Teacher_UDP" >nul 2>&1
netsh advfirewall firewall add rule name="iCademia_Teacher_UDP" dir=in action=allow protocol=UDP localport=44555 profile=any >nul 2>&1
set "COPIED="
for /l %%i in (1,1,15) do if not defined COPIED (
    copy /y "%~dp0TeacherApp.exe" "%APP_DIR%\TeacherApp.exe" >nul 2>&1 && fc /b "%~dp0TeacherApp.exe" "%APP_DIR%\TeacherApp.exe" >nul 2>&1 && set "COPIED=1"
    if not defined COPIED (
        taskkill /f /im TeacherApp.exe >nul 2>&1
        timeout /t 1 >nul
    )
)
if not defined COPIED (
    echo [ERROR] Could not replace "%APP_DIR%\TeacherApp.exe" - the old file is still locked.
    echo         Restart the computer and run this installer again.
    pause
    exit /b 1
)
rem Desktop shortcut for all users (also when setup runs elevated as another user)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('CommonDesktopDirectory')+'\iCademiA Teacher.lnk');$s.TargetPath=$env:APP_DIR+'\TeacherApp.exe';$s.WorkingDirectory=$env:APP_DIR;$s.Save()" >nul 2>&1
start "" "%APP_DIR%\TeacherApp.exe"
exit
