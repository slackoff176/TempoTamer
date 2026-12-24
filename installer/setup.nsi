; TempoTamer one-file installer (NSIS 3, Unicode). Build in this folder:
;   makensis setup.nsi      (expects ./stage prepared as described in README.md)
Unicode true
ManifestDPIAware true
SetCompressor lzma
SetCompressorDictSize 64
RequestExecutionLevel user

!define APPNAME "TempoTamer"
!define VERSION "1.2.2"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TempoTamer"
!ifndef STAGE
  !define STAGE "stage"
!endif

Name "${APPNAME} ${VERSION}"
OutFile "TempoTamer-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\TempoTamer"
BrandingText "TempoTamer ${VERSION}"
VIProductVersion "1.2.2.0"
VIAddVersionKey /LANG=2052 "ProductName" "TempoTamer"
VIAddVersionKey /LANG=2052 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "FileDescription" "TempoTamer 安装程序"
VIAddVersionKey /LANG=2052 "LegalCopyright" "Copyright (c) 2026 Shitao Ge"
VIAddVersionKey /LANG=2052 "CompanyName" "slackoff176"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!define MUI_ICON "${STAGE}/app/suno2daw/data/icon.ico"
!define MUI_UNICON "${STAGE}/app/suno2daw/data/icon.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "side.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "side.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "header.bmp"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "安装 TempoTamer ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "把 AI 生成的歌一键变成能直接拿来做的工程：锁 BPM、识别调号、一站式母带、MIDI 对齐。$\r$\n$\r$\n需要的组件和模型都已经打包在里面，不用另装 Python，也不用联网。$\r$\n$\r$\n点「下一步」开始安装。"
!define MUI_FINISHPAGE_TITLE "TempoTamer 装好了"
!define MUI_FINISHPAGE_TEXT "桌面和开始菜单里都有 TT 图标。$\r$\n第一次打开要多等一会儿。$\r$\n$\r$\n装在：$INSTDIR"
!define MUI_FINISHPAGE_RUN "$INSTDIR\TempoTamer.exe"
!define MUI_FINISHPAGE_RUN_TEXT "现在打开 TempoTamer"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

; Sets $R9 to 1 when the folder in $R8 can be created, written, and its existing files replaced.
Function CanWrite
  StrCpy $R9 0
  ClearErrors
  CreateDirectory "$R8"
  IfErrors done
  FileOpen $R7 "$R8\.tt_write_test" w
  IfErrors done
  FileClose $R7
  Delete "$R8\.tt_write_test"
  IfErrors done
  ${If} ${FileExists} "$R8\TempoTamer.exe"
    FileOpen $R7 "$R8\TempoTamer.exe" a      ; opens for writing without changing the file
    IfErrors done
    FileClose $R7
  ${EndIf}
  StrCpy $R9 1
  done:
FunctionEnd

Function .onInit
  ; an earlier install: update it in place (unless /D= chose a folder)
  ${If} $INSTDIR == "$LOCALAPPDATA\Programs\TempoTamer"
    ReadRegStr $0 HKCU "${UNINSTKEY}" "InstallLocation"
    ${If} $0 != ""
      StrCpy $INSTDIR $0
    ${EndIf}
  ${EndIf}
  ; use the first folder that really accepts files, so a folder with broken permissions never stops the install
  StrCpy $R8 $INSTDIR
  Call CanWrite
  ${If} $R9 == 1
    Return
  ${EndIf}
  ${ForEach} $1 1 3 + 1
    ${If} $1 == 1
      StrCpy $R8 "$LOCALAPPDATA\Programs\TempoTamer"
    ${ElseIf} $1 == 2
      StrCpy $R8 "$LOCALAPPDATA\TempoTamer"
    ${Else}
      StrCpy $R8 "$PROFILE\TempoTamer"
    ${EndIf}
    Call CanWrite
    ${If} $R9 == 1
      StrCpy $INSTDIR $R8
      Return
    ${EndIf}
  ${Next}
  MessageBox MB_ICONSTOP "没有找到能写入文件的安装位置。$\r$\n请检查用户文件夹的权限，或者用 /D=文件夹 指定一个能写入的位置。"
  Abort
FunctionEnd

Section "TempoTamer"
  ; close a running TempoTamer (and the Python it started) before replacing its files
  nsExec::Exec 'taskkill /IM TempoTamer.exe /T /F'
  Sleep 1000
  ; replace only TempoTamer's own folders, never the whole install folder
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  SetOutPath "$INSTDIR"
  File /r "${STAGE}/*"
  CopyFiles /SILENT "$INSTDIR\app\suno2daw\data\icon.ico" "$INSTDIR\icon.ico"
  Delete "$INSTDIR\project_path.txt"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\TempoTamer.lnk" "$INSTDIR\TempoTamer.exe" "" "$INSTDIR\icon.ico" 0
  CreateShortcut "$SMPROGRAMS\TempoTamer.lnk" "$INSTDIR\TempoTamer.exe" "" "$INSTDIR\icon.ico" 0
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "TempoTamer"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "slackoff176"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\icon.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "URLInfoAbout" "https://github.com/slackoff176/TempoTamer"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" 1250000
SectionEnd

Section "Uninstall"
  nsExec::Exec 'taskkill /IM TempoTamer.exe /T /F'
  Sleep 1000
  Delete "$DESKTOP\TempoTamer.lnk"
  Delete "$SMPROGRAMS\TempoTamer.lnk"
  DeleteRegKey HKCU "${UNINSTKEY}"
  ; remove only what the installer put there; the folder itself goes if it is then empty
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  RMDir /r "$INSTDIR\_logs"
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\*.pak"
  Delete "$INSTDIR\*.bin"
  Delete "$INSTDIR\*.dat"
  Delete "$INSTDIR\*.json"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\LICENSES.chromium.html"
  Delete "$INSTDIR\version"
  Delete "$INSTDIR\icon.ico"
  Delete "$INSTDIR\TempoTamer.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
