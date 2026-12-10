@echo off
rem Сборка ZapretControl.exe и установщика NSIS.
rem Нужны: Python 3.10+ (python в PATH) и NSIS (makensis).
setlocal
cd /d "%~dp0.."

echo == 1/3: установка PyInstaller ==
python -m pip install --upgrade pyinstaller || goto :error

echo == 2/3: сборка ZapretControl.exe ==
python -m PyInstaller --noconfirm --clean ZapretControl.spec || goto :error

echo == 3/3: установщик NSIS ==
set "MAKENSIS=makensis"
where makensis >nul 2>nul || set "MAKENSIS=%PROGRAMFILES(X86)%\NSIS\makensis.exe"
if not exist "%MAKENSIS%" if /i "%MAKENSIS%"=="makensis" (
    where makensis >nul 2>nul || (
        echo.
        echo NSIS не найден. Установите его с https://nsis.sourceforge.io/Download
        echo и запустите: "C:\Program Files (x86)\NSIS\makensis.exe" installer\zapretcontrol.nsi
        goto :done
    )
)
"%MAKENSIS%" installer\zapretcontrol.nsi || goto :error

:done
echo.
echo Готово:
echo   dist\ZapretControl\ZapretControl.exe
echo   dist\ZapretControl-Setup-1.1.0.exe
exit /b 0

:error
echo.
echo Сборка не удалась (код %ERRORLEVEL%).
exit /b 1
