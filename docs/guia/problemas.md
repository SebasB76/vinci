# Límites y problemas

## Límites conocidos

- **Sección TAWS del álbum:** `/taws` busca tu nombre del aula virtual en la lista de taws.espol.edu.ec. Si la web
  cambia, no responde o tu nombre está escrito distinto, Vinci no te encuentra y le pregunta al capitán.
- **Entregar desde un grupo:** Vinci toma el archivo al que respondes solo si llegó al grupo después del último
  reinicio de Vinci (el puente de WhatsApp los guarda en memoria). Si es más viejo, pide que lo reenvíen y responde
  a ese.
- **Repasos interactivos:** el repaso va dentro del enlace, así que trae de 2 a 12 bloques, y Vinci acorta lo que no
  cabe. Lo que respondes no se guarda: si recargas la página, el quiz empieza de cero.
- **La vigilancia:** Vinci te avisa por WhatsApp cuando el Vinci de alguien falla, revisando cada 10 minutos. Si el
  servidor o el WhatsApp de Vinci se caen, no puede avisarte: eso lo ves en Coolify (**Unhealthy**) o en el panel.
- **El panel desde Coolify:** con el enlace de la clave ves todo menos el texto de los chats, también los tuyos.
- **Inscripción abierta:** Vinci reconoce a quien le escribe por su número de WhatsApp. Si WhatsApp solo le muestra
  un identificador interno, no puede mandarle el enlace: agrégalo con `/amigo agregar`.
- **Correo del profe:** Vinci te da el correo de un profesor o ayudante solo si el aula te lo muestra en
  «Personas»; si lo esconde, te dice su nombre y te manda al buzón del aula. Vinci lee esa lista una vez por semana.
- **Buzón del aula:** Vinci guarda solo los mensajes de profesores y ayudantes, de las materias en curso y de los
  últimos 4 meses. Un mensaje fuera de una materia (sin curso) no lo ve.
- **Foros:** Vinci sabe si participaste y quién te respondió solo en los foros con actividad reciente; un foro
  viejo y quieto lo abre cuando alguien vuelva a escribir. Un foro que pide publicar antes de ver las respuestas
  sale como «no has participado» hasta que publiques.
- **Revisiones entre pares:** Vinci las busca solo mientras alguna tarea del aula las pide.
- **Vinci como miembro de un grupo:** WhatsApp no le pasa a un miembro nuevo los mensajes de antes. Vinci los lee del
  chat exportado que le mandan, o de los mensajes recientes que quien lo agrega comparte al agregarlo (eso necesita
  que el WhatsApp de Vinci se haya vinculado con `espol-bot whatsapp-vincular` desde esta versión). Las páginas de
  configuración guardan por el relé: sin relé, los cambios se hacen por chat. Los admins que Vinci reconoce son los
  de WhatsApp y quien lo agregó; si el puente no puede leer el grupo, nadie queda fuera de decidir.

- **Crear muchos bots seguidos:** Telegram puede pedirte esperar antes de crear otro. Vinci no se entera: vuelve
  a pulsar «➕ Crear» cuando pase ese tiempo. La tarjeta de «arma mi equipo» muestra hasta 8 botones «Crear» a la
  vez; con más materias, crea esas y pídela otra vez.
- **20 bots por cuenta:** Telegram deja tener como máximo 20 bots por cuenta, contando a Vinci y a los que ya
  tengas. Archivar un bot no lo borra de Telegram; para liberar espacio, bórralo en @BotFather con `/deletebot`.
- **Archivos de más de 20 MB:** un bot de Telegram no puede descargar lo que le mandas si pesa más de 20 MB, así
  que no le llega. Para el libro principal, pon el PDF en `libros/<CÓDIGO>/` de la carpeta de datos. El material
  del aula no tiene ese límite: se baja directo del aula (hasta `material.tamano_maximo_mb`).
- **Qué se puede leer:** el texto de PDF, PPTX, DOCX, XLSX (Excel) y páginas web. Un PDF escaneado se busca por su texto de OCR
  (con `tesseract` instalado), que falla en fórmulas, figuras y letra a mano: eso Vinci (o, con Telegram, el bot
  de su materia) lo mira como imagen, de una en una. Un libro escaneado de 300 páginas tarda unos 10 a 15 minutos de OCR, repartidos en
  los sondeos. Un Google Docs, Drive, SharePoint
  o Dropbox se lee solo si se abre sin iniciar sesión («cualquier persona con el enlace»); si pide tu cuenta de
  ESPOL o de Google, el bot te lo dice y te pide el PDF. Los videos, formularios, carpetas, OneDrive personal y
  Teams solo quedan listados con su enlace, para que los abras tú.
- **Solo se busca en lo ya leído:** del catálogo, solo el sílabo se baja por su cuenta; el resto lo baja Vinci (o,
  con Telegram, el bot de la materia) cuando le hace falta.
- **La materia de una foto o una nota de voz:** sin nombrarla, Vinci la elige por tu horario solo durante la clase
  o hasta una hora después. Fuera de eso te pregunta en un mensaje, sin encuesta.
