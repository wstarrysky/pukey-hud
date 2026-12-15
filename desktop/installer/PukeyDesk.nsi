Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
Name "Pukey Desk"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\PukeyDesk"
VIProductVersion "0.1.11.0"
VIAddVersionKey "ProductName" "Pukey Desk"
VIAddVersionKey "ProductVersion" "0.1.11"
VIAddVersionKey "FileDescription" "Pukey Desk 安装程序"
VIAddVersionKey "FileVersion" "0.1.11"
VIAddVersionKey "LegalCopyright" "Pukey Desk contributors"

!include "MUI2.nsh"
!include "x64.nsh"
!define ARP "Software\Microsoft\Windows\CurrentVersion\Uninstall\PukeyDesk"
!ifdef ICON_PATH
  !define MUI_ICON "${ICON_PATH}"
  !define MUI_UNICON "${ICON_PATH}"
!endif
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "安装 Pukey Desk"
!define MUI_WELCOMEPAGE_TEXT "为当前用户安装桌面对战助手。$\r$\n$\r$\n记录、卡槽和设置保存在安装目录下的 data 文件夹，卸载时保留。在原位置重装可继续使用。"
!insertmacro MUI_PAGE_WELCOME
!define MUI_COMPONENTSPAGE_NODESC
!insertmacro MUI_PAGE_COMPONENTS
!define MUI_DIRECTORYPAGE_TEXT_TOP "请选择可写的空目录，或仅含 Pukey Desk 数据文件夹 data 的原安装目录。"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE OnDirectoryLeave
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "将移除 Pukey Desk 程序和快捷方式。安装目录下的 data 文件夹及其中的记录、卡槽与设置会保留。"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro StopSetup text
  MessageBox MB_OK|MB_ICONEXCLAMATION "${text}" /SD IDOK
  SetErrorLevel 2
  Quit
!macroend

!macro CheckRunning
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\PukeyDesk-0_1-Windows") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    !insertmacro StopSetup "请先关闭 Pukey Desk，再继续操作。"
  ${EndIf}
!macroend

!macro LockSetup
  ; The process keeps the handle until it exits. Two simultaneous wizards
  ; must not both decide they own a shortcut or an installation directory.
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\PukeyDesk-Setup") p.r0 ?e'
  Pop $1
  ${If} $0 == 0
  ${OrIf} $1 == 183
    !insertmacro StopSetup "另一个安装或卸载向导正在运行，请稍后重试。"
  ${EndIf}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
    !insertmacro StopSetup "需要 64 位 Windows。"
  ${EndIf}
  SetRegView 64
  SetShellVarContext current
  !insertmacro LockSetup
  !insertmacro CheckRunning
  ReadRegStr $0 HKCU "${ARP}" "InstallLocation"
  ${If} $0 != ""
    !insertmacro StopSetup "已安装 Pukey Desk。请先从系统设置中卸载旧版，用户数据将保留。"
  ${EndIf}
FunctionEnd

; Only the app's own retained data directory can coexist with a new install.
; Check the silent path too. Never accept a junction as a retained directory.
Function CheckDestination
  StrCpy $2 "0"
  FindFirst $0 $1 "$INSTDIR\*"
  ${DoWhile} $1 != ""
    ${If} $1 != "."
    ${AndIf} $1 != ".."
      StrCpy $2 "1"
      ${If} $1 == "data"
        System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\data") i.r4'
        IntOp $4 $4 & 0x410
        ${If} $4 = 16
        ${AndIf} ${FileExists} "$INSTDIR\data\.pukey-desk-v1"
          StrCpy $2 "0"
        ${EndIf}
      ${EndIf}
      ${If} $2 != "0"
        ${ExitDo}
      ${EndIf}
    ${EndIf}
    FindNext $0 $1
  ${Loop}
  FindClose $0
  ClearErrors
FunctionEnd

Function OnDirectoryLeave
  Call CheckDestination
  ${If} $2 != "0"
    MessageBox MB_OK|MB_ICONEXCLAMATION "请选择空目录或仅保留 Pukey Desk 数据的原安装目录。"
    Abort
  ${EndIf}
FunctionEnd

Section "Pukey Desk 主程序和开始菜单" Main
  SectionIn RO
  Call CheckDestination
  ${If} $2 != "0"
    !insertmacro StopSetup "目录已有文件，已取消安装。"
  ${EndIf}
  StrCpy $3 "1"
  ${If} ${FileExists} "$INSTDIR\."
    StrCpy $3 "0"
  ${EndIf}
  SetOverwrite off
  !include "${WORK}\install.nsh"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${ARP}" "DisplayName" "Pukey Desk"
  WriteRegStr HKCU "${ARP}" "DisplayVersion" "0.1.11"
  WriteRegStr HKCU "${ARP}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${ARP}" "CreatedDirectory" $3
  WriteRegStr HKCU "${ARP}" "DisplayIcon" "$INSTDIR\PukeyDesk.exe"
  WriteRegStr HKCU "${ARP}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${ARP}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${ARP}" "EstimatedSize" ${SIZE_KB}
  WriteRegDWORD HKCU "${ARP}" "NoModify" 1
  WriteRegDWORD HKCU "${ARP}" "NoRepair" 1
  ${IfNot} ${FileExists} "$SMPROGRAMS\Pukey Desk.lnk"
    CreateShortcut "$SMPROGRAMS\Pukey Desk.lnk" "$INSTDIR\PukeyDesk.exe"
    WriteRegDWORD HKCU "${ARP}" "StartShortcut" 1
  ${EndIf}
SectionEnd

Section /o "创建桌面快捷方式" Desktop
  ${IfNot} ${FileExists} "$DESKTOP\Pukey Desk.lnk"
    CreateShortcut "$DESKTOP\Pukey Desk.lnk" "$INSTDIR\PukeyDesk.exe"
    WriteRegDWORD HKCU "${ARP}" "DesktopShortcut" 1
  ${EndIf}
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext current
  !insertmacro LockSetup
  !insertmacro CheckRunning
  ReadRegStr $0 HKCU "${ARP}" "InstallLocation"
  ${If} $0 != $INSTDIR
    !insertmacro StopSetup "当前用户没有在此目录注册安装，已取消卸载。"
  ${EndIf}
FunctionEnd

Section "Uninstall"
  !insertmacro CheckRunning
  SetOutPath "$TEMP"
  !include "${WORK}\uninstall.nsh"
  ReadRegDWORD $0 HKCU "${ARP}" "StartShortcut"
  ${If} $0 == 1
    Delete "$SMPROGRAMS\Pukey Desk.lnk"
  ${EndIf}
  ReadRegDWORD $0 HKCU "${ARP}" "DesktopShortcut"
  ${If} $0 == 1
    Delete "$DESKTOP\Pukey Desk.lnk"
  ${EndIf}
  ReadRegDWORD $0 HKCU "${ARP}" "CreatedDirectory"
  DeleteRegKey HKCU "${ARP}"
  Delete "$INSTDIR\Uninstall.exe"
  ${If} $0 == 1
    RMDir "$INSTDIR"
  ${EndIf}
SectionEnd
