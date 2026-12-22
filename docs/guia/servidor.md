# Vinci en un servidor (Coolify)

Vinci también corre en un servidor, encendido todo el día, con la imagen de Docker de este repo (`Dockerfile`). La
imagen parte de la imagen oficial de Hermes Agent: un solo contenedor con un solo gateway para tu Vinci y el de
cada amigo, por WhatsApp. Todo lo que cambia (datos del aula, memoria, perfiles, sesión de WhatsApp y `secrets.env`) vive
en el volumen `/opt/data`. Necesita alrededor de 1 GB de RAM y unos 10 GB de disco: la imagen sola ocupa casi 5 GB, y la
construcción pide más. Las herramientas de todos los bots corren en un solo proceso (`espol-bot mcp-http`, solo
dentro del contenedor), así que cada amigo nuevo casi no suma memoria.

Corre una sola copia de Vinci a la vez. Dos copias contestan dos veces por WhatsApp y se rompen la cadena del token de
Canvas una a la otra. Por eso Coolify debe apagar el contenedor viejo antes de encender el nuevo (paso 4).

## Crear la app

1. En tu proyecto, pulsa **+ New** → **Public Repository** y pega la dirección de este repo, rama `main`.
2. En **Build Pack**, elige **Dockerfile**. En **Ports Exposes**, pon `8787`, el puerto del [panel](panel.md). En
   **Domains**, pon el dominio del panel (por ejemplo `https://vinci.tu-dominio.com`), o déjalo vacío si no lo quieres
   ver desde fuera.
3. En **Persistent Storage**, agrega un volumen montado en `/opt/data`.
4. En **Advanced → Container → Container naming**, elige **Consistent name (no rolling updates)**. En versiones
   anteriores, la opción se llama **Consistent Container Names**. Con un nombre fijo, Coolify apaga el contenedor viejo antes
   de encender el nuevo en cada despliegue. Sin eso, los dos corren a la vez un momento sobre el mismo volumen. No
   actives **Preview Deployments**, y deja una sola réplica.
5. En **Resource Limits**, pon 2 GB de memoria, si el servidor tiene esa memoria libre. Pon el mismo valor en el límite
   de swap y el swappiness en 0: así Vinci no usa swap. Si Vinci llega al tope, se reinicia solo Vinci, en segundos, y
   no las otras apps. Con swap se arrastra, congelado, hasta más de una hora, y la cadena del token de Canvas se corta.
   Para no llegar al tope, los perfiles leen el aula de uno en uno (el servicio `vinci-sondeo`, abajo). Si igual
   llega, el sistema corta primero una revisión del aula y no el gateway, que atiende los chats.
6. En **Environment Variables**, agrega estas:

   | Variable | Valor |
   |---|---|
   | `OPENAI_API_KEY` | tu key de OpenAI (márcala como secreta) |
   | `VINCI_PROVIDER` | `openai-api` |
   | `VINCI_MODEL` | `gpt-6-luna`, u otro modelo del proveedor |

   Con DeepSeek, usa `DEEPSEEK_API_KEY`, `VINCI_PROVIDER` = `deepseek` y `VINCI_MODEL` = `deepseek-flash`. También
   sirven `ZAI_API_KEY` (GLM, proveedor `zai`), `KIMI_API_KEY` (`kimi`) y `DASHSCOPE_API_KEY` (Qwen, `alibaba`).

   En una instalación nueva, agrega también `CANVAS_TOKEN`, `WHATSAPP_CAPTAIN` y, si ya publicaste el relé,
   `WHATSAPP_RELAY_URL` y `WHATSAPP_RELAY_TOKEN`; para ver el arte cifrado del álbum, `ALBUM_ART_KEY` (la crea
   `uv run scripts/album_card.py key --copy` en tu PC y la deja en tu portapapeles), y para la sección TAWS,
   `ALBUM_TAWS_KEY` (`key --club taws --copy`). Estas solo llenan lo que falta en `secrets.env`: Vinci renueva su
   token de Canvas ahí, así que un reinicio nunca le devuelve uno viejo. Si pasas tu Vinci desde la PC (abajo), no
   agregues ninguna: la mudanza trae tu `secrets.env`.
