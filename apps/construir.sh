#!/bin/bash
# Construye: Nexo.app (Mac, Intel + Apple Silicon), "Nexo Cerebro.app" (Mac) y Nexo.ipa (iPhone/iPad, SIN firmar).
# Necesita Xcode instalado. Uso:  ./apps/construir.sh
set -e
cd "$(dirname "$0")"; RAIZ="$(cd .. && pwd)"; SAL="$RAIZ/dist"; T=$(mktemp -d)
rm -rf "$SAL"; mkdir -p "$SAL"
ICONO="$RAIZ/icono-512.png"

# ---------- icono .icns ----------
IS="$T/Nexo.iconset"; mkdir -p "$IS"
for t in 16 32 64 128 256 512; do sips -z $t $t "$ICONO" --out "$IS/icon_${t}x${t}.png" >/dev/null; done
cp "$IS/icon_32x32.png" "$IS/icon_16x16@2x.png"; cp "$IS/icon_64x64.png" "$IS/icon_32x32@2x.png"
cp "$IS/icon_256x256.png" "$IS/icon_128x128@2x.png"; cp "$IS/icon_512x512.png" "$IS/icon_256x256@2x.png"
cp "$ICONO" "$IS/icon_512x512@2x.png"; rm "$IS/icon_64x64.png"
iconutil -c icns "$IS" -o "$T/Nexo.icns"

plist() { # nombre id exe extra
cat <<P
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$1</string><key>CFBundleDisplayName</key><string>$1</string>
<key>CFBundleIdentifier</key><string>$2</string><key>CFBundleExecutable</key><string>$3</string>
<key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>1.0</string><key>CFBundleVersion</key><string>1</string>
<key>CFBundleIconFile</key><string>Nexo</string>
<key>NSMicrophoneUsageDescription</key><string>Nexo usa el micrófono para oír "Nexo".</string>
<key>NSCameraUsageDescription</key><string>Nexo puede usar la cámara como cámara de seguridad.</string>
<key>NSLocalNetworkUsageDescription</key><string>Nexo se conecta a tu cerebro en tu red.</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsArbitraryLoads</key><true/></dict>
$4
</dict></plist>
P
}

# ---------- Mac: Nexo.app (universal) ----------
MAC="$SAL/Nexo.app"; mkdir -p "$MAC/Contents/MacOS" "$MAC/Contents/Resources"
for a in arm64 x86_64; do
  swiftc -parse-as-library -O -target $a-apple-macos11.0 fuente/NexoApp.swift -o "$T/Nexo-$a"
done
lipo -create "$T/Nexo-arm64" "$T/Nexo-x86_64" -output "$MAC/Contents/MacOS/Nexo"
plist "Nexo" "casa.nexo.app" "Nexo" '<key>LSMinimumSystemVersion</key><string>11.0</string><key>NSHighResolutionCapable</key><true/>' > "$MAC/Contents/Info.plist"
cp "$T/Nexo.icns" "$MAC/Contents/Resources/Nexo.icns"
codesign --force --deep -s - "$MAC"

# ---------- Mac: Nexo Cerebro.app (arranca el servidor) ----------
CER="$SAL/Nexo Cerebro.app"; mkdir -p "$CER/Contents/MacOS" "$CER/Contents/Resources/nexo"
cp "$RAIZ"/nexo_web.py "$RAIZ"/casa.py "$RAIZ"/pantalla.py "$RAIZ"/mensajes.py "$RAIZ"/musica.py "$RAIZ"/icono-*.png "$RAIZ"/dispositivos.ejemplo.json "$RAIZ"/llaves.ejemplo.txt "$CER/Contents/Resources/nexo/"
cat > "$CER/Contents/MacOS/NexoCerebro" <<'L'
#!/bin/bash
# Copia Nexo a ~/Library/Application Support/Nexo (ahi viven tus llaves y datos) y lo arranca.
AQUI="$(cd "$(dirname "$0")/../Resources/nexo" && pwd)"
DATOS="$HOME/Library/Application Support/Nexo"
mkdir -p "$DATOS"
for f in nexo_web.py casa.py pantalla.py mensajes.py musica.py; do cp -f "$AQUI/$f" "$DATOS/$f"; done
cp -n "$AQUI"/icono-*.png "$DATOS/" 2>/dev/null
[ -f "$DATOS/llaves.txt" ] || cp "$AQUI/llaves.ejemplo.txt" "$DATOS/llaves.txt"
[ -f "$DATOS/dispositivos.ejemplo.json" ] || cp "$AQUI/dispositivos.ejemplo.json" "$DATOS/"
if ! /usr/bin/python3 --version >/dev/null 2>&1; then
  osascript -e 'display dialog "Nexo necesita las Herramientas de línea de comandos de Apple (incluyen Python). Se abrirá su instalador; cuando termine, abre Nexo Cerebro otra vez." buttons {"OK"} default button 1 with icon caution'
  xcode-select --install; exit 0
