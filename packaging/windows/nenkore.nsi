; NenKore — Native Windows Setup Wizard (NSIS Modern UI 2 · Arabic & English)
; Click Next -> Next -> Install -> Finish! Zero external Python required.
Unicode true
!include "MUI2.nsh"

!ifndef APPNAME
  !define APPNAME "NenKore"
!endif
!ifndef APPVER
  !define APPVER "2.7.0"
!endif
!ifndef OUTFILE
  !define OUTFILE "NenKore-Setup-v2.7.0-win64.exe"
!endif
!ifndef STAGEDIR
  !define STAGEDIR "stage"
!endif
!ifndef LICENSEFILE
  !define LICENSEFILE "stage\LICENSE.txt"
!endif

!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\NenKore"

Name "${APPNAME} ${APPVER}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
InstallDirRegKey HKCU "${UNKEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "NenKore ${APPVER} · by Yusef Altony (يوسف التوني)"

VIProductVersion "${APPVER}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "CompanyName" "Yusef Altony (يوسف التوني)"
VIAddVersionKey "FileVersion" "${APPVER}"
VIAddVersionKey "FileDescription" "NenKore Multi-Agent AI Command Studio Setup"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Yusef Altony (MIT)"

!define MUI_ICON   "${STAGEDIR}\app\nenkore.ico"
!define MUI_UNICON "${STAGEDIR}\app\nenkore.ico"
!define MUI_ABORTWARNING

!define MUI_WELCOMEPAGE_TITLE "$(WelTitle)"
!define MUI_WELCOMEPAGE_TEXT "$(WelText)"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${LICENSEFILE}"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "$(FinTitle)"
!define MUI_FINISHPAGE_TEXT "$(FinText)"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_RUN_TEXT "$(RunText)"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Arabic"
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_RESERVEFILE_LANGDLL

LangString WelTitle ${LANG_ARABIC} "أهلاً بك في تثبيت ${APPNAME} ${APPVER}"
LangString WelTitle ${LANG_ENGLISH} "Welcome to ${APPNAME} ${APPVER} Setup"
LangString WelText ${LANG_ARABIC} "مرحباً بك في معالج تثبيت ${APPNAME} (من تطوير يوسف التوني).$\r$\n$\r$\n• يثبّت البرنامج كاملاً مع بيئة Python 3.12 المدمجة تلقائياً بدون أي تعقيد.$\r$\n• يحتوي على «فاحص الأدوات الذكي» لاكتشاف الأدوات الناقصة أو غير المتوافقة وطلب موافقتك قبل ترقيتها.$\r$\n$\r$\nاضغط «التالي» للمتابعة."
LangString WelText ${LANG_ENGLISH} "Welcome to the ${APPNAME} Setup Wizard (by Yusef Altony).$\r$\n$\r$\n• Installs NenKore with a bundled Python 3.12 runtime — zero manual Python setup required.$\r$\n• Includes the Smart Dependency Doctor to detect missing or outdated tools and ask your approval before upgrading.$\r$\n$\r$\nClick Next to continue."
LangString FinTitle ${LANG_ARABIC} "تم تثبيت ${APPNAME} بنجاح!"
LangString FinTitle ${LANG_ENGLISH} "${APPNAME} Installed Successfully!"
LangString FinText ${LANG_ARABIC} "تم إنشاء أيقونة ${APPNAME} على سطح المكتب وفي قائمة ابدأ.$\r$\nعند التشغيل سيقوم «فاحص الأدوات الذكي» بفحص جهازك وإظهار أي أدوات ناقصة أو تحتاج تحديث بموافقتك."
LangString FinText ${LANG_ENGLISH} "Shortcuts were added to your Desktop and Start Menu.$\r$\nOn launch, the Smart Dependency Doctor will check your host tools and ask before installing or upgrading anything."
LangString RunText ${LANG_ARABIC} "تشغيل ${APPNAME} الآن (مع فاحص الأدوات الذكي)"
LangString RunText ${LANG_ENGLISH} "Launch ${APPNAME} now (with Smart Dependency Doctor)"
LangString DoctorLnk ${LANG_ARABIC} "فاحص الأدوات الذكي (NenKore Doctor)"
LangString DoctorLnk ${LANG_ENGLISH} "NenKore Smart Dependency Doctor"
LangString UninstLnk ${LANG_ARABIC} "إلغاء تثبيت ${APPNAME}"
LangString UninstLnk ${LANG_ENGLISH} "Uninstall ${APPNAME}"

Function .onInit
  IfSilent skip_lang
    !insertmacro MUI_LANGDLL_DISPLAY
  skip_lang:
FunctionEnd

Function un.onInit
  IfSilent skip_unlang
    !insertmacro MUI_UNGETLANGUAGE
  skip_unlang:
FunctionEnd

Function LaunchApp
  Exec '"$INSTDIR\python\pythonw.exe" -m tonytak_cc'
FunctionEnd

!macro StopRunning
  nsExec::Exec `powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $$_.ExecutablePath -like '$INSTDIR\*' } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force }"`
  Sleep 800
!macroend

Section "Install"
  !insertmacro StopRunning
  SetOutPath "$INSTDIR\python"
  File /r "${STAGEDIR}\python\*.*"
  SetOutPath "$INSTDIR\app"
  File /r "${STAGEDIR}\app\*.*"

  ; Command-line wrapper for terminal & doctor usage
  FileOpen $0 "$INSTDIR\nenkore.cmd" w
  FileWrite $0 '@echo off$\r$\n'
  FileWrite $0 'setlocal$\r$\n'
  FileWrite $0 'set PYTHONUTF8=1$\r$\n'
  FileWrite $0 '"%~dp0python\python.exe" -m tonytak_cc %*$\r$\n'
  FileClose $0

  ; Interactive Doctor shortcut wrapper
  FileOpen $1 "$INSTDIR\nenkore-doctor.cmd" w
  FileWrite $1 '@echo off$\r$\n'
  FileWrite $1 'chcp 65001 >nul$\r$\n'
  FileWrite $1 'set PYTHONUTF8=1$\r$\n'
  FileWrite $1 'title NenKore Smart Dependency Doctor$\r$\n'
  FileWrite $1 '"%~dp0python\python.exe" -m tonytak_cc --doctor --interactive$\r$\n'
  FileWrite $1 'pause$\r$\n'
  FileClose $1

  SetOutPath "$INSTDIR"
  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" "-m tonytak_cc" "$INSTDIR\app\nenkore.ico"
  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\python\pythonw.exe" "-m tonytak_cc" "$INSTDIR\app\nenkore.ico"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\$(DoctorLnk).lnk" "$INSTDIR\nenkore-doctor.cmd" "" "$INSTDIR\app\nenkore.ico"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\$(UninstLnk).lnk" "$INSTDIR\Uninstall.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${APPVER}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "Yusef Altony"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\app\nenkore.ico"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  !insertmacro StopRunning
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APPNAME}"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\nenkore.cmd"
  Delete "$INSTDIR\nenkore-doctor.cmd"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNKEY}"
SectionEnd