- **Qué prueba una cita:** que el bot leyó esa página de ese archivo en ese chat, en las últimas 12 horas; no que la
  página diga exactamente lo que el bot resume. Ábrela con su enlace si te importa el detalle.
- **Recordatorios de un grupo:** solo tu Vinci los programa; el Vinci de un amigo no escribe en un grupo por su
  cuenta. Salen con un margen de unos 30 segundos. Si WhatsApp está caído, salen cuando vuelve; no salen si el
  servidor estuvo apagado o WhatsApp caído más de 6 horas después de su hora.
- **Sobres del álbum:** Vinci ve una entrega a tiempo en el próximo sondeo del aula, unos 10 minutos después. Una
  entrega que marcas con «✅ Ya lo entregué» antes de su fecha también da sobre. Las figuras de ESPOL todavía no
  están en el catálogo (`docs/album/cards.json`). El arte cifrado de una carta lo abre cualquiera que tenga un enlace
  de Vinci: si reenvías el enlace de tu sobre, quien lo recibe también ve las caras.
- **Notas de voz:** se transcriben si tu Hermes tiene cómo; si no, el bot guarda el audio sin transcribir.
- **La voz de Vinci:** Edge TTS usa un servicio gratis de Microsoft que no es oficial. Si Microsoft lo cambia, Vinci
  no puede mandarte audios hasta que se actualice `edge-tts` en el `Dockerfile`.
- **WhatsApp no es oficial:** el puente de Hermes es un cliente no oficial de WhatsApp (Baileys). WhatsApp puede
  bloquear el número de Vinci, por eso va en un chip aparte. En WhatsApp no hay botones: los avisos de un amigo
  llegan como texto.
- **Tu PC tiene que estar encendida:** con la PC apagada o el gateway detenido no hay avisos ni briefs. Lo que le
  escribas a un bot mientras tanto te lo responde al volver, y los cambios del aula llegan en la siguiente revisión;
  el brief de una clase que ya empezó no se manda.
- **Token de Canvas con el gateway caído:** en el servidor, el servicio `vinci-mantenimiento` renueva el token tuyo y
  el de cada amigo aparte del gateway, así que la cadena sigue aunque el gateway se cuelgue. Un aviso que no pudo
  salir por WhatsApp sale en una corrida siguiente. En una PC, la renovación corre en el gateway: con el gateway
  detenido más de una hora, la cadena se corta.
- **Avisos en fila en el servidor:** el servicio `vinci-sondeo` revisa el aula de cada persona una tras otra, no
  todas a la vez: con muchos amigos, el último de la fila recibe su aviso unos minutos después, y el resumen de
  las 7:00 puede llegar a las 7:05. Un libro escaneado ya no atrasa a nadie: sus páginas se leen al final de la vuelta.
- **Aula desconectada, avisos en pausa:** mientras Canvas rechace el token de un amigo, el servidor no revisa su aula:
  no le llegan avisos ni recordatorios de entregas, solo el resumen de las 7:00 (con lo último que se leyó) y, cada
  día, el formulario para reconectarla. Todo vuelve en la siguiente vuelta tras su token nuevo.
- **Materias sin código ESPOL:** un curso del aula sin un código reconocible (como `MATG1049`) no recibe bot;
  Vinci te lo dice en la tarjeta del equipo.
- **El aula pide calma:** el sondeo espacia sus consultas, baja solo los sílabos (hasta 50 MB por revisión) y
  sigue a lo más 60 enlaces por revisión hacia el material que solo un enlace muestra; lo demás, en las siguientes.
  La primera vez, el catálogo completo puede tomar varias revisiones. Si el aula pide bajar el ritmo, el sondeo no
  la vuelve a leer durante una hora.

- **El Académico, probado contra una imitación:** la prueba E2E entra a un Académico falso que se comporta como
  ASP.NET (VIEWSTATE, EVENTVALIDATION, ingreso en dos pasos, CAPTCHA) y copia la forma de las páginas reales. Si
  ESPOL cambia una página, el lector puede necesitar ajustes. Corre `.venv/bin/espol-bot academico --conectar --html
  …` para ver qué lee con tu cuenta.
- **La malla viene del Académico:** Vinci la lee de mallacurricular.espol.edu.ec con el enlace que trae
  «Información General», así que solo se actualiza cuando reconectas el Académico. Si esa página cambia o no
  responde, Vinci te pide una foto o el PDF de la malla; revisa lo que leyó antes de decirle que la guarde.
- **El promedio simulado es un estimado:** el portal no publica su fórmula. Vinci suma a tu promedio del portal el
  cambio que da el promedio ponderado por créditos, que se acerca al del portal en unas décimas.
- **El calendario de ESPOL depende de su web:** Vinci lee la tabla de la página una vez al día. Si ESPOL cambia la
  forma de la página, el lector puede necesitar ajustes; corre `.venv/bin/espol-bot calendario-espol` para ver qué
  lee.