fi
cd "$DATOS"
pkill -f "$DATOS/nexo_web.py" 2>/dev/null
osascript -e 'display notification "Tu cerebro Nexo está despierto en http://localhost:5151" with title "Nexo Cerebro"'
( sleep 2; open "http://localhost:5151" ) &
exec /usr/bin/python3 "$DATOS/nexo_web.py"
L
chmod +x "$CER/Contents/MacOS/NexoCerebro"
plist "Nexo Cerebro" "casa.nexo.cerebro" "NexoCerebro" '<key>LSMinimumSystemVersion</key><string>11.0</string>' > "$CER/Contents/Info.plist"
cp "$T/Nexo.icns" "$CER/Contents/Resources/Nexo.icns"
codesign --force --deep -s - "$CER"

# ---------- iPhone / iPad: Nexo.ipa (sin firmar) ----------
SDK=$(xcrun --sdk iphoneos --show-sdk-path)
PAY="$T/Payload/Nexo.app"; mkdir -p "$PAY"
swiftc -parse-as-library -O -sdk "$SDK" -target arm64-apple-ios14.0 fuente/NexoApp.swift -o "$PAY/Nexo"
plist "Nexo" "casa.nexo.app" "Nexo" '<key>MinimumOSVersion</key><string>14.0</string><key>UIDeviceFamily</key><array><integer>1</integer><integer>2</integer></array><key>UILaunchScreen</key><dict/><key>UIRequiredDeviceCapabilities</key><array><string>arm64</string></array><key>CFBundleSupportedPlatforms</key><array><string>iPhoneOS</string></array><key>UISupportedInterfaceOrientations</key><array><string>UIInterfaceOrientationPortrait</string><string>UIInterfaceOrientationLandscapeLeft</string><string>UIInterfaceOrientationLandscapeRight</string></array>' > "$PAY/Info.plist"
cp "$ICONO" "$PAY/AppIcon60x60@2x.png" 2>/dev/null || true
( cd "$T" && zip -qr "$SAL/Nexo.ipa" Payload )

# ---------- Nexo Control (Mac universal + iPhone/iPad .ipa) ----------
CTL="$SAL/Nexo Control.app"; mkdir -p "$CTL/Contents/MacOS" "$CTL/Contents/Resources"
for a in arm64 x86_64; do
  swiftc -parse-as-library -O -target $a-apple-macos12.0 fuente/NexoControl.swift -o "$T/Ctl-$a"
done
lipo -create "$T/Ctl-arm64" "$T/Ctl-x86_64" -output "$CTL/Contents/MacOS/NexoControl"
plist "Nexo Control" "casa.nexo.control" "NexoControl" '<key>LSMinimumSystemVersion</key><string>12.0</string><key>NSHighResolutionCapable</key><true/>' > "$CTL/Contents/Info.plist"
cp "$T/Nexo.icns" "$CTL/Contents/Resources/Nexo.icns"
codesign --force --deep -s - "$CTL"
PAYC="$T/PayloadC/Payload/Nexo Control.app"; mkdir -p "$PAYC"
swiftc -parse-as-library -O -sdk "$SDK" -target arm64-apple-ios15.0 fuente/NexoControl.swift -o "$PAYC/NexoControl"
plist "Nexo Control" "casa.nexo.control" "NexoControl" '<key>MinimumOSVersion</key><string>15.0</string><key>UIDeviceFamily</key><array><integer>1</integer><integer>2</integer></array><key>UILaunchScreen</key><dict/><key>UIRequiredDeviceCapabilities</key><array><string>arm64</string></array><key>CFBundleSupportedPlatforms</key><array><string>iPhoneOS</string></array>' > "$PAYC/Info.plist"
cp "$ICONO" "$PAYC/AppIcon60x60@2x.png" 2>/dev/null || true
( cd "$T/PayloadC" && zip -qr "$SAL/Nexo-Control.ipa" Payload )

# ---------- zips para GitHub Releases ----------
( cd "$SAL" && ditto -c -k --keepParent Nexo.app Nexo-Mac.zip && ditto -c -k --keepParent "Nexo Cerebro.app" Nexo-Cerebro-Mac.zip && ditto -c -k --keepParent "Nexo Control.app" Nexo-Control-Mac.zip )
rm -rf "$T"; echo "Listo en $SAL"; ls -la "$SAL"
