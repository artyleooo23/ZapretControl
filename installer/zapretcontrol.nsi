; ZapretControl — установщик для Windows (Nullsoft Scriptable Install System)
; Сборка:  makensis /DPRODUCT_VERSION=1.1.0 zapretcontrol.nsi
; Требует: dist\ZapretControl\ZapretControl.exe (PyInstaller onedir, см. build_windows.cmd)

Unicode true
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "nsDialogs.nsh"

!ifndef PRODUCT_VERSION
  !define PRODUCT_VERSION "1.1.0"
!endif

!define APP_NAME "ZapretControl"
!define APP_EXE "ZapretControl.exe"
!define APP_PUBLISHER "ZapretControl"
!define APP_URL "https://github.com/bol-van/zapret"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"
!define DIST_DIR "..\dist\ZapretControl"
!define DEFAULT_ZAPRET_DIR "C:\zapret"

Var ZAPRET_DIR
Var ZAPRET_DIR_FIELD

Name "${APP_NAME} ${PRODUCT_VERSION}"
BrandingText "${APP_NAME} ${PRODUCT_VERSION}"
OutFile "..\dist\ZapretControl-Setup-${PRODUCT_VERSION}.exe"
InstallDir "$PROGRAMFILES64\${APP_NAME}"
InstallDirRegKey HKLM "Software\${APP_NAME}" "InstallDir"
RequestExecutionLevel admin
ShowInstDetails show
ShowUninstDetails show

VIProductVersion "1.1.0.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "FileDescription" "Менеджер zapret: домены, приложения, стратегии"
VIAddVersionKey "FileVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "ProductVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "LegalCopyright" "ZapretControl"

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Запустить ${APP_NAME}"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\README.md"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Открыть README"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!define MUI_WELCOMEPAGE_TITLE "Установка ${APP_NAME}"
!define MUI_WELCOMEPAGE_TEXT "ZapretControl управляет zapret-discord-youtube и zapret для Linux: домены и поддомены, профили приложений, стратегии и служба.$\r$\n$\r$\nПрограмма не содержит сам zapret: на следующем шаге укажите папку, в которой zapret будет работать постоянно."

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\LICENSE.txt"
!insertmacro MUI_PAGE_DIRECTORY
Page custom ZapretPathPageShow ZapretPathPageLeave
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Russian"
!insertmacro MUI_LANGUAGE "English"

; ---------------------------------------------------------------------------
Section "ZapretControl (обязательно)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  SetOverwrite try

  !if /FileExists "${DIST_DIR}\${APP_EXE}"
    File /r "${DIST_DIR}\*.*"
  !else
    !error "Не найден ${DIST_DIR}\${APP_EXE}. Сначала соберите программу: build_windows.cmd"
  !endif

  File "..\README.md"
  File "..\LICENSE.txt"

  ; Папка постоянной работы zapret (выбрана на странице «Куда поставить zapret?»)
  ${If} $ZAPRET_DIR == ""
    StrCpy $ZAPRET_DIR "${DEFAULT_ZAPRET_DIR}"
  ${EndIf}
  CreateDirectory "$ZAPRET_DIR"
  WriteRegStr HKLM "SOFTWARE\ZapretControl" "ZapretDir" "$ZAPRET_DIR"
  WriteINIStr "$INSTDIR\zapret-path.ini" "zapret" "dir" "$ZAPRET_DIR"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\${APP_NAME}" "InstallDir" "$INSTDIR"

  WriteRegStr HKLM "${UNINST_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${UNINST_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKLM "${UNINST_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKLM "${UNINST_KEY}" "URLInfoAbout" "${APP_URL}"
  WriteRegStr HKLM "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegStr HKLM "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINST_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegStr HKLM "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKLM "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINST_KEY}" "NoRepair" 1

  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "${UNINST_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "Ярлык на рабочем столе" SecDesktop
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
SectionEnd

Section "Ярлыки в меню «Пуск»" SecStartMenu
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Удалить ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe"
SectionEnd


LangString DESC_SecMain ${LANG_RUSSIAN} "Сама программа. Около 30 МБ."
LangString DESC_SecMain ${LANG_ENGLISH} "The application itself, about 30 MB."
LangString DESC_SecDesktop ${LANG_RUSSIAN} "Ярлык ZapretControl на рабочем столе."
LangString DESC_SecDesktop ${LANG_ENGLISH} "Desktop shortcut for ZapretControl."
LangString DESC_SecStartMenu ${LANG_RUSSIAN} "Ярлыки в меню «Пуск» и ссылка на удаление."
LangString DESC_SecStartMenu ${LANG_ENGLISH} "Start menu shortcuts and uninstall link."

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} $(DESC_SecMain)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} $(DESC_SecDesktop)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecStartMenu} $(DESC_SecStartMenu)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ---------------------------------------------------------------------------
Section "Uninstall"
  Delete "$DESKTOP\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
  Delete "$SMPROGRAMS\${APP_NAME}\Удалить ${APP_NAME}.lnk"
  RMDir "$SMPROGRAMS\${APP_NAME}"

  RMDir /r "$INSTDIR"

  DeleteRegKey HKLM "${UNINST_KEY}"
  DeleteRegKey HKLM "Software\${APP_NAME}"
  DeleteRegKey HKLM "SOFTWARE\ZapretControl"
  ; папка с самим zapret не удаляется
SectionEnd

Function ZapretPathPageShow
  !insertmacro MUI_HEADER_TEXT "Куда поставить zapret?" "Папка, в которой zapret будет работать постоянно"
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}

    ${NSD_CreateLabel} 0 0 100% 16u "Укажите папку постоянной работы zapret. Программа будет искать сборку внутри неё (например C:\zapret\z) и запомнит этот путь."
  Pop $0
  ${NSD_CreateLabel} 0 16u 100% 16u "Если сборки там ещё нет — распакуйте в эту папку zapret-1.10.4.zip или папку z: каталог будет создан."
  Pop $0

  ${NSD_CreateDirRequest} 0 36u 100% 12u "$ZAPRET_DIR"
  Pop $ZAPRET_DIR_FIELD

  ${NSD_CreateLabel} 0 56u 100% 24u "Внутри могут лежать несколько сборок: z (Windows), zapret-linux, архив zapret-1.10.4.zip. Нужная выбирается автоматически."
  Pop $0

  nsDialogs::Show
FunctionEnd

Function ZapretPathPageLeave
  ${NSD_GetText} $ZAPRET_DIR_FIELD $ZAPRET_DIR
  ${If} $ZAPRET_DIR == ""
    StrCpy $ZAPRET_DIR "${DEFAULT_ZAPRET_DIR}"
  ${EndIf}
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Нужна 64-битная Windows."
    Abort
  ${EndIf}
  SetRegView 64
  StrCpy $ZAPRET_DIR "${DEFAULT_ZAPRET_DIR}"
FunctionEnd