- **El promedio del curso, solo si el profe lo muestra:** Canvas lo da cuando el profe deja ver las estadísticas
  de la tarea.
- **El Académico sin relé, tampoco:** sin el relé la página no puede mostrarte el CAPTCHA.

## Solución de problemas

| Síntoma | Qué hacer |
|---|---|
| `No encuentro Hermes Agent en ~/.local/bin/hermes` | Instala Hermes, o indica dónde está: `HERMES_BIN=/ruta/a/hermes ./setup.sh`. |
| `Faltan valores en secrets.env: …` | Completa esas claves (pasos 1 a 4) y vuelve a correr `./setup.sh`. |
| `⚠ Telegram no aceptó el mensaje` | Mándale `/start` a tu bot de Vinci y revisa `TELEGRAM_BOT_TOKEN`. |
| `⚠ No pude leer el aula virtual; revisa CANVAS_TOKEN` | El token inicial no funcionó durante el setup. Crea otro (paso 3) y mándaselo a Vinci con `/token` (o ejecuta `.venv/bin/espol-bot resembrar`). |
| Vinci dice que la cadena del token se cortó | Crea un token nuevo en tu perfil del aula y pégalo con el botón «🔑 Pegar token» de ese mismo aviso: [el formulario](uso.md#token-nuevo-desde-telegram-token) lo cifra en tu celular y la renovación se reanuda. |
| El formulario de `/token` dice que venció o que era de un `/token` anterior | Usa el botón del mensaje más reciente de Vinci, o mándale `/token`: cada formulario sirve una vez, por 15 minutos (o 24 horas si Vinci lo mandó solo). |
| Vinci te dice «Llevo un rato sin poder leer … de …» | Una parte de una materia falló tres veces seguidas. Lo sigue intentando y el resto funciona normal; te avisa de nuevo si vuelve a fallar después de recuperarse. |
| `⚠ Agrega ~/.local/bin a tu PATH` | Agrégalo en tu `~/.bashrc` (o el de tu shell) para usar `aula`. |
| `vinci: command not found` | `vinci` es el alias que Hermes crea para el perfil; sin él, usa `hermes -p vinci …`. |
| `⚠ El gateway de Hermes no cargó el plugin …` | Reinicia el gateway: `hermes gateway stop && hermes gateway start`. |
| Vinci te responde «No sé de qué materia es ese bot» | Pulsa primero «➕ Crear» en la materia que es, y revoca en @BotFather (`/revoke`) el token que mandaste. |
| No te llega el brief | Revisa que guardaste el horario y que la clase está en él, que el bot está activo y que el gateway corre. Mándale `/start` al bot: te dice cuándo es tu próxima clase y a qué hora llega el brief. |
| No ves el botón «📋 Entregas» en el chat de Vinci | Corre `.venv/bin/espol-bot dashboard`, que lo pone al día ya, y después cierra y abre el chat. Si dice que está apagado, revisa `dashboard.url` en `config.toml`. |
| Un bot no contesta o tarda mucho | Abre el [panel](panel.md): la fila de esa conversación dice cuánto tardó o si quedó sin respuesta, y al tocarla ves en qué paso se quedó. «Errores y avisos» muestra qué falló en Hermes. |
| No te llegan avisos del aula | Mándale `/estado` a Vinci o corre `.venv/bin/espol-bot doctor`: te dice si el sondeo dejó de correr, si la cadena del token se cortó o si un feed falla, y qué hacer. |
| Ningún bot responde | `hermes gateway status`; si está apagado, `hermes gateway start`. Si se apaga al cerrar sesión: `sudo loginctl enable-linger "$USER"`. |
| El modelo no responde o falta la credencial | Configura el modelo en Hermes (`hermes model`). Si usas una `ANTHROPIC_API_KEY` y no el login de Anthropic, cada perfil lee su propio `.env`: agrégala al `.env` de `~/.hermes/profiles/vinci/` y de cada `vinci-<código>` (el setup conserva esa línea). |
| `⚠ Sin OCR (opcional)` o `A tesseract le falta el español` | `sudo pacman -S tesseract` y vuelve a correr `./setup.sh` (sin `--skip-deps`): baja los modelos de español e inglés. Hasta entonces los escaneos se miran como imagen. |
| `⚠ No pude ponerle su foto …` o `… el nombre …` | Telegram pidió esperar o no hubo conexión. `./setup.sh` lo reintenta la próxima vez; también puedes hacerlo en @BotFather con `/setuserpic` o `/setname`. |

Para ver qué pasa:

```bash
.venv/bin/espol-bot doctor                             # sondeo, aula y token, de un vistazo
hermes gateway status                                  # ¿está corriendo?
vinci cron list                                        # sondeo, mantenimiento y resumen de Vinci
tail -f ~/.hermes/logs/gateway.log                     # registro del gateway de Hermes
tail -f ~/.local/share/espol-academic-bot/bot.log      # registro del sondeo, la agenda y los botones
```
