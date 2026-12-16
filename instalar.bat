@echo off
setlocal EnableExtensions
title Instalador - Herramienta C21 Nova

echo ==================================================
echo    INSTALADOR - Herramienta Marketplace C21 Nova
echo ==================================================
echo.

set "DEST=%USERPROFILE%\Desktop\nova\century21nova\herramienta_web"

REM Modo A: se ejecuta desde adentro de la carpeta del proyecto
if exist "%~dp0app.py" set "DEST=%~dp0" & goto :python_check

REM Modo B: ya existe instalacion previa -> solo verifica
if exist "%DEST%\app.py" (
    echo Ya existe una instalacion en:
    echo    %DEST%
    echo Se van a verificar los modulos y el icono.
    set "DEST=%DEST%\"
    goto :python_check
)

REM Modo C: instalacion desde cero
echo [1/4] Descargando el programa desde GitHub...
mkdir "%USERPROFILE%\Desktop\nova\century21nova" 2>nul
pushd "%TEMP%"
curl -L -o c21nova.zip https://github.com/PabloDavidMoya/herramienta-c21nova/archive/refs/heads/main.zip
if errorlevel 1 (
    echo ERROR: fallo la descarga. Revisa tu internet y volve a intentar.
    popd
    pause
    exit /b 1
)
if exist c21nova-main rmdir /s /q c21nova-main
tar -xf c21nova.zip
del /q c21nova.zip
popd
robocopy "%TEMP%\c21nova-main" "%DEST%" /e /move /njh /njs /ndl /np >nul
rmdir /q "%TEMP%\c21nova-main" 2>nul
set "DEST=%DEST%\"
echo    Instalado en: %DEST%

:python_check
echo.
echo [2/4] Verificando Python...
python --version >nul 2>nul
if not errorlevel 1 goto :pip_install

where winget >nul 2>nul
if errorlevel 1 goto :winget_falta

echo    No esta instalado. Instalando Python (puede tardar unos minutos)...
winget install --id Python.Python.3.12 --silent --accept-source-agreements --accept-package-agreements
call :refrescar_path
python --version >nul 2>nul
if not errorlevel 1 goto :pip_install

for %%d in ("%LOCALAPPDATA%\Programs\Python\Python312" "%LOCALAPPDATA%\Programs\Python\Python313" "%LOCALAPPDATA%\Programs\Python\Python311") do (
    if exist "%%~d\python.exe" set "PATH=%PATH%;%%~d;%%~d\Scripts"
)
python --version >nul 2>nul
if not errorlevel 1 goto :pip_install

echo ERROR: Python se instalo pero no responde.
echo Cerra esta ventana, abri una nueva y volve a ejecutar instalar.bat
pause
exit /b 1

:winget_falta
echo No se encontro winget en esta PC.
start https://www.python.org/downloads/
echo Instala Python desde la pagina que se abrio marcando "Add Python to PATH",
echo y despues volve a ejecutar instalar.bat
pause
exit /b 1

:pip_install
echo.
echo [3/4] Instalando modulos de Python...
cd /d "%DEST%"
python -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo ERROR: fallo la instalacion de modulos. Revisa el mensaje de arriba.
    pause
    exit /b 1
)
echo    Flask y requests listos.

echo.
echo [4/4] Creando icono en el escritorio...
call :acceso

echo.
echo ==================================================
echo    LISTO! La herramienta quedo instalada en:
echo    %DEST%
echo    Usala con el icono "C21 Nova" del escritorio
echo ==================================================
choice /c SN /n /m "Abrir la herramienta ahora? [S/N] "
if errorlevel 2 goto :fin
start "" "%DEST%iniciar.bat"

:fin
endlocal
exit /b 0

:refrescar_path
set "NP="
set "NP2="
for /f "skip=2 tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do if /i "%%a"=="REG_EXPAND_SZ" set "NP=%%b"
for /f "skip=2 tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do if /i "%%a"=="REG_SZ" set "NP2=%%b"
if not defined NP2 for /f "skip=2 tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do if /i "%%a"=="REG_EXPAND_SZ" set "NP2=%%b"
if defined NP set "PATH=%NP%"
if defined NP2 set "PATH=%PATH%;%NP2%"
exit /b

:acceso
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$escritorio = [Environment]::GetFolderPath('Desktop');" ^
  "$lnk = $ws.CreateShortcut((Join-Path $escritorio 'C21 Nova.lnk'));" ^
  "$lnk.TargetPath = '%DEST%iniciar.bat';" ^
  "$lnk.WorkingDirectory = '%DEST%';" ^
  "$lnk.IconLocation = '%DEST%herramienta.ico,0';" ^
  "$lnk.Description = 'Herramienta Marketplace - Century 21 Nova';" ^
  "$lnk.Save();"
exit /b
