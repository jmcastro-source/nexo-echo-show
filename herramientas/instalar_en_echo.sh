#!/bin/bash
# Pasos que se hicieron UNA VEZ en un Echo Show 5 con LineageOS 18.1 (Android 11).
# NO lo corras a ciegas: leelo, entiende cada linea y adaptalo. Necesita adb y el Echo por USB.
# Uso: ./herramientas/instalar_en_echo.sh kiosk.apk 192.168.1.20
set -e
APK="${1:?Ruta del APK de Webview Kiosk (uk.nktnet.webviewkiosk)}"
IP="${2:?IP de tu computadora}"
adb install "$APK"
adb shell pm grant uk.nktnet.webviewkiosk android.permission.RECORD_AUDIO
adb shell pm grant uk.nktnet.webviewkiosk android.permission.CAMERA
adb shell cmd package set-home-activity uk.nktnet.webviewkiosk/.HomeActivity
# Dueno del dispositivo = modo kiosco silencioso (el Echo no debe tener cuentas de Google):
adb shell dpm set-device-owner uk.nktnet.webviewkiosk/.WebviewKioskAdminReceiver
adb shell svc power stayon true
echo "Ahora abre la app Webview Kiosk, pon como pagina de inicio http://$IP:5151 y activa:"
echo "  Allow Microphone, Allow Camera, Lock on Launch, Keep Screen On, Immersive Always On."
echo "El servidor redirige solo a https://nexo.casa:5152 (ver README para el certificado y el archivo hosts)."
