@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$escritorio = [Environment]::GetFolderPath('Desktop');" ^
  "$lnk = $ws.CreateShortcut((Join-Path $escritorio 'C21 Nova.lnk'));" ^
  "$lnk.TargetPath = '%~dp0iniciar.bat';" ^
  "$lnk.WorkingDirectory = '%~dp0';" ^
  "$lnk.IconLocation = '%~dp0herramienta.ico,0';" ^
  "$lnk.Description = 'Herramienta Marketplace - Century 21 Nova';" ^
  "$lnk.Save();" ^
  "Write-Host 'Acceso directo creado en el escritorio: C21 Nova'"
pause