7. Pulsa **Deploy**. En cada arranque, la imagen hace lo mismo que `./setup.sh`: crea o actualiza los perfiles, los
   cron jobs y los plugins. La renovación del token de Canvas, las revisiones del aula y el resumen de las 7:00 no
   son cron jobs aquí: los hacen los servicios `vinci-mantenimiento` y `vinci-sondeo` (abajo).
8. Espera a que Coolify muestre la app como **Healthy**, no solo **Running**. La imagen marca **Unhealthy** si la
   creación de perfiles falló o si el gateway no corre: en ese caso, mira los **Logs** (las líneas `[vinci]`).
   Esas líneas también quedan en `/opt/data/logs/boot.log`, y un agente las lee desde tu PC con
   `vinci-check remote logs boot`.
   Si vas a importar tu instalación y aún no cargaste los secretos, el primer arranque puede aparecer como
   **Unhealthy**. Continúa con la importación: cuando crea los perfiles correctamente, elimina esa marca de fallo.
   **Healthy** comprueba el proceso del gateway; confirma una respuesta por WhatsApp para verificar también el modelo.

Conserva el arranque de la imagen y no agregues `--init` en **Custom Docker options**. Hermes necesita controlar el
proceso inicial del contenedor para ejecutar la preparación de Vinci y supervisar el gateway.

Para cambiar el modelo, cambia `VINCI_MODEL` y redespliega. Las notas de voz se transcriben con una key de
Groq (`GROQ_API_KEY`, gratis en console.groq.com) o de OpenAI: DeepSeek y los otros modelos chinos no transcriben
audio. Si están las dos, Hermes usa Groq. La voz con la que Vinci contesta (Edge TTS) no necesita key. El lector de tu carpeta de apuntes (`[notes]`) no corre en el servidor, porque esa carpeta vive en tu PC.
El servidor usa el `config.toml` del repo: para cambiar algo, haz commit del cambio y redespliega. Así se enciende
Telegram también (`[channels] telegram = true`), junto con `TELEGRAM_BOT_TOKEN` y `TELEGRAM_USER_ID`.

## La renovación del token, aparte del gateway

ESPOL invalida cada token de Canvas a la hora, y Vinci crea su reemplazo a los 40 minutos. En el servidor eso no lo
corre el gateway de Hermes sino el servicio `vinci-mantenimiento`, que s6 (el supervisor de procesos de la imagen)
mantiene encendido. Así, si el gateway se cuelga o se queda sin memoria, ningún token vence.

- Cada 10 minutos (a las :02, :12, :22…) corre `espol-bot mantenimiento` para ti y luego para cada amigo activo, uno
  por uno. A cada uno le da 5 minutos; si uno falla o se pasa, sigue con el siguiente.
- Un amigo con el aula desconectada (Canvas rechazó su token) no tiene nada que renovar: su mantenimiento corre una
  sola vez por hora, en la vuelta de las :02, y basta para el aviso diario con el formulario del token. Vuelve a
  cada 10 minutos apenas llega su token nuevo.
- También corre en cada arranque del contenedor, apenas termina la preparación.
- Con el gateway caído, WhatsApp tampoco funciona. El token se renueva igual, y un aviso que no salió sale en una
  corrida siguiente.
- Para ver que corre: en la Terminal, `s6-svstat /run/service/vinci-mantenimiento`. Desde tu PC,
  `vinci-check remote logs bot --grep "mantenimiento --todos"` muestra una línea por corrida, con cada persona y
  cuánto tardó.
- Para correr una vuelta a mano: `espol-bot mantenimiento --todos`.

En una PC o una laptop sin Docker, la renovación sigue como un cron job de Hermes, dentro del gateway.

## Las revisiones del aula y el resumen, aparte del gateway

