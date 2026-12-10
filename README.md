# Nexo — un "home view" casero para el Echo Show 5

Convierte un **Amazon Echo Show 5** (con LineageOS) en una pantalla inteligente propia:
voz con la palabra **"Nexo"**, control de luces, **modo noche**, calendario, recordatorios, fotos,
**cámara de seguridad** y más. El "cerebro" corre en tu computadora (Mac). Todo queda en tu casa.

> ⚠️ **Aviso honesto.** Instalar LineageOS en un Echo Show 5 **anula la garantía y puede dejarlo
> inservible (brick)**. Esa parte la hace la comunidad, no este proyecto. Hazlo solo con un Echo que
> te puedas permitir perder. Este repositorio es el **software de Nexo**, no una guía de desbloqueo.
> Probado en: Echo Show 5 (1.ª gen) + LineageOS 18.1, y una Mac Intel con macOS 26.
> Los reconocimientos de voz y fotos dependen de macOS (Fotos, Calendario, Recordatorios, Mensajes).

## Qué hace
| Función | Cómo |
|---|---|
| Hablar con "Nexo" | El Echo graba frases cortas → tu Mac las pasa a texto con **whisper.cpp** → el cerebro responde |
| Cerebro | `claude` (Claude Code, con tu propia cuenta) o una llave de API |
| Casa | Luces/enchufes **TP-Link Kasa** (agrega los tuyos en `dispositivos.json`) |
| Modo noche | Pantalla oscura con hora, calendario y recordatorios cuando la cámara ve poca luz |
| Caras (como HomeView) | Reloj · Fotos · Calendario · Casa · Cámara; deslizas de lado; arriba = apps |
| Cámara | Video casi en vivo `/camara/ver`, aviso por movimiento, varias cámaras |
| Calendario / Recordatorios | Se leen de las apps de tu Mac |
| iMessage / FaceTime | Con confirmación ("¿lo envío?") antes de actuar |

## Instalar paso por paso

### 1. En tu Mac
```bash
git clone https://github.com/jmcastro-source/nexo-echo-show.git
cd nexo-echo-show
cp llaves.ejemplo.txt llaves.txt          # edítalo con tu nombre y tu token
cp dispositivos.ejemplo.json dispositivos.json   # tus luces Kasa: nombre -> [IP, tipo]
```
Necesitas `python3` (el de macOS sirve, sin instalar nada extra) y [Claude Code](https://claude.com/claude-code) para el cerebro gratis.

### 2. Voz (whisper.cpp)
```bash
git clone --branch v1.5.5 https://github.com/ggerganov/whisper.cpp whisper-src
cd whisper-src && make main && mkdir -p ../whisper/models && cp main ../whisper/main && cd ..
curl -L -o whisper/models/ggml-base.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin
```
(La versión 1.5.5 se compila con `make` sin necesitar `cmake`.)

### 3. Arrancar
```bash
python3 nexo_web.py
```
Abre `http://localhost:5151`. Para que arranque solo al prender la Mac, crea un LaunchAgent (`~/Library/LaunchAgents/com.nexo.web.plist`) que ejecute ese comando.

### 4. En iPhone, iPad y Mac
Abre `http://IP-DE-TU-MAC:5151` en **Safari** → Compartir → **Agregar a inicio** (o al Dock en Mac).
Windows y Linux: Chrome/Edge → menú → **Instalar** (necesita HTTPS: usa el paso 5 o Tailscale).

### 5. HTTPS (el micro y la cámara del Echo lo exigen)
```bash
./herramientas/crear_certificados.sh 192.168.1.20     # tu IP
```
Notas aprendidas (muy importantes): la WebView del Echo rechaza certificados de más de ~398 días
(usa 150), no acepta IP sola como nombre (por eso el nombre `nexo.casa` + una línea en el archivo
`hosts` del Echo) y el certificado propio debe estar en `/system/etc/security/cacerts/<hash>.0`.

### 6. Preparar el Echo
Con el Echo ya en LineageOS y conectado por USB, lee y adapta `herramientas/instalar_en_echo.sh`
(Webview Kiosk como "dueño del dispositivo" para un modo kiosco silencioso). Copiar el certificado y
editar `/system/etc/hosts` se hace desde TWRP (monta `/system` con permiso de escritura y verifícalo).

### 7. Personalizar
`pantalla.json` (se crea solo): qué se muestra y cuándo entra el modo noche. Fotos: tu app Fotos
(`"fotos_galeria": false` para apagarlo) o la carpeta `fotos/`.

## Seguridad y privacidad
- `llaves.txt`, certificados, fotos y capturas **nunca** se suben (ver `.gitignore`).
- Nexo escucha y ve **solo dentro de tu red**. No tiene contraseña: no lo expongas a internet; para
  verlo fuera de casa usa una red privada como Tailscale.
- Cualquier voz cerca del Echo puede dar órdenes; enviar mensajes y llamar piden un "sí" explícito.
- Si tapas la cámara con el obturador físico del Echo, ve "poca luz" y entra en modo noche.

## Licencia
MIT. Hecho con ayuda de Claude.
