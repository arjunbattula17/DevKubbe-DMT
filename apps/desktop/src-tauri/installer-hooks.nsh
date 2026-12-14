; DevKubbe kurulum kancaları (tauri.conf.json -> bundle.windows.nsis.installerHooks).
; 0.7.2'de program "Project Control Center" adından "DevKubbe" adına geçti. Ürün adı kurulum klasörünü, Başlat
; kısayolunu ve "Uygulamalar" kaydını belirlediği için yeni sürüm ayrı klasöre kurulur; bu kancalar eski adla
; kurulmuş kopyayı kaldırır. Veri klasörü (%LOCALAPPDATA%\ProjectControlCenter), WebView verisi
; (com.kubilaytinmaz.pcc) ve kayıtlı oturumlar aynı kalır; bunlara dokunulmaz.
; Güncelleme kipinde (/UPDATE) Tauri kısayol oluşturmaz: eski kısayol varsa yenisini burada açarız.

!define DK_OLD_NAME "Project Control Center"
!define DK_OLD_EXE "ProjectControlCenter.exe"
!define DK_OLD_UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Project Control Center"
!define DK_RUNKEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define DK_STARTUP_APPROVED "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

!macro NSIS_HOOK_PREINSTALL
  ; Kurucu yalnız yeni klasördeki exe'yi denetler; eski adla açık kalan uygulama da kapatılır.
  ${If} ${FileExists} "$LOCALAPPDATA\${DK_OLD_NAME}\${DK_OLD_EXE}"
    !insertmacro CheckIfAppIsRunning "$LOCALAPPDATA\${DK_OLD_NAME}\${DK_OLD_EXE}" "${DK_OLD_NAME}"
  ${EndIf}
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; Eski kurulum klasörü: kaldırma kaydındaki yer (tırnaklı yazılır), yoksa varsayılan yer.
  ReadRegStr $R0 HKCU "${DK_OLD_UNINSTKEY}" "InstallLocation"
  StrCpy $R1 $R0 1
  ${If} $R1 == '"'
    StrCpy $R0 $R0 "" 1
    StrCpy $R0 $R0 -1
  ${EndIf}
  ${If} $R0 == ""
    StrCpy $R0 "$LOCALAPPDATA\${DK_OLD_NAME}"
  ${EndIf}

  ; Windows açılışında başlatma yeni ada taşınır. Uygulama bu ayarı yalnız bir kez kendisi açar (işaret dosyası),
  ; taşınmazsa kendiliğinden geri gelmez. Biçim tauri-plugin-autostart ile aynı: "<exe> --tepside".
  ReadRegStr $R1 HKCU "${DK_RUNKEY}" "${DK_OLD_NAME}"
  ${If} $R1 != ""
    WriteRegStr HKCU "${DK_RUNKEY}" "${PRODUCTNAME}" "$INSTDIR\${MAINBINARYNAME}.exe --tepside"
    DeleteRegValue HKCU "${DK_RUNKEY}" "${DK_OLD_NAME}"
    DeleteRegValue HKCU "${DK_STARTUP_APPROVED}" "${DK_OLD_NAME}"
  ${EndIf}

  ; Eski kısayollar kaldırılır; yerine yeni adla kısayol açılır.
  ${If} ${FileExists} "$SMPROGRAMS\${DK_OLD_NAME}.lnk"
    !insertmacro UnpinShortcut "$SMPROGRAMS\${DK_OLD_NAME}.lnk"
    Delete "$SMPROGRAMS\${DK_OLD_NAME}.lnk"
    ${IfNot} ${FileExists} "$SMPROGRAMS\${PRODUCTNAME}.lnk"
      CreateShortcut "$SMPROGRAMS\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
      !insertmacro SetLnkAppUserModelId "$SMPROGRAMS\${PRODUCTNAME}.lnk"
    ${EndIf}
  ${EndIf}
  ${If} ${FileExists} "$DESKTOP\${DK_OLD_NAME}.lnk"
    !insertmacro UnpinShortcut "$DESKTOP\${DK_OLD_NAME}.lnk"
    Delete "$DESKTOP\${DK_OLD_NAME}.lnk"
    ${IfNot} ${FileExists} "$DESKTOP\${PRODUCTNAME}.lnk"
      CreateShortcut "$DESKTOP\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
      !insertmacro SetLnkAppUserModelId "$DESKTOP\${PRODUCTNAME}.lnk"
    ${EndIf}
  ${EndIf}

  ; Eski program dosyaları: yalnız bilinen dosyalar silinir, klasör boş kalırsa o da kalkar (RMDir /r klasörün
  ; kendisine uygulanmaz; kayıttaki yer yanlışsa başka dosyaya dokunulmaz).
  ${If} $R0 != $INSTDIR
  ${AndIf} ${FileExists} "$R0\${DK_OLD_EXE}"
    Delete /REBOOTOK "$R0\${DK_OLD_EXE}"
    Delete /REBOOTOK "$R0\uninstall.exe"
    ${If} ${FileExists} "$R0\core\pcc-core.exe"
      RMDir /r /REBOOTOK "$R0\core"
    ${EndIf}
    RMDir "$R0"
  ${EndIf}

  ; Eski "Uygulamalar" kaydı ve kurulum yeri kaydı.
  DeleteRegKey HKCU "${DK_OLD_UNINSTKEY}"
  DeleteRegKey HKCU "${MANUKEY}\${DK_OLD_NAME}"
!macroend