En el servidor, el servicio `vinci-sondeo` revisa el aula y manda el resumen de las 7:00, para ti y para cada amigo.
Antes eran cron jobs de Hermes dentro del gateway, y todos leían el aula en el mismo minuto: la memoria se llenaba.

- En cada turno de la revisión (cada `intervalo_minutos`, a las :05, :15, :25… con 10 minutos) corre
  `espol-bot sondeo` para ti y luego para cada amigo activo, uno por uno. A cada uno le da 10 minutos; si uno
  falla o se pasa, sigue con el siguiente. Cuando todos recibieron sus avisos, `espol-bot ocr` lee las páginas
  escaneadas de cada uno (3 minutos como mucho por persona) con el tiempo que queda antes del siguiente turno.
- Un amigo con el aula desconectada se salta: ni revisión ni OCR hasta que llegue su token nuevo, porque sin token
  no hay aula que leer. El resumen de las 7:00 sí le llega. En el panel y en `espol-bot doctor` su «Sondeo» dice
  «en pausa», y la vigilancia no lo cuenta como caído.
- A la hora de `resumen_diario` hace lo mismo con el resumen, que revisa el aula antes de escribirlo. Si el
  contenedor se reinició justo a esa hora, el resumen sale en el siguiente turno, hasta 2 horas después. Cada
  persona lo recibe una sola vez al día.
- Al arrancar, espera 3 minutos a que el puente de WhatsApp se conecte y corre una vuelta, sin esperar el turno.
- Si una vuelta dura más que el intervalo (un libro escaneado, muchos amigos), la siguiente empieza apenas
  termina, sin saltarse el turno.
- Para ver que corre: en la Terminal, `s6-svstat /run/service/vinci-sondeo`. Desde tu PC,
  `vinci-check remote logs bot --grep "sondeo --todos"` muestra una línea por vuelta, con cada persona y cuánto
  tardó.
- Para correr una vuelta a mano: `espol-bot sondeo --todos` o `espol-bot resumen --todos`.

En una PC o una laptop sin Docker, la revisión y el resumen siguen como cron jobs de Hermes.

## Pasar tu Vinci de la PC al servidor

La mudanza lleva la memoria, los cuadernos, los amigos, el material y la sesión de WhatsApp. No tienes que vincular
el chip otra vez.

1. En tu PC, apaga el gateway: `hermes gateway stop`.
2. Corre `.venv/bin/python deploy/move.py export`. Crea `vinci-export.bin`, cifrado, en una carpeta temporal propia, y
   te muestra la clave y la carpeta. No pegues la clave en un chat.
3. Sirve solo esa carpeta con un túnel temporal: corre el `python3 -m http.server 8765 --directory …` que te mostró el
   paso 2, y `cloudflared tunnel --url http://localhost:8765` en otra terminal. No sirvas la carpeta del repo: ahí
   está tu `secrets.env` sin cifrar.
   Si elegiste un archivo de salida con `export ARCHIVO`, copia únicamente ese archivo a una carpeta vacía antes
   de servirlo. La exportación con ruta personalizada no muestra un comando para publicar su carpeta.
4. En Coolify, abre la **Terminal** del contenedor de Vinci y corre `vinci-move import https://…/vinci-export.bin`.
   Escribe la clave cuando la pida. Vinci corrige las rutas de tu PC, guarda aparte lo que ya había en el volumen y
   enciende el gateway.
5. Cierra el túnel y borra la carpeta temporal.
6. En tu PC, aparta los perfiles de Vinci para que tu gateway no los vuelva a encender:
   `mkdir -p ~/.hermes/vinci-en-servidor && mv ~/.hermes/profiles/{vinci,vinci-*,amigo-*} ~/.hermes/vinci-en-servidor/`.

## Vincular WhatsApp en el servidor

Solo hace falta en una instalación nueva, porque la mudanza ya trae la sesión. En la Terminal del
contenedor:

