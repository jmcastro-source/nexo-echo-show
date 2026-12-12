# Nexo — un "home view" casero para el Echo Show 5

Convierte un **Amazon Echo Show 5** (con LineageOS) en una pantalla inteligente propia:
voz con la palabra **"Nexo"**, control de luces, **modo noche**, calendario, recordatorios, fotos,
**cámara de seguridad** y más. El "cerebro" corre en tu computadora (Mac). Todo queda en tu casa.

> ⚠️ **Aviso honesto.** Instalar LineageOS en un Echo Show 5 **anula la garantía y puede dejarlo
> inservible (brick)**. Esa parte la hace la comunidad, no este proyecto. Hazlo solo con un Echo que
> te puedas permitir perder. Este repositorio es el **software de Nexo**, no una guía de desbloqueo.
> Probado en: Echo Show 5 (1.ª gen) + LineageOS 18.1, y una Mac Intel con macOS 26.
> Los reconocimientos de voz y fotos dependen de macOS (Fotos, Calendario, Recordatorios, Mensajes).

## ¿Con qué aparato funciona?
**Solo con el Echo Show 5 de primera generación (2019)**, con **LineageOS 18.1 (Android 11)** instalado.
No está probado ni pensado para la 2.ª generación (2021) ni para otros Echo (Show 8, Show 10, etc.).
Para que te funcione igual que a mí, usa el mismo software: LineageOS 18.1 en un Echo Show 5 de 2019.

## Dos formas de usarlo
1. **Con las apps ya listas** (sección *Releases*): `Nexo Cerebro.app` (corre el cerebro en tu Mac), `Nexo.app` (ventana de Nexo en Mac) y `Nexo.ipa` (iPhone/iPad, hay que firmarlo con tu Apple ID). Tú decides en qué Mac correr el cerebro.
2. **Paso por paso**, sin apps: sigue la guía de abajo.

## Qué hace
| Función | Cómo |
|---|---|
| Hablar con "Nexo" | El Echo graba frases cortas → tu Mac las pasa a texto con **whisper.cpp** → el cerebro responde |
| Cerebro | `claude` (Claude Code, con tu propia cuenta) o una llave de API; si `claude` llega a su límite, pasa a ChatGPT (`codex`) |
| Casa | Luces/enchufes **TP-Link Kasa** (agrega los tuyos en `dispositivos.json`) |
| Modo noche | Pantalla oscura con hora, calendario y recordatorios cuando la cámara ve poca luz (con el asistente configurado, la pantalla queda siempre activa) |
| Caras (como HomeView) | Reloj · Fotos · Calendario · Casa · Cámara · Enviado desde tu iPhone; deslizas de lado; arriba = apps |
| Cámara | Video casi en vivo `/camara/ver`, aviso por movimiento, varias cámaras |
| Calendario / Recordatorios | Se leen de las apps de tu Mac |
| iMessage / FaceTime | Con confirmación ("¿lo envío?") antes de actuar |
| Bluetooth | «Nexo, abre Bluetooth» (Echo) o «abre Bluetooth del Mac»; para volver, «Abrir Nexo» desde Nexo Control |
| Música | Apple Music por voz: "pon mi playlist de…" |
| Control del Mac | Volumen, silencio, apagar pantalla, cerrar apps (no las protegidas), buscar en Google |
| Nexo Control | App para iPhone, iPad y Mac: hablar, luces, Echo, iMac y tus aparatos con pantalla |
| Tareas en el Mac | "Nexo, dile a Claude que…": trabaja con permisos chicos (solo `~/Nexo-Tareas`) |
| Llamada al terminar | Si lo activas, el Mac te llama por FaceTime audio cuando una tarea termina |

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

## Construir las apps tú mismo
```bash
./apps/construir.sh      # necesita Xcode; crea la carpeta dist/ con Nexo.app, Nexo Cerebro.app y Nexo.ipa
```
- `Nexo.app` es universal (Intel y Apple Silicon), macOS 11 o más nuevo. Está firmada "ad hoc": la primera vez, clic derecho → Abrir.
- `Nexo.ipa` (iOS 14+) **no está firmada**: instálala con tu Apple ID usando AltStore, Sideloadly o Xcode (con cuenta gratis dura 7 días). La App Store y el Apple Watch requieren una cuenta de desarrollador de Apple de pago.

## Ajustes por voz o pantalla
- **Palabra de activación:** di "Nexo, cambia la palabra de activación a Jarvis" o abre ⚙ **Ajustes**.
- **Primer arranque:** el asistente de ajustes te pregunta idioma, país, voz/acento y la palabra para activarlo.
- **Voces y acentos:** salen de las voces instaladas en tu Mac (`say -v ?`). Para más países: Ajustes del Sistema → Accesibilidad → Contenido hablado → Voz del sistema → Administrar voces.
- **Música:** "Nexo, pon música de ..." controla **Apple Music** (app Música del Mac). Spotify solo si instalas su app de escritorio; por nombre no puede reproducir sin cuenta de desarrollador. La música suena en las bocinas del Mac.

