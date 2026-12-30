# Installers

`install_silent.bat`, `install_teacher.bat` and `uninstall.bat` run an embedded PowerShell script (`-EncodedCommand`, UTF-16LE base64) so quoting survives cmd. Readable copies are below. To change one, edit it here, then re-encode:

```
python3 -c "import sys,base64;print(base64.b64encode(open(sys.argv[1]).read().encode('utf-16-le')).decode())" script.ps1
```

Reinstalling over a running copy works like uninstall.bat followed by a fresh install: the watchdog task goes first, leftover `icad_upd_*.bat` update scripts are stopped (they keep killing the app for minutes), the app is killed until it is really gone, and the student data folder is emptied except the student's name and classes. The new exe is copied with retries and checked byte-for-byte; if it can't be replaced, or the agent doesn't start, the installer says so instead of finishing silently.

Firewall: like Veyon, both installers allow the program itself (`iCademia_Student_App` / `iCademia_Teacher_App`) and first delete older inbound rules for that exe, because Windows creates block rules on its own and those win over any allow rule. The student also listens on Veyon's port (TCP 11100) when that rule exists and Veyon is not installed on the computer.

## Student (install_silent.bat)

```powershell
$ErrorActionPreference='SilentlyContinue'
$dir = Join-Path $env:PUBLIC 'iCademiaAgent'
# 1) watchdog first, so it cannot bring the old agent back while we work
Get-ScheduledTask | Where-Object { $_.TaskName -match 'iCademia|StudentAgent' } | Unregister-ScheduledTask -Confirm:$false
schtasks /delete /tn iCademiaWatchdog /f 2>&1 | Out-Null
# 2) leftover update scripts (they keep killing StudentAgent.exe for minutes), watchdog scripts, then the agent itself until it is really gone
for($i=0; $i -lt 20; $i++){
  Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(cmd|wscript|cscript)\.exe$' -and $_.CommandLine -match 'icad_upd_|iCademiaAgent\\watchdog' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  $p = Get-Process | Where-Object { $_.Name -match '^(StudentAgent|iCademia)' }
  if(-not $p){ break }
  $p | Stop-Process -Force
  Start-Sleep -Milliseconds 500
}
# 3) startup entries of every user
$runKeys = @('HKLM:\Software\Microsoft\Windows\CurrentVersion\Run','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run')
foreach($h in Get-ChildItem Registry::HKEY_USERS){ $runKeys += ('Registry::' + $h.Name + '\Software\Microsoft\Windows\CurrentVersion\Run') }
foreach($k in $runKeys){ if(Test-Path $k){ $p = Get-ItemProperty $k; foreach($n in $p.PSObject.Properties.Name){ if($n -match 'iCademia|StudentAgent|icad'){ Remove-ItemProperty -Path $k -Name $n } } } }
$su = @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Startup")
foreach($u in Get-ChildItem 'C:\Users'){ $su += (Join-Path $u.FullName 'AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup') }
foreach($d in $su){ if(Test-Path $d){ Get-ChildItem $d | Where-Object { $_.Name -match 'iCademia|StudentAgent' } | Remove-Item -Force } }
# 4) same clean slate as uninstall.bat, but keep the student's name and classes
$keep = @('assigned_classes.json','student_name.txt','name_locked.txt','teacher_ip.txt','pill_hidden.txt','pill_collapsed.txt')
if(Test-Path $dir){ Get-ChildItem $dir -Force | Where-Object { $keep -notcontains $_.Name } | Remove-Item -Recurse -Force }
```

## Guard against removal (install_silent.bat)

The agent and its updates live in `%PUBLIC%\iCademiaAgent`, which every user can write to (the agent updates itself without administrator rights), so a student can delete it. The installer therefore also puts a copy of the exe and `guard.vbs` in `%ProgramFiles%\iCademiA` (read-only for students) and registers the task `iCademiaGuard`. It runs as the signed-in user, at sign-in and every 2 minutes, also on battery. If the agent is not running it is started, and if its file is missing or broken it is copied back first; the copy then updates itself as usual.

Computers installed before this need the installer run once more: a normal update has no administrator rights to set it up. To remove everything, run `uninstall.bat` from the same package. An older `uninstall.bat` doesn't know the guard, and the agent comes back. Someone with administrator rights on the computer can always remove it.