1. Corre `hermes gateway stop`.
2. Corre `espol-bot whatsapp-vincular 593…` con el número de Vinci, y escribe el código en el celular.
3. Corre `espol-bot hermes-perfil`. Enciende WhatsApp en el gateway, ahora que hay sesión.
4. Corre `hermes gateway start`.

Desde la Terminal de Coolify usa siempre `espol-bot`, `vinci-check`, `vinci-move` y `hermes` tal cual: los cuatro corren como el
usuario de Hermes, y así no dejan archivos que el gateway no pueda leer.

Desde tu PC, `vinci-check remote` hace lo mismo sin la Terminal: logs, comandos y archivos del contenedor, con una
clave propia ([«El agente desde tu PC»](panel.md#el-agente-desde-tu-pc)).

## En una laptop vieja en casa, sin Docker

Una laptop con Omarchy sirve de servidor con la misma instalación que una PC: Hermes, `setup.sh` y el gateway
como servicio. Vinci no abre puertos, así que el router no cambia. Para entrar desde fuera de casa, usa Tailscale
(una red privada entre tus equipos).

1. En la laptop, desde el menú de Omarchy: **Setup → Security → SSHD** (con tu llave de GitHub) e
   **Install → Service → Tailscale**. Instala Tailscale también en tu PC, con la misma cuenta.
2. Haz que la tapa cerrada no la suspenda: `HandleLidSwitch=ignore` y `HandleLidSwitchExternalPower=ignore` en
   `/etc/systemd/logind.conf.d/`, y reinicia.
3. En la laptop, inicia sesión en Claude Code (`claude`, luego `/login`). Hermes usa esa sesión para Claude.
4. Instala Hermes con su instalador oficial, en la misma versión que tu PC (`--commit`), clona este repo y
   corre `./setup.sh`.
5. Pasa los datos, los perfiles `vinci*` y `amigo-*`, la sesión de WhatsApp y `secrets.env`. Si el usuario cambia,
   corrige las rutas viejas en los archivos y en las bases (`_rewrite_paths` de `deploy/move.py`).
6. Corre `./setup.sh` otra vez, ya con el puente de WhatsApp instalado, y luego `hermes gateway install`.
7. En tu PC, aparta los perfiles de Vinci y la sesión de WhatsApp, y apaga `WHATSAPP_ENABLED` en `~/.hermes/.env`.

Si el disco de la laptop está cifrado, pide su clave en cada arranque: después de un corte de luz, Vinci espera
a que alguien la escriba en la laptop.

Comandos para el día a día en esa instalación, desde la carpeta del repo:

```bash
./setup.sh                                 # instala o actualiza perfiles, crons y `aula`; manda un mensaje de prueba
./setup.sh --skip-deps --sin-pruebas       # lo mismo, sin tocar .venv ni llamar a Canvas o Telegram
.venv/bin/espol-bot doctor                 # sondeo, lectura del aula y cadena del token (solo lee)
.venv/bin/espol-bot mantenimiento --todos  # una renovación: la tuya y luego la de cada amigo
.venv/bin/espol-bot sondeo --todos         # una revisión del aula, igual (también `resumen --todos`)
.venv/bin/espol-bot ocr --segundos 180     # lee las páginas escaneadas que esperan
.venv/bin/espol-bot album-regalo "<motivo>"  # un sobre de regalo para todos (`--para <amigo>`: solo para esa persona)
.venv/bin/espol-bot academico              # qué tiene la copia del Académico (solo lee)
.venv/bin/espol-bot calendario-espol       # lee ya el calendario oficial de ESPOL: los próximos 60 días
systemctl --user status vinci-panel        # el panel, en 127.0.0.1:8787
hermes gateway status                      # también: start, stop, restart
vinci cron list                            # la revisión, la renovación y el resumen de las 07:00
tail -f ~/.hermes/logs/gateway.log         # registro del gateway
tail -f ~/.local/share/espol-academic-bot/bot.log   # registro del sondeo, el horario y los botones
```
