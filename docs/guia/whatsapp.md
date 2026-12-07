# Vinci en WhatsApp

WhatsApp es el canal principal de Vinci, a través del puente de WhatsApp de Hermes. Con `[channels] telegram = false`
en `config.toml` (lo normal), Vinci te habla solo por aquí: lleva todas tus materias en un solo chat, y los bots de
materia de Telegram quedan apagados sin borrarse. Con `telegram = true` vuelven, y WhatsApp recibe una copia de cada
aviso. Usa un número aparte (un chip
prepago basta): el puente es un cliente no oficial, y WhatsApp puede bloquear el número que lo usa. No pongas tu
número personal.

1. Pon tu número en `secrets.env`: `WHATSAPP_CAPTAIN=593…` (código de país, sin «+» y sin el 0 inicial).
2. Detén el gateway: `hermes gateway stop`.
3. Corre `.venv/bin/espol-bot whatsapp-vincular 593…` con el número de Vinci. Te muestra un código de 8 letras.
4. En el celular con el chip de Vinci, abre WhatsApp → Dispositivos vinculados → Vincular con el número de
   teléfono, y escribe el código.
5. Corre `./setup.sh` y arranca el gateway: `hermes gateway start`.

**Páginas dentro de WhatsApp.** El formulario del token, el panel de entregas y tus notas llegan como un botón. No hace falta
escribir `/entregas` ni `/token`: el panel llega al final del resumen de las 7:00, y Vinci te lo manda cuando le
preguntas «¿qué tengo pendiente?» en privado. Entonces su respuesta es corta: lo atrasado y lo que vence hoy o
mañana. Si preguntas «¿cómo voy en notas?», te manda «📊 Ver mis notas», con todas tus materias ([la calculadora](uso.md#la-calculadora-de-notas)). Si tu token dejó de funcionar o le preguntas cómo poner uno nuevo, Vinci te manda el formulario. Si le pides repasar un tema o una explicación larga, te manda «📚 Abrir el repaso» ([los repasos](uso.md#repasos-interactivos)). En un grupo
no manda esas páginas, porque tienen tus datos; un repaso sí, porque solo trae el material del curso. En el iPhone
y en Android, el botón abre la página dentro de WhatsApp, como un Mini App de Telegram (en Android lo confirmó el
capitán el 2026-12-03). En WhatsApp Web abre otra pestaña: Web no tiene otra forma de abrir una página. `setup.sh` agrega la ruta del botón al puente de
Hermes sin editar su `bridge.js` (`hermes/whatsapp/vinci-bridge.js`). Si el puente no la tiene, la página llega
como enlace. Las pruebas están en `experiments/whatsapp-webview/`.

**El relé: lo que la página manda de vuelta.** WhatsApp no tiene la forma de Telegram de pasarle al bot lo que hace
una página. El relé es un Worker de Cloudflare, gratis y sin tarjeta, que hace de buzón. La página deja ahí tu token
cifrado o la entrega que marcaste. Tu PC lo recoge cada 3 segundos mientras un enlace está abierto, sin abrir
ningún puerto. Vinci te confirma en el chat. El relé solo ve el texto cifrado, que únicamente tu PC puede abrir.
Sin relé, la página te da el texto cifrado para pegar en el chat, y marcar una entrega abre el chat con `/marca …`
escrito. La página del Académico también usa el relé en los dos sentidos: deja ahí tus datos cifrados y lee de ahí la
imagen del CAPTCHA y cómo va el ingreso; sin relé no funciona.

Para publicar tu relé:

1. Crea una cuenta en [Cloudflare](https://dash.cloudflare.com/sign-up) con tu correo. No pide tarjeta.
2. Corre `npx wrangler login` y pulsa «Allow» en el navegador.
3. Elige el subdominio de tu cuenta en Workers (el panel de Cloudflare lo pide la primera vez).
4. En la carpeta `relay/`, corre `npx wrangler deploy`. Anota la dirección `https://vinci-relay.<subdominio>.workers.dev`.
5. Crea una clave: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
6. Guárdala en el relé: `npx wrangler secret put RELAY_TOKEN` (pega la clave cuando la pida).
7. En `secrets.env`, pon `WHATSAPP_RELAY_URL=<la dirección>` y `WHATSAPP_RELAY_TOKEN=<la clave>`.
8. Corre `./setup.sh` y reinicia el gateway: `hermes gateway restart`.

**Tu chat.** Escríbele a Vinci por privado: tu aula, tu memoria y todas tus materias. WhatsApp no tiene botones, así
que cada tarjeta te llega como mensaje con una **encuesta**: votar «✅ Hecho», «✅ Ya lo entregué», «✅ Guardar
horario», «Guardar esquema», «📤 Entregar» o «👥 Unirme» hace lo mismo que el botón de Telegram, sin pasar por el modelo. Cambiar
el voto lo deshace.

**Unirte a un grupo del aula.** Si el profe abrió la inscripción a grupos (un equipo de proyecto, «Semana 7 6»),
dile «agrégame al grupo 6 de Semana 7 de Dirección de Proyectos». Te manda el grupo, quién está y el cupo, con una
encuesta «👥 Unirme / No me unas»: te une solo cuando votas Unirme. Si ya estás en otro grupo de ese conjunto, el aula
te saca de él, y la tarjeta te lo advierte. «¿Qué grupos tienen cupo en Estadística?» te los lista. En un grupo de
WhatsApp («@vinci agrégame al grupo 6…») la tarjeta sale ahí mismo, pero solo cuenta tu voto: si un compañero vota
Unirme, no pasa nada.

**Una pregunta en varios mensajes.** Si partes una pregunta en varias burbujas («cuánto saqué en la» · «lección de
física»), Vinci espera a que termines y te responde una sola vez. Espera unos 3 segundos si tu mensaje queda a medias
(termina en «de», «y», «quiero» o en coma), casi nada si termina en «?» o en punto, y 1 segundo en lo demás. Nunca
espera más de 20 segundos desde la primera burbuja.

**Solo la respuesta de Vinci.** Si le escribes mientras todavía responde, Vinci toma tu mensaje nuevo sin avisar
«Redirected current run». Tampoco te llegan los avisos internos de Hermes, como «💾 Self-improvement review» cuando
Vinci actualiza su memoria.

**Tus materias, en un solo chat.** No hay un bot por materia: Vinci sabe de qué materia hablas en cada mensaje.
1. Si nombras la materia («en Estadística: no entendí la varianza»), usa esa.
2. Si respondes a un aviso, a un brief o a un resumen de apuntes, usa la materia de ese mensaje.
3. Si nombraste una materia en las últimas 3 horas («estamos en Física»), lo que mandes sin materia (una foto, una
   nota de voz, «anota…») es de esa. Si a la vez estás en clase de otra, te pregunta cuál.
4. Si mandas una foto o una nota de voz durante tu clase, o hasta una hora después, usa la materia de esa clase
   según tu horario.
5. Si nada de eso alcanza, te pregunta cuál es.

Cada materia tiene su cuaderno: lo que se vio en clase, tus dudas, los temas que te cuestan, las fotos de la pizarra y
tus notas de voz. Vinci te confirma dónde guardó cada cosa («📘 Estadística · guardé la foto»); si se equivocó, dile
«era de Cálculo». Vinci solo guarda un archivo en el chat donde lo mandaste: una foto que mandaste en un grupo se
guarda desde ese grupo, no desde tu chat privado.

**El brief antes de cada clase.** 30 minutos antes de cada clase de tu horario (`brief_minutos_antes`), Vinci te
manda el brief a este chat: repaso de la clase anterior, lo que vence, material nuevo, conceptos clave y una pregunta
para el profesor. Si le respondes, Vinci sabe que hablas de esa materia. En vacaciones o con las clases suspendidas, pon en `sin_clases_hasta` el día en que vuelven: hasta entonces no llegan briefs ni avisos de clase. Los apuntes de tu computadora (`[notes]
folder`) también llegan aquí: las preguntas `//vinci` y el resumen con feedback al terminar la clase.

**Novedades y todo lo que hace Vinci.** Cuando Vinci aprende algo nuevo, te llega una vez «🆕 Novedades de Vinci»,
de día, con un ejemplo para probar cada novedad. Debajo viene el botón «✨ Todo lo que hace Vinci»: una página con
cada función por tema y un ejemplo que tocas para mandárselo a Vinci, ya escrito. El mismo botón te llega cuando le
preguntas «¿qué puedes hacer?». Si recién conectas tu aula, no te llegan las novedades: todo es nuevo para ti.

**Tus avisos.** Cada aviso del aula, los recordatorios y el resumen de las 7:00 te llegan a tu chat de WhatsApp, con
su encuesta en vez de botones. Si le pides un aviso a una hora exacta («avísame a las 6 que imprima el informe»,
«recuérdame cada hora hasta las 7 que haga el control»), Vinci lo programa y te llega a esa hora, sin el modelo. «Hazme
acuerdo» también vale. Ese recordatorio llega con una encuesta: «⏰ En 1 hora» o «🌙 Mañana a esta hora» lo vuelve a
programar, y «✅ Ya está» lo deja ahí. Si pides que no se te pase una tarea del aula, Vinci te dice cuándo te avisa
solo (24 h y 3 h antes, si aún no la entregas) y nunca te promete un aviso para una tarea ya vencida.

- **Lo que muestran los Módulos.** «¿Hay grabación de la clase de Estadística?», «pásame el link del Perusall»: Vinci
  lee los Módulos del aula como tú los ves, con las grabaciones y videos, Perusall, el ID de Zoom que el profesor
  escribió entre los ítems y lo de cada semana, y te pasa el enlace del aula de cada uno. No ve un video por dentro.
- **Lo que pide una tarea.** «¿Qué pide el taller 2?»: Vinci lee la consigna que escribió el profesor y los
  archivos que trae. No hace falta el nombre exacto: «el taller de integrales» la encuentra entre todas las del
  semestre, también las entregadas; si dos encajan, te pregunta cuál, y si le dices «esa no es», busca otra. Para tus
  dudas sobre esa tarea busca primero en sus anexos, y separa lo que pide la tarea (con su cita) de lo que te sugiere.
- **Lo que de verdad pasó.** Vinci no te dice «ya lo entregué» si solo preparó el PDF: en cada mensaje sabe qué PDF
  espera tu voto y cuál se subió, falló o cancelaste en las últimas 24 horas.
- **Entregar una tarea.** Mándale las fotos de tu deber hecho a mano, o tus archivos (PDF, Word, Excel, ZIP,
  código), y dile de qué tarea es («entrégalo en el deber 3»). Con fotos arma un PDF; los archivos van tal cual. Te
  llega lo que va a entregar con la encuesta «📤 Entregar / Cancelar», y se sube al aula solo con tu voto. Si la
  tarea no acepta ese tipo de archivo, te lo dice antes. En un grupo, responde al archivo de un compañero con
  «@vinci sube esto al deber 3»: la encuesta te llega por privado y, al entregar, Vinci avisa en el grupo.
- **Hacer un taller.** «Mira el taller de sostenibilidad, haz lo que pide y dame el PDF»: Vinci lee el enunciado y
  el documento del profe, saca lo que pide del material de esa semana y de la web, te pregunta los integrantes si es
  en grupo, y te manda un PDF sencillo, como uno hecho en Word (todo en negro, con sus partes y sus tablas), con la encuesta «📤 Entregar / Cancelar».
  Léelo antes de votar: lo escribió Vinci y la nota es tuya. Si algo no va, dile qué cambiar y te manda otro, que
  reemplaza al anterior. Si un sitio que pide el taller no carga, te lo dice en vez de inventarlo.
- **Quiz con encuestas.** `/quiz derivadas`: de 3 a 5 preguntas de tu material, una encuesta por pregunta. Al votar
  te dice si acertaste y por qué, y al final tu puntaje. Si lo dejas a medias para preguntar otra cosa, Vinci te
  contesta eso sin insistir con el quiz; «sigamos con el quiz» te vuelve a mandar solo las preguntas que faltan, al
  final del chat. En un grupo activo, «@vinci /quiz scrum» manda las encuestas al grupo, con opciones 🇦 🇧 🇨 🇩:
  vota quien quiera y cuenta el primer voto de cada uno. Cuando todos los del grupo responden, o a los 15 minutos,
  Vinci manda un solo mensaje con los resultados de todos (con medallas y una mención a cada uno) y las respuestas.
  Esas preguntas salen solo del material del curso, nunca de tu cuaderno.
- **Tengo 20 minutos.** «Tengo 20 minutos para Física»: Vinci mira lo que te cuesta, tus dudas abiertas y lo que
  vence pronto, te propone qué cabe en ese tiempo y lo hacen paso a paso, con ejercicios de tu material. Al final te
  pregunta si guarda en el cuaderno lo que te costó; el próximo quiz o la próxima sesión empiezan por ahí.
- **Jurado de exposición.** «Hazme de jurado para la exposición del proyecto»: dile el documento o la tarea con su
  rúbrica. Vinci te hace una pregunta a la vez, como el profesor, y después de cada respuesta te dice qué estuvo
  bien, qué faltó y dónde está. Al final, tus fortalezas y debilidades. Es práctica: no te pone una nota.
- **Dejar algo y retomarlo.** Lo mismo vale para una sesión de estudio: «tengo 20 minutos, repasemos derivadas»,
  luego otra pregunta, luego «sigamos». Vinci guarda por dónde iban, aunque el chat empiece de cero o se reinicie.
  Lo que dejas más de 3 días ya no te lo recuerda.
- **Notas de voz y audios.** Háblale en vez de escribir: «¿qué tengo esta semana?» por nota de voz recibe la misma
  respuesta que por texto. Un audio reenviado o un archivo `.m4a` también se entiende. Todo se transcribe en tu PC
  con faster-whisper (`setup.sh` lo instala en Hermes); en un servidor, con una key de Groq (gratis) o de OpenAI.
  Vinci te muestra primero lo que entendió (🎙️). Si no se oyó (silencio, ruido), Vinci te lo dice y te pide repetirla
  o escribirla: no adivina. Si se oyó pero un nombre salió raro, lo entiende por el tema y te dice qué entendió; solo
  pregunta si no sabe qué pides.
- **Respuestas en audio.** Vinci contesta con texto, también a tus notas de voz. Si quieres oír la respuesta, pídela:
  «mándame un audio», «respóndeme por voz» o «léemelo», por escrito o por nota de voz. Te llega una nota de voz y
  el texto, con sus enlaces. Habla con una voz ecuatoriana de Microsoft (Edge TTS, gratis).

**Vinci como un miembro más del grupo.** Cualquiera puede agregar el número de Vinci a cualquier grupo, sin
activar nada: Vinci se presenta como bot y trabaja para ese grupo, con o sin aula.

- *Lee la historia.* Al entrar pide el chat exportado (info del grupo → Exportar chat → Sin archivos, y lo mandan al
  grupo). Si quien lo agrega comparte los mensajes recientes al agregarlo, también los lee. Con eso dice qué
  entendió, de qué va el grupo y qué se pregunta más, y llega con algo hecho.
- *Propone cargos.* Lo que puede hacer por el grupo (avisar tareas, sacar adelante el paseo, llevar las cuentas) sale
  como cargos propuestos. A cada admin le llega por privado «⚙️ Configurar Vinci», una página dentro de WhatsApp para
  prender o apagar cargos, agregar uno, corregirle algo, prender el modo yolo y elegir el color de sus páginas.
  También se corrige por chat: «@vinci Marta no es profe, es la tutora».
- *Pregunta antes.* Por defecto propone y espera el sí. «@vinci modo yolo» lo deja actuar sin preguntar.
- *Los admins deciden.* Cualquiera propone un cambio («@vinci agrega el cargo de llevar las cuentas»): sale una
  encuesta «¿Aplico esto?» y solo cuenta el voto de un admin del grupo (los admins de WhatsApp y quien agregó a
  Vinci). Si vota alguien más, Vinci le avisa que su voto no cuenta.
- *Metas, no solo tareas.* «@vinci la meta es sacar 9 en el proyecto» queda en el grupo y Vinci empuja hacia ella.
- *Lo privado va por privado.* Una nota o algo de una sola persona le llega a su chat; el grupo solo lee que se lo
  mandó.
- *Páginas.* Un calendario, un quiz, una lista o una tabla salen como un botón que abre una página dentro de
  WhatsApp, con el color del grupo.
- *Oye todo, habla poco.* Contesta a quien lo menciona; el resto lo lee. Cada hora, si quedó una pregunta sin
  respuesta que sabe contestar, la contesta; si no, calla.
- *Tu chat junta tus grupos.* Por privado, «qué tengo?» junta lo de todos tus grupos con Vinci.
- *Entre grupos.* «@vinci avísale al grupo del paseo que movimos la reunión» lo pasa a otro grupo donde estés tú
  también.
- *Aprende.* Si le piden algo que todavía no sabe hacer, lo arma por detrás y sigue contestando; lo que aprende le
  sirve en todos los grupos. Lo que sabe de cada persona queda en su grupo.

Un grupo que activas con «@vinci activa este grupo» vuelve al modo del aula de abajo; «@vinci desactiva este grupo»
lo devuelve a miembro.

**Que Vinci se programe (solo tú).** En tu chat privado, «agreguemos esta funcionalidad: …» le pide a Vinci que la
programe: clona el repo, la escribe con sus pruebas, abre un PR y espera los checks. Te llega «🔎 Ver el PR» y la
encuesta «¿Lo subo a main?»: «🚀 Mergear» lo mergea y falta tu clic en Redeploy de Coolify; «🗑️ Descartar» cierra el
PR. Necesita `GITHUB_TOKEN` en `secrets.env` ([instalación](instalacion.md)); el token nunca le llega al modelo.

**Grupos con el aula.** Agrega el número de Vinci a un grupo y escribe ahí «@vinci activa este grupo». Desde entonces Vinci
contesta a quien lo menciona («@vinci …» o «vinci, …»); el resto de la conversación no le llega. Una nota de voz
no puede mencionar a nadie: Vinci contesta la tuya o la de un amigo con su Vinci si dice «Vinci» o responde a un
mensaje suyo. Las notas de voz de quien no tiene su Vinci ni se transcriben. «@vinci desactiva este grupo» apaga el
aula ahí: deja de leer el aula de nadie y de mandar avisos, deja de ser de confianza y sigue como miembro. Solo tú puedes encender o
apagar un grupo, y la frase va sola en el mensaje: «¿cómo se activa este grupo?» o «manda los avisos de ayer» no
cambian nada.

**Avisos en un grupo.** Escribe en el grupo «@vinci activa los avisos». Desde entonces Vinci manda ahí, sin que
nadie se lo pida:

- un recordatorio antes de cada clase de tu horario (los mismos `brief_minutos_antes`), con el aula, si es virtual y
  lo que vence esa semana en esa materia;
- los anuncios nuevos de tus profesores, las tareas nuevas y los cambios de fecha, todo lo de una lectura del aula
  en un solo mensaje.

Los avisos nunca llevan notas, entregas hechas ni tu cuaderno. «@vinci desactiva los avisos» los apaga. Solo tú
puedes encenderlos, y siguen aunque el grupo no conteste preguntas, hasta que desactivas el grupo.

**Grupo de confianza.** En un grupo de amigos que comparten su aula entre sí, escribe «@vinci este grupo es de
confianza» (también enciende los avisos). Ahí los avisos usan el aula de cada amigo con su Vinci que está en el
grupo:

- el recordatorio de clase menciona a quienes están en tu mismo paralelo de esa materia, y en una clase virtual
  trae el enlace de Zoom, Teams o Meet si está en el aula;
- en «Vence esta semana», cada tarea dice quién ya la entregó y menciona a quien le falta;
- las novedades también salen del aula de tus amigos, una sola vez aunque varios tengan la materia, y mencionan a
  quien la ve.

Una nota sale en el grupo solo si alguien la pide. «@vinci este grupo ya no es de confianza» vuelve a los avisos
simples.

En un grupo, Vinci sabe quién le escribe y empieza con su nombre cuando habla de su aula. Da entregas, plazos y
notas solo cuando se los piden, ahí mismo, y nunca pide el token en el grupo: ese aviso llega por privado. Vinci no contesta los
stickers. Después de 4 horas sin mensajes, Vinci empieza la charla del grupo desde cero; tus datos y tu lista no
cambian.

Tu chat privado también empieza de cero después de 4 horas sin mensajes: así Vinci arranca con sus reglas y su
memoria al día. Tus datos, tu lista, tus cuadernos y las notas de cada chat siguen ahí, y te puede buscar lo que
hablaron antes si se lo pides.

Lo que pides para un grupo vale solo en ese grupo. Si escribes «@vinci en este grupo háblanos en plural», Vinci lo
guarda como nota de ese chat y lo tiene presente en cada mensaje de ahí; en tu chat privado te sigue hablando como
siempre. Para quitarla, pídele que olvide esa nota del grupo. Lo que vale en todos tus chats (cómo prefieres las
cosas, tus metas) va a su memoria de siempre.

Lo mismo sirve para repartir un trabajo: «@vinci quedamos en que yo hago la intro y Angel el análisis» queda como
acuerdo de ese grupo, con la fecha. Después, «@vinci ¿quién hacía qué?» se contesta desde ahí. Tu Vinci solo lee
tus mensajes: guarda lo que tú le dices que acordaron.

**Recordatorios para el grupo.** Escribe en el grupo «@vinci recuérdanos mañana a las 9 y el viernes a mediodía que
entregamos las historias de usuario». Vinci te confirma el día y la hora de cada uno, y a esa hora el recordatorio
sale en el grupo, para todos. Si no dices la hora, Vinci usa las 9:00 y te lo dice. «@vinci borra el recordatorio
del viernes» quita uno. Si WhatsApp se cae a esa hora, el recordatorio sale apenas vuelve. Si el servidor estuvo
apagado o WhatsApp caído y un recordatorio se atrasa más de 6 horas, no sale. El Vinci de un amigo también los
programa: «@vinci recuérdanos…» de Angel sale en el grupo igual que uno tuyo.

**Un Vinci para cada amigo.** Cada amigo tiene su propio Vinci, con su token del aula, sus datos y sus notas:

1. En tu chat con Vinci por WhatsApp, escribe `/amigo agregar 0991234567 Angel`.
2. Vinci le escribe a Angel por privado. Primero le manda un video de 40 segundos con lo que hace y el botón «✨ Todo
   lo que hace Vinci». Después le manda un botón a la página del token (la misma de `/token`, en modo WhatsApp).
   Justo después le manda un sobre de bienvenida para su [álbum](uso.md#tu-álbum-de-cartas), que puede abrir ya.
   El video y el botón de funciones salen una sola vez: un enlace nuevo con `/token` no los repite.
3. Angel toca «Abrir» en esa página, crea el token en el aula, lo pega y pulsa «Enviar cifrado a Vinci».
4. El token llega cifrado por el relé. Vinci lo verifica, lee el aula de Angel y le confirma sus materias en su chat.
   Sin relé, la página le da un texto cifrado para pegar en el chat.

Desde ahí, «@vinci qué tengo esta semana» le contesta a Angel con lo suyo y a ti con lo tuyo, en el mismo grupo o
por privado. Su Vinci le avisa de sus tareas nuevas por su chat de WhatsApp y renueva su token como el tuyo.
Si su token se corta, su Vinci le pide reconectar su aula con el botón del formulario, una vez al día y solo
entre las 8:00 y las 21:00. El panel lo muestra en «Personas».
`/amigos` te muestra la lista y `/amigo quitar Angel` borra su Vinci, sus datos y los tokens que creó su cadena.

**Inscripción abierta.** Con `inscripcion_abierta = true` en `[channels]` de `config.toml` (así viene), no hace falta
que agregues a nadie:

1. Alguien que no es tu amigo le escribe a Vinci por privado, con cualquier mensaje.
2. Vinci le manda el mismo video, el mismo enlace y el mismo sobre de bienvenida de `/amigo agregar`, y a ti te
   avisa: «🆕 Darío le
   escribió a Vinci…».
3. Cuando conecta su aula, queda como un amigo más y te llega «✅ Darío ya tiene su Vinci». Su siguiente mensaje ya
   lo contesta su propio Vinci, sin reiniciar nada ni esperar tu permiso.

Hasta que pega un token válido del aula, Vinci no usa el modelo con esa persona: solo un desconocido con cuenta de
ESPOL llega a tener su Vinci. El enlace dura un día; si vence, la persona escribe `/token` y le llega otro. Vinci
acepta como máximo `cupo_amigos` amigos (40 si no lo cambias), contando a los que aún no pegan su token; con el cupo
lleno, le dice que vuelva en unos días. Para sacar a alguien, usa `/amigo quitar`.

**Comandos por WhatsApp.** Tú y cada amigo con su Vinci tienen los mismos comandos, cada uno sobre su propia aula,
y Vinci los contesta sin gastar tokens:

| Comando | Qué hace |
|---|---|
| `/start` | Saluda y muestra los comandos |
| `/estado` | La salud del sistema, como en Telegram |
| `/token` | Una imagen con los pasos para crear el token en el aula, y un botón a la página del token: su botón «Abrir» te lleva a donde se crea, lo pegas y pulsas «Enviar cifrado a Vinci». Sin relé, pegas en el chat el texto que te da |
| `/entregas` | Un botón a tu panel de entregas (el mismo dashboard de Telegram). También llega al final del resumen de las 7:00 y cuando preguntas «¿qué tengo pendiente?». Marcar una le llega a Vinci por el relé y te confirma en el chat. Sin relé, abre este chat con `/marca …` escrito: envíalo y cuenta como entregada |
| `/quiz <tema>` | Un quiz corto con encuestas: al votar cada pregunta te dice si acertaste. En un grupo, las encuestas salen en el grupo, y los resultados de todos llegan cuando todos responden o a los 15 minutos |
| `/cambio` | Tus cartas repetidas del álbum, y quién tiene repetidas las que te faltan. `/cambio Angel Bosque protector por Lago ESPOL` le ofrece a Angel tu repetida por la suya: le llega una encuesta y, si acepta, Vinci cambia las dos cartas. El botón «🔁 Ver los cambios» abre «Cambios» en el álbum, donde eliges el cambio con un toque. [Más sobre los cambios](uso.md#cambiar-cartas) |
| `/canje` | 3 de tus cartas repetidas por un sobre nuevo. Vinci entrega primero las más comunes y nunca tu última copia. Desde un grupo, te contesta por privado. [Más sobre el canje](uso.md#canjear-repetidas-por-un-sobre) |
| `/ranking` | Quién tiene más cartas del álbum, entre quienes entraron al ranking. `/ranking entrar` te pone en él y `/ranking salir` te saca. El botón «🏆 Ver el ranking» lo abre en el álbum, y ahí tocas a alguien para ver sus cartas. [Más sobre el ranking](uso.md#el-ranking-del-álbum) |
| `/taws` | Si eres de TAWS, te abre la sección TAWS del álbum con tu primer sobre del club. Vinci te busca en la lista de taws.espol.edu.ec; si no estás, le pregunta al capitán. [Más sobre la sección TAWS](uso.md#la-sección-taws) |
| `/mal` | Avisa que la última respuesta de Vinci estuvo mal. Vinci guarda tu último mensaje y lo que te contestó para quien lo mantiene; `/mal la fecha estaba equivocada` le dice además qué falló. Si lo manda un amigo, al capitán le llega un aviso. |
| `/new`, `/usage`, `/stop`, `/help` | Los comandos de Hermes, igual que en Telegram |

En un grupo, `/estado`, `/token`, `/entregas`, `/marca` y `/canje` te contestan en tu chat privado, y el grupo lee «Te lo mandé por
privado». Lo mismo pasa con tus páginas («Tu semana», «Tus notas», tu álbum), el botón «🎓 Conectar Académico» y las
encuestas de tus tarjetas («Ya lo entregué», el horario, una entrega). Las de un quiz sí salen en el grupo. Si
conectas el Académico desde un grupo, Vinci contesta tu pregunta en ese grupo.

El Vinci de cada amigo tiene además su lista de pendientes («anota: …», con sus recordatorios), los recordatorios a
una hora para su chat o el grupo, su calculadora de
notas con el esquema que guarda con su voto, y los recordatorios del aula con la encuesta «✅ Ya lo entregué».

En un grupo activo, Vinci también le contesta a quien todavía no tiene su Vinci, como invitado: charla, explica,
busca en la web, el material de los cursos, exámenes anteriores, diapositivas, resúmenes en PDF y un quiz en el grupo. No ve su aula ni le muestra nada
tuyo, y si pide sus tareas o sus notas, le dice que le escriba por privado para conectar su aula. Los comandos
(«@vinci /estado») son solo para quien tiene su Vinci: los de un invitado no reciben respuesta. Esas respuestas usan tu modelo. Los datos de cada amigo viven en `amigos/<nombre>/` de la carpeta de datos, con su propio
`secrets.env`.