## Enviar desde tu iPhone al Echo
- En el iPhone abre `https://TU-MAC:5152/enviar` (o con Tailscale), pega una **receta**, una **nota** o un **enlace de música** y toca *Enviar al Echo*.
- El Echo salta a la cara **Enviado desde tu iPhone** y te avisa. Di "Nexo, léeme la receta" para que la lea en voz alta.
- Enlaces de **Apple Music** o **Spotify**: se abren en el Mac y suenan en sus bocinas (el Echo 2019 no puede reproducirlos por sí solo).
- Por voz: "Nexo, abre Safari" abre una app del Mac.

## Asistente dentro del home view
- Al decir la palabra de activación **no se abre el chat**: te quedas en el home view y aparece una **barra de color abajo** (verde-azul = te escucho, naranja = pensando, morado = hablando) con lo que se dijo.
- En los Ajustes el asistente pregunta si el dueño tiene **TDAH**; si dice que sí, responde muy corto, un paso a la vez y una sola pregunta. También se le puede decir por voz.

## Respuestas rápidas (como Alexa)
Hora, fecha, luces, pausar/siguiente música y "abre ..." se responden **al instante** sin pasar por el cerebro; lo demás usa el modelo rápido (Haiku). El oído (whisper) usa búsqueda voraz y contexto corto: ~1 s por frase.

## Dos cerebros: Claude y ChatGPT
Nexo usa primero **Claude** (tu suscripción, vía `claude`). Si Claude llega a su **límite** o falla, pasa solo a **ChatGPT** (con la sesión de la app ChatGPT/Codex del Mac, en modo solo lectura) durante 15 minutos y luego reintenta Claude. Si tu `codex` está en otra ruta, pon `CODEX_RUTA=...` en `llaves.txt`.

## Tus listas de Apple Music
"Nexo, pon mi playlist de música favorita" / "pon mi lista Ema" / "pon estrella": busca entre tus listas (sin importar acentos ni mayúsculas, salta las vacías) y si no hay lista, busca la canción en tu biblioteca. Suena en el Mac.

**Más precisión:** si pones `ggml-small.bin` en `whisper/models/` Nexo lo usa solo (entiende mejor el español, ~2 s por frase). Bájalo de https://huggingface.co/ggerganov/whisper.cpp

## Control del Mac por voz
"Nexo, sube/baja el volumen", "volumen al 40", "silencia", "apaga la pantalla", "abre Safari", "cierra Safari", "qué apps tengo abiertas", "busca recetas de arroz", "toma una captura". Es seguro a propósito: **nunca** apaga, reinicia ni borra nada, y no cierra Finder, Claude, ChatGPT ni Ajustes del Sistema.

## Dos tipos de app
- **Nexo** (host/pantalla): convierte un celular o iPad viejito en una pantalla de Nexo.
- **Nexo Control** (iPhone, iPad y Mac): controla tu casa: hablar con Nexo, luces, el Echo, tu Mac y una lista de tus aparatos con pantalla. Archivos: `Nexo-Control.ipa` (sin firmar) y `Nexo-Control-Mac.zip` en la Release.

## Tareas en la computadora
Di «Nexo, dile a Claude que …» o usa la pestaña Tareas de Nexo Control. Claude trabaja solo en el Mac con permisos chicos: lee, busca en internet y escribe **solo en `~/Nexo-Tareas`**; no ejecuta comandos ni toca otras carpetas. El resultado aparece en la app.

## Que Nexo te llame
En Nexo Control → Ajustes escribe tu nombre como está en Contactos del Mac y activa la llamada. Cuando una tarea termine, el Mac te llama por FaceTime (solo audio, solo a esa persona). Vacío = sin llamadas. Hay un botón «Probar llamada ahora».

## Control desde el celular
Abre `http://<IP-del-Mac>:5151/control` en el iPhone (y «Añadir a pantalla de inicio»). Ahí puedes hablarle a Nexo escribiendo, abrir home view/ajustes en el Echo, subir/bajar brillo y volumen, y reabrir Nexo si el Echo se salió a Android.

## Pantalla siempre activa
Con el asistente configurado, la pantalla nunca entra en modo noche ni se apaga: siempre muestra el home view.

## Doble aplauso (desactivado)
Está apagado por defecto; para reactivarlo, quita el comentario de `detectarAplauso(datos, ms);` en `nexo_web.py`.

Da **dos aplausos** y, si la cámara te ve (hubo movimiento en el último minuto), Nexo **enciende** las luces de esa habitación (o las **apaga** si ya estaban prendidas). En ⚙ Ajustes marca qué aparatos son de la habitación donde está el Echo. La voz no lo activa: solo golpes cortos y fuertes.
