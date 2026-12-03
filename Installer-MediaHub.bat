@echo off
setlocal EnableExtensions
title Installation de MediaHub
cd /d "%~dp0"
set "INSTDIR=%LOCALAPPDATA%\Programs\MediaHub"
set "SRC=%~dp0"
set "FLAG=%TEMP%\mediahub_install.flag"

echo.
echo   ------------------------------------------------------------
echo    INSTALLATION DE MEDIAHUB
echo    Tous vos medias. Un seul endroit.
echo.
echo    Dossier d'installation :
echo    %INSTDIR%
echo    Aucun droit administrateur n'est necessaire.
echo   ------------------------------------------------------------
echo.
pause

if exist "%SRC%_splash.ps1" (
  start "" /b powershell -NoProfile -ExecutionPolicy Bypass -File "%SRC%_splash.ps1"
)

set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
  echo   Python n'est pas installe. Tentative d'installation automatique...
  where winget >nul 2>&1
  if errorlevel 1 goto MANUEL
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  where py >nul 2>&1 && set "PY=py -3"
  if not defined PY where python >nul 2>&1 && set "PY=python"
  if not defined PY goto MANUEL
)

echo.
echo   [1/6] Preparation des composants (quelques minutes)...
%PY% -m pip install --upgrade --quiet --disable-pip-version-check pip
%PY% -m pip install --quiet --disable-pip-version-check PySide6 pyinstaller
%PY% -c "import PySide6" >nul 2>&1
if errorlevel 1 (
  echo   Echec du telechargement des composants. Verifiez la connexion Internet.
  goto ECHEC
)

echo   [2/6] Construction de l'application...
rmdir /s /q "%SRC%build" 2>nul
rmdir /s /q "%SRC%dist" 2>nul
%PY% -m PyInstaller --noconfirm --clean --windowed --name MediaHub ^
  --icon "%SRC%MediaHub.ico" ^
  --add-data "%SRC%MediaHub.ico;." --add-data "%SRC%logo.png;." ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick3D ^
  --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization ^
  --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml ^
  --exclude-module tkinter --exclude-module numpy --exclude-module PIL ^
  "%SRC%MediaHub.pyw" >"%TEMP%\mediahub_build.log" 2>&1
if not exist "%SRC%dist\MediaHub\MediaHub.exe" (
  echo   La construction a echoue. Details : %TEMP%\mediahub_build.log
  goto ECHEC
)

echo   [3/6] Installation des fichiers...
if exist "%INSTDIR%" rmdir /s /q "%INSTDIR%"
mkdir "%INSTDIR%" 2>nul
xcopy /e /i /q /y "%SRC%dist\MediaHub" "%INSTDIR%" >nul
copy /y "%SRC%MediaHub.ico" "%INSTDIR%\MediaHub.ico" >nul
copy /y "%SRC%logo.png" "%INSTDIR%\logo.png" >nul
if exist "%SRC%LISEZ-MOI.txt" copy /y "%SRC%LISEZ-MOI.txt" "%INSTDIR%\LISEZ-MOI.txt" >nul

echo   [4/6] Creation du desinstalleur...
rem  Le desinstalleur est ecrit UNIQUEMENT dans le dossier d'installation.
rem  Il ne peut donc jamais effacer vos fichiers sources par erreur.
> "%INSTDIR%\Desinstaller-MediaHub.bat" echo @echo off
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo title Desinstallation de MediaHub
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo set "CIBLE=%%~dp0"
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo if /i not "%%CIBLE%%"=="%INSTDIR%\" ^(echo Ce desinstalleur ne doit etre lance que depuis %INSTDIR% ^& pause ^& exit /b^)
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo echo.
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo echo   Desinstallation de MediaHub.
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo echo   Vos photos et videos ne sont PAS concernees.
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo choice /c ON /n /m "   Continuer ? (O/N) "
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo if errorlevel 2 exit /b
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo taskkill /im MediaHub.exe /f ^>nul 2^>^&1
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo del /q "%%USERPROFILE%%\Desktop\MediaHub.lnk" 2^>nul
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo del /q "%%APPDATA%%\Microsoft\Windows\Start Menu\Programs\MediaHub.lnk" 2^>nul
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MediaHub" /f ^>nul 2^>^&1
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo choice /c ON /n /m "   Supprimer aussi l'index et les favoris ? (O/N) "
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo if not errorlevel 2 rmdir /s /q "%%APPDATA%%\MediaHub" 2^>nul
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo echo   MediaHub a ete desinstalle.
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo pause
>> "%INSTDIR%\Desinstaller-MediaHub.bat" echo start /b "" cmd /c timeout /t 2 /nobreak ^>nul ^& rmdir /s /q "%INSTDIR%"

echo   [5/6] Creation des raccourcis...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$w=New-Object -ComObject WScript.Shell;" ^
 "$t='%INSTDIR%\MediaHub.exe';" ^
 "foreach($p in @([Environment]::GetFolderPath('Desktop'),(Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))){" ^
 "  $s=$w.CreateShortcut((Join-Path $p 'MediaHub.lnk'));" ^
 "  $s.TargetPath=$t; $s.WorkingDirectory='%INSTDIR%';" ^
 "  $s.IconLocation='%INSTDIR%\MediaHub.ico,0';" ^
 "  $s.Description='Tous vos medias. Un seul endroit.'; $s.Save() }"

echo   [6/6] Enregistrement dans la liste des applications...
set "RK=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MediaHub"
reg add "%RK%" /f /v DisplayName /t REG_SZ /d "MediaHub - Photos et videos" >nul
reg add "%RK%" /f /v DisplayIcon /t REG_SZ /d "%INSTDIR%\MediaHub.ico" >nul
reg add "%RK%" /f /v DisplayVersion /t REG_SZ /d "1.1" >nul
reg add "%RK%" /f /v Publisher /t REG_SZ /d "MediaHub" >nul
reg add "%RK%" /f /v InstallLocation /t REG_SZ /d "%INSTDIR%" >nul
reg add "%RK%" /f /v UninstallString /t REG_SZ /d "\"%INSTDIR%\Desinstaller-MediaHub.bat\"" >nul
reg add "%RK%" /f /v NoModify /t REG_DWORD /d 1 >nul

rmdir /s /q "%SRC%build" 2>nul
rmdir /s /q "%SRC%dist" 2>nul
del /q "%SRC%MediaHub.spec" 2>nul
del /q "%FLAG%" 2>nul

echo.
echo   ------------------------------------------------------------
echo    INSTALLATION TERMINEE
echo.
echo    - Icone MediaHub sur le Bureau et dans le menu Demarrer
echo    - Application autonome : ni Python ni Internet necessaires
echo    - Desinstallation : Parametres ^> Applications ^> MediaHub
echo.
echo    Ce dossier source ne contient aucun desinstalleur :
echo    il ne peut plus etre efface par erreur.
echo   ------------------------------------------------------------
echo.
choice /c ON /n /m "   Lancer MediaHub maintenant ? (O/N) "
if errorlevel 2 goto FIN
start "" "%INSTDIR%\MediaHub.exe"
goto FIN

:MANUEL
del /q "%FLAG%" 2>nul
echo.
echo   Installation automatique impossible.
echo   Installez Python en cochant "Add python.exe to PATH", puis relancez.
pause
start "" https://www.python.org/downloads/windows/
exit /b 1

:ECHEC
del /q "%FLAG%" 2>nul
pause
exit /b 1

:FIN
del /q "%FLAG%" 2>nul
endlocal
