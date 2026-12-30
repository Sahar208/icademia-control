@echo off
chcp 65001 > nul
net session >nul 2>&1
if %errorLevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
rem SHA-256 of "iCademiA|<code>". The release build puts here the code from the UNINSTALL_CODE secret (without it: the old code).
set "CODE_SHA=443bbf648f4b6a797add4733d1e906a3c64810c2d9c02053af8198bd4ad96d22"
rem Optional: uninstall.bat <code>   (from an administrator window, no questions asked)
set "PIN=%~1"
if not defined PIN for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.Interaction]::InputBox('Enter iCademiA uninstall code:','iCademiA Control')"`) do set "PIN=%%A"
if "%PIN%"=="" exit /b
powershell -NoProfile -Command "$h=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes('iCademiA|'+$env:PIN))).Replace('-',''); if($h -ne $env:CODE_SHA){exit 1}" >nul 2>&1
if errorlevel 1 (
    if not "%~1"=="" echo Wrong code!& exit /b 1
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('Wrong code!','iCademiA Control')"
    exit /b
)
rem The guard first, so it cannot bring the agent back. Decoded script: see installers/README.md
powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnAAoARwBlAHQALQBTAGMAaABlAGQAdQBsAGUAZABUAGEAcwBrACAAfAAgAFcAaABlAHIAZQAtAE8AYgBqAGUAYwB0ACAAewAgACQAXwAuAFQAYQBzAGsATgBhAG0AZQAgAC0AbQBhAHQAYwBoACAAJwBeAGkAQwBhAGQAZQBtAGkAYQAoAEcAdQBhAHIAZAB8AFcAYQB0AGMAaABkAG8AZwApACcAIAB9ACAAfAAgAFUAbgByAGUAZwBpAHMAdABlAHIALQBTAGMAaABlAGQAdQBsAGUAZABUAGEAcwBrACAALQBDAG8AbgBmAGkAcgBtADoAJABmAGEAbABzAGUACgBSAGUAbQBvAHYAZQAtAEkAdABlAG0AIAAoAEoAbwBpAG4ALQBQAGEAdABoACAAJABlAG4AdgA6AFAAcgBvAGcAcgBhAG0ARgBpAGwAZQBzACAAJwBpAEMAYQBkAGUAbQBpAEEAJwApACAALQBSAGUAYwB1AHIAcwBlACAALQBGAG8AcgBjAGUACgA= >nul 2>&1
schtasks /delete /tn "iCademiaGuard" /f >nul 2>&1
schtasks /delete /tn "iCademiaWatchdog" /f >nul 2>&1
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match 'icad_upd_' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
taskkill /f /im StudentAgent.exe >nul 2>&1
timeout /t 1 >nul
taskkill /f /im StudentAgent.exe >nul 2>&1
rem Undo the lock/exam restrictions if the agent was removed in the middle of one. Decoded script: see installers/README.md
powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnAAoAIwAgAGcAaQB2AGUAIABiAGEAYwBrACAAdABoAGUAIABXAGkAbgBkAG8AdwBzACAAcwBlAHQAdABpAG4AZwBzACAAdABoAGUAIABhAGcAZQBuAHQAIABjAGgAYQBuAGcAZQBkACAAdwBoAGkAbABlACAAdABoAGUAIABzAGMAcgBlAGUAbgAgAHcAYQBzACAAbABvAGMAawBlAGQAIABvAHIAIABpAG4AIABhAG4AIABlAHgAYQBtAAoAJABmAG8AdQBuAGQAIAA9ACAAJABmAGEAbABzAGUACgBmAG8AcgBlAGEAYwBoACgAJABoACAAaQBuACAARwBlAHQALQBDAGgAaQBsAGQASQB0AGUAbQAgAFIAZQBnAGkAcwB0AHIAeQA6ADoASABLAEUAWQBfAFUAUwBFAFIAUwApAHsACgAgACAAJABoAGkAdgBlACAAPQAgACcAUgBlAGcAaQBzAHQAcgB5ADoAOgAnACAAKwAgACQAaAAuAE4AYQBtAGUACgAgACAAJABiAGsAIAA9ACAAKABHAGUAdAAtAEkAdABlAG0AUAByAG8AcABlAHIAdAB5ACAAIgAkAGgAaQB2AGUAXABTAG8AZgB0AHcAYQByAGUAXABpAEMAYQBkAGUAbQBpAEEAIgApAC4AUABvAGwAaQBjAHkAQgBhAGMAawB1AHAACgAgACAAaQBmACgALQBuAG8AdAAgACQAYgBrACkAewAgAGMAbwBuAHQAaQBuAHUAZQAgAH0ACgAgACAAJABmAG8AdQBuAGQAIAA9ACAAJAB0AHIAdQBlAAoAIAAgAGYAbwByAGUAYQBjAGgAKAAkAGUAIABpAG4AIAAoAEMAbwBuAHYAZQByAHQARgByAG8AbQAtAEoAcwBvAG4AIAAkAGIAawApAC4AUABTAE8AYgBqAGUAYwB0AC4AUAByAG8AcABlAHIAdABpAGUAcwApAHsACgAgACAAIAAgACQAaQAgAD0AIAAkAGUALgBOAGEAbQBlAC4ATABhAHMAdABJAG4AZABlAHgATwBmACgAJwB8ACcAKQAKACAAIAAgACAAJABrAGUAeQAgAD0AIAAkAGgAaQB2AGUAIAArACAAJwBcACcAIAArACAAJABlAC4ATgBhAG0AZQAuAFMAdQBiAHMAdAByAGkAbgBnACgAMAAsACAAJABpACkACgAgACAAIAAgACQAbgBhAG0AZQAgAD0AIAAkAGUALgBOAGEAbQBlAC4AUwB1AGIAcwB0AHIAaQBuAGcAKAAkAGkAIAArACAAMQApAAoAIAAgACAAIABpAGYAKAAkAG4AdQBsAGwAIAAtAGUAcQAgACQAZQAuAFYAYQBsAHUAZQApAHsAIABSAGUAbQBvAHYAZQAtAEkAdABlAG0AUAByAG8AcABlAHIAdAB5ACAALQBQAGEAdABoACAAJABrAGUAeQAgAC0ATgBhAG0AZQAgACQAbgBhAG0AZQAgAH0AIABlAGwAcwBlACAAewAgAFMAZQB0AC0ASQB0AGUAbQBQAHIAbwBwAGUAcgB0AHkAIAAtAFAAYQB0AGgAIAAkAGsAZQB5ACAALQBOAGEAbQBlACAAJABuAGEAbQBlACAALQBWAGEAbAB1AGUAIAAkAGUALgBWAGEAbAB1AGUAIAB9AAoAIAAgAH0ACgAgACAAUgBlAG0AbwB2AGUALQBJAHQAZQBtACAAIgAkAGgAaQB2AGUAXABTAG8AZgB0AHcAYQByAGUAXABpAEMAYQBkAGUAbQBpAEEAIgAgAC0AUgBlAGMAdQByAHMAZQAgAC0ARgBvAHIAYwBlAAoAfQAKACMAIAB0AGgAZQAgAHQAYQBzAGsAYgBhAHIAIAB3AGEAcwAgAGgAaQBkAGQAZQBuACAAdABvAG8AOwAgAFcAaQBuAGQAbwB3AHMAIABzAHQAYQByAHQAcwAgAGUAeABwAGwAbwByAGUAcgAgAGEAZwBhAGkAbgAgAGIAeQAgAGkAdABzAGUAbABmACwAIAB3AGkAdABoACAAdABoAGUAIAB0AGEAcwBrAGIAYQByAAoAaQBmACgAJABmAG8AdQBuAGQAKQB7ACAAUwB0AG8AcAAtAFAAcgBvAGMAZQBzAHMAIAAtAE4AYQBtAGUAIABlAHgAcABsAG8AcgBlAHIAIAAtAEYAbwByAGMAZQAgAH0ACgA= >nul 2>&1
reg delete "HKLM\Software\Microsoft\Windows\CurrentVersion\Run" /v "iCademiaStudentAgent" /f >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "iCademiaStudentAgent" /f >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Student_App" >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Student_TCP" >nul 2>&1
netsh advfirewall firewall delete rule name="iCademia_Student_UDP" >nul 2>&1
timeout /t 1 >nul
rd /s /q "%PUBLIC%\iCademiaAgent" >nul 2>&1
if not "%~1"=="" exit /b 0
powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('iCademiA was removed successfully.','iCademiA Control')"
exit /b