```powershell
$ErrorActionPreference='Stop'
try {
$g = Join-Path $env:ProgramFiles 'iCademiA'
New-Item -ItemType Directory -Force $g | Out-Null
Copy-Item -Force (Join-Path $env:PUBLIC 'iCademiaAgent\StudentAgent.exe') $g
@'
On Error Resume Next
Set f = CreateObject("Scripting.FileSystemObject")
Set s = CreateObject("WScript.Shell")
c = f.GetParentFolderName(WScript.ScriptFullName) & "\StudentAgent.exe"
d = s.ExpandEnvironmentStrings("%PUBLIC%") & "\iCademiaAgent"
t = d & "\StudentAgent.exe"
Set l = GetObject("winmgmts:\\.\root\cimv2").ExecQuery("select * from Win32_Process where Name='StudentAgent.exe'")
If l.Count = 0 Then
  If Not f.FolderExists(d) Then f.CreateFolder d
  If Not f.FileExists(t) Then f.CopyFile c, t, True
  Err.Clear
  s.Run """" & t & """", 0, False
  If Err.Number <> 0 Then
    f.CopyFile c, t, True
    s.Run """" & t & """", 0, False
  End If
End If
'@ | Set-Content -Encoding ASCII "$g\guard.vbs"
$a = New-ScheduledTaskAction -Execute "$env:windir\System32\wscript.exe" -Argument ('//B //Nologo "' + $g + '\guard.vbs"')
$t = (New-ScheduledTaskTrigger -AtLogOn), (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2))
$p = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Limited
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName iCademiaGuard -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
} catch { exit 1 }
```

## Remove the guard (uninstall.bat)

```powershell
$ErrorActionPreference='SilentlyContinue'
Get-ScheduledTask | Where-Object { $_.TaskName -match '^iCademia(Guard|Watchdog)' } | Unregister-ScheduledTask -Confirm:$false
Remove-Item (Join-Path $env:ProgramFiles 'iCademiA') -Recurse -Force
```

The uninstall code is checked against `CODE_SHA`. Set the repository secret `UNINSTALL_CODE` (8 characters or more) and the next release has that code; without it the code stays 0000.

## Teacher (install_teacher.bat)

```powershell
$ErrorActionPreference='SilentlyContinue'
Get-ScheduledTask | Where-Object { $_.TaskName -match 'iCademiaTeacher|TeacherApp' } | Unregister-ScheduledTask -Confirm:$false
for($i=0; $i -lt 20; $i++){
  Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^cmd\.exe$' -and $_.CommandLine -match 'icad_upd_' -and $_.CommandLine -match 'TeacherApp' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  $p = Get-Process | Where-Object { $_.Name -match '^TeacherApp' }
  if(-not $p){ break }
  $p | Stop-Process -Force
  Start-Sleep -Milliseconds 500
}
$runKeys = @('HKLM:\Software\Microsoft\Windows\CurrentVersion\Run','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run')
foreach($h in Get-ChildItem Registry::HKEY_USERS){ $runKeys += ('Registry::' + $h.Name + '\Software\Microsoft\Windows\CurrentVersion\Run') }
foreach($k in $runKeys){ if(Test-Path $k){ $p = Get-ItemProperty $k; foreach($n in $p.PSObject.Properties.Name){ if($n -match 'iCademiaTeacher|TeacherApp'){ Remove-ItemProperty -Path $k -Name $n } } } }
```

## Undo restrictions (uninstall.bat)

While a student screen is locked or in an exam the agent hides the taskbar, turns off Task Manager, the Run window and shut down / restart, and keeps the original values in `HKCU\Software\iCademiA`. After a reinstall the agent restores them by itself on start; uninstall.bat does it with this script.

```powershell
$ErrorActionPreference='SilentlyContinue'
# give back the Windows settings the agent changed while the screen was locked or in an exam
$found = $false
foreach($h in Get-ChildItem Registry::HKEY_USERS){
  $hive = 'Registry::' + $h.Name
  $bk = (Get-ItemProperty "$hive\Software\iCademiA").PolicyBackup
  if(-not $bk){ continue }
  $found = $true
  foreach($e in (ConvertFrom-Json $bk).PSObject.Properties){
    $i = $e.Name.LastIndexOf('|')
    $key = $hive + '\' + $e.Name.Substring(0, $i)
    $name = $e.Name.Substring($i + 1)
    if($null -eq $e.Value){ Remove-ItemProperty -Path $key -Name $name } else { Set-ItemProperty -Path $key -Name $name -Value $e.Value }
  }
  Remove-Item "$hive\Software\iCademiA" -Recurse -Force
}
# the taskbar was hidden too; Windows starts explorer again by itself, with the taskbar
if($found){ Stop-Process -Name explorer -Force }
```
