# Uso diario en Telegram

> Con `channels.telegram = false` en `config.toml` (lo normal ahora), Vinci te habla solo por WhatsApp y lleva todas
> tus materias en un chat: mira [whatsapp.md](whatsapp.md). Esta guía es para cuando enciendes Telegram.

## Con Vinci

- «¿Qué tengo pendiente esta semana y en qué orden lo hago?» · «¿Cómo voy en todo?» · «Hazme un plan para el
  parcial de Física».
- «¿Qué dijo el profe de Cálculo?» · «¿Qué notas me publicaron?»
- «¿El profe dejó comentarios en el Avance 1?» → te los cita, con los archivos que adjuntó y la rúbrica
  calificada por criterio.
- «¿Qué me escribió la profe de Programación Web?» · «¿Cuál es el correo del ayudante de Física?» · «¿Con quién
  estoy en el grupo del proyecto?» · «¿Tengo algún foro pendiente?» · «¿Qué hay en el calendario esta semana?»
- «¿Cómo voy en notas?» · «¿Cuánto necesito para pasar Estadística?» · «En Física no hay examen en el primer
  parcial: todo son deberes y laboratorio» → te muestra el esquema para que lo guardes.
- «Tengo esto de Física» + una foto, un PDF o una nota de voz → te dice a qué bot se lo pasó. Si no le queda
  claro de qué materia es, te pregunta antes.
- «¿Qué hay en el cuaderno de Cálculo?» (Vinci lee los cuadernos, pero no los cambia).
- «El libro de Física es el Serway» → lo guarda como libro principal de esa materia.
- «Anota: estudiar cap. 3 de Física para el viernes» · «recuérdame llevar el certificado a secretaría mañana a
  las 10» → lo agrega a tu lista, con una tarjeta y su botón «✅ Hecho».
- Responde a un aviso con «pásaselo al de la materia», o pulsa su botón «🎓 Consultar con …».
- `/quiz derivadas de Cálculo` → se lo pasa al bot de Cálculo, que te manda el quiz en su chat. Si no dices de qué
  materia y el tema no lo deja claro, te pregunta.
- «Arma mi equipo» · «archiva el bot de Física» · «reactiva el bot de Física».

## Con cada bot de materia

Escríbele directo, como a un compañero que se sabe la materia:

- «Hoy vimos la regla de la cadena» → lo anota en su cuaderno como lo visto en clase.
- Una foto de la pizarra o una nota de voz → la guarda en el cuaderno con un resumen (y la transcripción, si es
  audio).
- «No entendí las derivadas implícitas» → te lo explica con el material del curso y lo anota como duda.
- «¿Qué dice el material de la regla de la cadena?» → te lo explica citando «📄 Capítulo 3 - Derivadas.pdf,
  página 2» con su enlace del aula; si preguntas por algo que el material no trae, empieza con «No está en el
  material» ([cómo se revisan las citas](#citas-que-puedes-comprobar)).
- «Explícame el capítulo 3» · «Hazme 5 preguntas tipo examen».
- `/quiz regla de la cadena` → un quiz corto en el chat: tocas la opción, Telegram te dice si acertaste y te
  muestra la explicación con la cita del material. `/quiz` solo te pregunta el tema; también puedes mandarle
  justo después el material (un texto, una foto o un PDF) y el quiz sale de eso.
- «¿Cómo voy en la materia?» · «¿Y si saco 70 en la lección?» · «Saqué 16/20 en la lección de ayer» (una nota que
  no está en el aula).
- «El libro principal es el Purcell», o el PDF del libro → lo usa primero al explicarte y en los briefs.
- Las fotos de un deber hecho a mano → arma el PDF y te lo muestra con «📤 Entregar en …»
  ([más abajo](#entregar-una-actividad-hecha-a-mano)).

Un bot de materia solo sabe de la suya: si le preguntas de otra, te manda con Vinci.

## Tus apuntes de clase

Vinci lee tu carpeta de notas (`~/Notes` por defecto) cada minuto, sin usar el modelo. Para que tus apuntes
lleguen solos:

1. Abre Omawrite y pon la carpeta de notas en `~/.config/Omacom/omawrite.conf`:

   ```ini
   [notes]
   directory=~/Notes
   ```

   Con eso, cada pestaña nueva se guarda sola en `~/Notes` desde la primera letra, con sus capturas en
   `~/Notes/images/`. Al cerrarla, Omawrite te pregunta si la conservas o la borras. (Obsidian u otro editor
   sirven igual: pon su carpeta en `[notes] folder` de `config.toml`.)
2. Escribe en clase como siempre. Si quieres, pon la materia en la primera línea («Estadística 4/10»).
3. Para preguntar algo en plena clase, escribe una línea `//vinci ¿por qué la varianza se divide para n-1?` y
   presiona `Enter`. El bot de la materia te contesta por Telegram, citando el material.

Cómo decide Vinci de qué materia es una nota:

| Lo que hay | Qué hace |
|---|---|
| La materia en la primera línea | Es de esa materia |
| La escribiste en la hora de una clase, y habla de lo mismo que su material | Es de esa materia; Vinci te avisa con «✏️ Cambiar materia» |
| Solo la hora, o solo el contenido | Vinci te pregunta con un botón por materia y «🚫 No es de clase» |
| Nada que la una a una clase (una lista del súper en la noche) | Nada: no sale de tu PC |

Cuando la clase terminó y la nota lleva 15 minutos sin cambios (`[notes] idle_minutes`), el bot de la materia
guarda la nota y una copia de tus capturas en su cuaderno, las mira y te manda «📝 Tus apuntes de …»: el resumen
de tu resumen y feedback comparado con el material. Lo que agregues después llega como una actualización corta. Una nota que ya tenía más de un día
cuando Vinci la vio por primera vez no se lee: activar esto no manda toda tu carpeta de golpe.

## Los botones

| Botón | Dónde aparece | Qué hace |
|---|---|---|
| 🎓 Consultar con … | Debajo de cada aviso del aula | Le pasa el aviso al bot de esa materia, que te responde en su chat (una sola vez por aviso). |
| ➕ Crear … | En la tarjeta de «arma mi equipo» | Empieza a crear el bot de esa materia. |
| 🤖 Crear … | En el teclado, después de «➕ Crear» | Abre la pantalla de Telegram que crea el bot (si Vinci puede gestionar bots). |
| ✅ Guardar horario · ✏️ Corregir | En la propuesta de horario | Guarda el horario, o lo descarta para que le digas qué corregir. |
| 🗄️ Archivar · ♻️ Reactivar · Cancelar | Cuando pides archivar o reactivar un bot | Apaga o vuelve a encender el bot de esa materia. |
| ✅ Ya lo entregué | Debajo de cada recordatorio de una entrega | La cuenta como entregada (en papel, por correo, en el laboratorio): no te la recuerda más ni sale como pendiente. Se vuelve «↩️ Aún no lo entregué», que lo deshace. |
| ✅ Hecho | En la tarjeta de un pendiente de tu lista, su recordatorio y el resumen de las 7:00 | Cierra ese pendiente. Se vuelve «↩️ Deshacer: …» con el nombre del pendiente, que lo deshace. |
| 📤 Entregar en … · ✖️ Cancelar | Debajo del PDF que armó un bot de materia con tus fotos | Revisa otra vez la tarea en el aula y entrega el PDF ahí, o lo descarta. |
| ✅ Guardar esquema · ✏️ Corregir | En la tarjeta de cómo se evalúa una materia (en el chat de Vinci o del bot de la materia) | Guarda esos pesos para la calculadora, o los descarta para que le digas qué cambiar. |

Los botones los atiende el plugin, sin el modelo, y solo responden a tu ID. El modelo puede mostrarte un botón,
pero nunca pulsarlo.

## Entregar una actividad hecha a mano

(Y cualquier archivo: mira [Entregar tus archivos](#entregar-tus-archivos), más abajo.)

1. Tómale una foto a cada hoja, con la cámara de Telegram o del celular. No hace falta escanear.
2. Mándale las fotos al bot de la materia, de una vez, en un álbum. Si quieres, agrega qué tarea es («deber 3»).
3. El bot busca la tarea entre tus pendientes que reciben archivos. Si hay dos o más posibles, te pregunta cuál.
4. Te llega el PDF con «📤 Entregar en Deber 3» y «✖️ Cancelar». Ábrelo y revisa que estén todas las hojas.
5. Pulsa «Entregar». Vinci revisa otra vez la tarea en el aula, sube el PDF y te confirma con el enlace.

Vinci te lo recuerda en el aviso de una tarea nueva y en sus recordatorios: «📸 ¿La hiciste a mano? Mándale las
fotos de las hojas a @…». Lo hace en las materias de `[submissions] handwritten` en `config.toml` (de fábrica,
Estadística) y en cualquier tarea cuyo texto pida escanearla o hacerla a mano, siempre que la tarea reciba PDF.

Si faltaba una hoja o el orden está mal, díselo al bot («falta la hoja 2», «la última va primero»): arma otro PDF,
y el anterior deja de valer. También le puedes mandar un PDF ya escaneado en vez de fotos. El bot no limpia ni
endereza las fotos: sale lo que mandaste, así que tómalas con buena luz.

Antes de subir, Vinci revisa en el aula que la tarea reciba PDF, que siga abierta y que te queden intentos. Si ya
tenías una entrega, la tarjeta te avisa que esta sería un nuevo intento. Si algo falla en el camino (la red, el
token), el botón sigue ahí para volver a intentarlo, y un doble toque no entrega dos veces.

### Entregar tus archivos

¿Hiciste el informe en Word o el proyecto en un ZIP? Mándale el archivo a Vinci por WhatsApp (o varios, hasta 10) y
dile en qué tarea va: «entrégalo en el informe del sprint». Los archivos van tal cual, con el nombre que les pusiste.
Antes de mostrártelos, Vinci revisa que la tarea reciba archivos de ese tipo (si solo acepta PDF, no te ofrece
entregar un Word). Te llegan con la encuesta «📤 Entregar / Cancelar» y se suben al aula solo con tu voto, con los
mismos cuidados que las fotos: la tarea abierta, tus intentos y un voto que no entrega dos veces.

En el grupo de un trabajo también sirve. Si un compañero manda el informe final al grupo:

1. Responde a su archivo (mantén presionado el mensaje y toca «Responder»).
2. Escribe «@vinci sube esto al informe del sprint».
3. Vota «Entregar» en la encuesta que te llega por privado. Solo tú puedes entregar en tu aula.
4. Vinci sube el archivo a tu aula y avisa en el grupo que quedó entregado.

Vinci lee el archivo citado solo si llegó mientras Vinci estaba encendido; si no, pide que lo reenvíen.

## El dashboard de entregas

El botón «📋 Entregas» está al lado del campo de texto, en el chat de Vinci (en WhatsApp, escribe `/entregas`). Al
tocarlo se abre «Tu semana», una página dentro del chat:

- **El resumen arriba:** cuántas entregas vencen en los próximos 7 días, cuántas tienes atrasadas y en qué semana
  del semestre vas. Debajo, una columna por día con una cápsula por entrega, del color de su materia: ves de un
  vistazo qué día está cargado. Al marcar una entrega, su cápsula se apaga.
- **Por día:** las tareas sin entregar y tus pendientes anotados, en secciones (Atrasadas, Hoy, Mañana, cada día de
  la semana, Más adelante y Sin fecha). Cada una dice a qué hora vence, cuánto pesa en tu nota (si la calculadora lo
  sabe) y de qué materia es. «Más adelante» muestra solo las 3 próximas: «Ver N más adelante» abre el resto. Toca el
  círculo de la derecha para marcarla: es lo mismo que «✅ Ya lo entregué» o «✅ Hecho».
- **Por materia:** las mismas entregas, un bloque por materia, con cuántas quedan, una barra de avance y la próxima
  fecha. Primero va la materia con algo atrasado, después la que vence antes.
- **Novedades:** la tercera pestaña. Los avisos del aula de los últimos 7 días, con un punto en lo que no has leído.

<p align="center">
  <img src="../../docs/images/dashboard.png" alt="«Tu semana»: el resumen con las entregas de los próximos 7 días, las atrasadas y una columna por día; las pestañas Por día, Por materia y Novedades; y las entregas en Atrasadas, Hoy y cada día" width="300">
</p>
<p align="center"><sub>Con datos ficticios.</sub></p>

Cómo funciona:

1. Después de cada sondeo en que algo cambió, Vinci arma un resumen con esos datos, lo comprime y lo pone en el
   enlace del botón, después del `#`. Solo cambia el botón de tu chat.
2. La página ([`docs/dashboard/`](../../docs/dashboard/), publicada en GitHub Pages) lee el resumen de su propio enlace.
   No lee nada de ningún servidor. Desde WhatsApp, lo único que envía es la entrega que marcas, al relé de Vinci.
3. Al marcar una entrega, la página abre el chat de Vinci con un `/start` especial. El plugin lo atiende sin el
   modelo, borra ese mensaje, te confirma en el chat y pone al día el botón.

En WhatsApp no hay botón de menú: el panel llega como un botón al final del resumen de las 7:00, con `/entregas`, y
cuando le preguntas a Vinci «¿qué tengo pendiente?» en privado ([WhatsApp](whatsapp.md)).

Si una entrega que marcaste sigue apareciendo, el resumen es anterior a tu toque: cierra la página y ábrela otra vez.
Telegram guarda el botón un rato; si no lo ves, cierra y abre el chat. Para ponerlo al día sin esperar al sondeo,
corre `.venv/bin/espol-bot dashboard`.

## Comandos

- `/start` en cualquier bot: te saluda y te dice qué hace. En un bot de materia, además, cuándo es tu próxima clase
  y a qué hora te llega el brief.
- `/quiz <tema>` en un bot de materia: un quiz corto del tema con su material. En Vinci, se lo pasa al bot de la
  materia.
- `/estado` en el chat de Vinci: la salud del sistema, sin gastar tokens (mira [El estado del
  sistema](#el-estado-del-sistema)).
- `/token` en el chat de Vinci: un formulario para poner un token nuevo del aula sin que Telegram lo lea (mira
  [Token nuevo desde Telegram](#token-nuevo-desde-telegram-token)).
- Al escribir `/` en tu chat con un bot, el menú muestra primero estos comandos y debajo los de Hermes. Si no
  aparecen, cierra y abre el chat: Telegram guarda el menú un rato.
- Por WhatsApp también funcionan `/start`, `/estado`, `/token` y `/quiz`, y además `/cambio`, `/canje`, `/ranking` y `/taws` para el
  álbum, y `/mal` para avisar que una respuesta estuvo mal (mira [Vinci en WhatsApp](whatsapp.md#vinci-en-whatsapp)).
- Los comandos de Hermes también funcionan en cada chat, por ejemplo `/new` (empieza una conversación de cero;
  la memoria y el cuaderno se quedan), `/usage` (tokens y costo de la conversación), `/stop` y `/help`.

## El estado del sistema

`/estado` en el chat de Vinci y `.venv/bin/espol-bot doctor` en la terminal muestran lo mismo, leyendo solo lo que
guardaron el sondeo y el mantenimiento (no llaman al aula ni al modelo):

| Línea | ✅ | Se marca así cuando |
|---|---|---|
| Sondeo | corrió hace poco | ❌ no corre hace más de dos intervalos (60 min con el intervalo de 30); ⚠️ corrió con un problema (el aula o Telegram fallaron) |
| Aula virtual | se leyó con el token hace poco | ⚠️ no se lee hace más de dos intervalos, o Canvas pidió bajar el ritmo |
| Mantenimiento | corrió hace poco | ❌ no corre hace más de 25 min (corre cada 10) |
| Token de Canvas | se renovó hace menos de 50 min | ⚠️ tiene 50 min o más, o la última renovación falló; ❌ tiene una hora o más (ESPOL ya lo invalidó), o Canvas lo rechazó y la cadena se cortó |

Debajo de cada línea con problema va qué hacer (si la cadena se cortó, `/token` en el chat de Vinci; en la
terminal también `espol-bot resembrar`). `espol-bot doctor` termina con código 1 si alguna línea tiene ❌. `/estado`
solo lo contesta Vinci, y solo a ti.

## Token nuevo desde Telegram (`/token`)

Si Vinci pasó más de una hora sin funcionar, el token del aula vence y la cadena de renovación se corta. Para ponerle
uno nuevo no hace falta abrir `secrets.env` ni escribir nada:

1. Abre el aviso de Vinci «La cadena automática del token de Canvas se cortó». Trae un enlace a tu perfil del aula
   y un botón «🔑 Pegar token». Si no lo encuentras, mándale `/token` a Vinci y te llega el mismo formulario.
   Vinci repite el aviso cada 24 horas, y también apenas vuelve después de pasar más de una hora sin funcionar.
2. Toca «🔑 Pegar token»: se abre un formulario dentro de Telegram.
3. Toca «Abrir», junto a «Abre el aula virtual». En el aula, toca «+ Nuevo token de acceso» y copia el token.
4. Vuelve al formulario, pega el token y toca «Enviar cifrado a Vinci».
5. Vinci lo verifica con el aula, lo guarda y reanuda la renovación. Te confirma en el chat.

<p align="center">
  <img src="../../docs/images/token-formulario.png" alt="La página «Conecta tu aula»: la hoja del título, los dos pasos para crear el token, el campo para pegarlo (paso 3) y el botón «Enviar cifrado a Vinci»" width="300">
</p>

Cómo se protege el token:

- **Se cifra en tu celular.** Cada formulario genera un par de llaves de un solo uso. La pública va en el enlace del
  botón y la página (`docs/token/`, publicada en GitHub Pages) cifra el token con ella (RSA-OAEP). Telegram solo
  lleva el texto cifrado y la llave privada nunca sale de tu PC (`secrets.env`, permisos 600).
- **La página solo entrega el texto cifrado.** No carga scripts de terceros (ni el de Telegram). En Telegram se lo
  entrega a Telegram. Desde WhatsApp lo envía al relé de Vinci: su política de seguridad solo le deja conectarse a
  direcciones `workers.dev`.
- **Sirve una vez y vence pronto.** El de `/token` vence en 15 minutos. El que Vinci manda solo vence en 24 horas,
  porque quizá lo ves horas después; si vence sin usarse, Vinci te manda otro al día siguiente. La llave se borra al abrir el primer envío, así que el texto cifrado
  que queda en el historial del chat ya no abre nada. Un envío repetido, el botón de un `/token` anterior o uno
  vencido se rechazan y te llega un formulario nuevo.
- **El modelo nunca lo ve.** El plugin atiende `/token` y el envío antes que Hermes. Si pegas un token del aula
  directo en cualquier chat, el plugin borra el mensaje sin usarlo y Vinci te manda el formulario.

La página sirve para cualquier instalación porque no guarda nada. Si prefieres publicar tu propia copia, cambia
`token_form_url` en la sección `[canvas]` de `config.toml`.

## El material de cada materia

Cada bot de materia tiene un **catálogo** de todo el material del aula y baja solo lo que necesita, sin llenar tu
disco ni el contexto del modelo:

- **El catálogo** reúne cada documento que muestra el aula: la pestaña Archivos (con sus carpetas), los Módulos (con
  las secciones de cada semana, como «ANTES de clase»), las Páginas, el «Programa del curso», los adjuntos y enlaces
  de los anuncios y los enlaces dentro de las tareas, también los archivos que el profesor deja «solo disponibles
  con enlace» y que la pestaña Archivos no muestra. Las copias del mismo archivo se muestran una vez, y el material de un
  semestre anterior (por ejemplo `Slides/2021`) va al final.
- **Qué se baja:** solo el sílabo de cada curso se baja por su cuenta. Lo demás lo baja el bot de la materia cuando le hace
  falta para responderte, y ya bajado se queda.
- **Las dudas sobre una tarea:** con la tarea identificada, la búsqueda mira primero sus anexos y los marca como de
  la tarea; el resto del material puede ser de otra tarea o de otro año, y el bot lo dice así. Los anexos sin bajar
  se bajan en ese momento.
- **El libro principal:** el bot lo saca de la bibliografía básica del sílabo, o se lo dices tú («el libro de Física
  es el Serway», a Vinci o al bot). La búsqueda lo pone primero. Si su PDF no está en el aula, el bot te lo pide
  **una sola vez**: hasta 20 MB se lo mandas por su chat; si pesa más, lo pones en
  `~/.local/share/espol-academic-bot/libros/<CÓDIGO>/` y lo toma en la siguiente revisión del aula.
- **Buscar:** en el texto de lo ya leído, en español y en inglés (mucho material está en inglés), sin repetir la
  misma página de dos copias.
- **PDFs escaneados:** se detectan porque sus páginas casi no tienen texto, y esas páginas se leen con OCR una sola
  vez (mira [PDFs escaneados (OCR)](#pdfs-escaneados-ocr)).
- **Enlaces de fuera:** un Google Docs, Slides, Sheets o Drive, un SharePoint, un Dropbox o la página de un
  profesor, el bot (el de la materia o Vinci) lo abre sin tu cuenta cuando le hace falta, también si viene en un
  anuncio: lo pide como PDF (o su descarga) y, si llega el documento, lo lee como un PDF del aula. Si pide iniciar
  sesión, te dice por qué no se abre y te pide el PDF; lo recuerda, así que no lo vuelve a intentar en cada pregunta
  (dile «ya lo compartieron» y lo prueba otra vez). Un Google Docs se vuelve a leer al día siguiente, porque el
  profe lo sigue editando. Los videos, formularios, carpetas, OneDrive personal y Teams quedan listados con su
  enlace para que los abras tú.
- **Grabaciones y Módulos:** las grabaciones de clase y los videos subidos al aula salen en el catálogo con su
  enlace, aunque el bot no los vea por dentro. Los Módulos se guardan en su orden, con cada ítem (un Perusall, una
  tarea, el ID de Zoom que el profesor escribió como título), así que «pásame el link del Perusall» tiene respuesta.
- **Documentos que le mandas:** un PDF, DOCX o PPTX del curso que le mandas al bot pasa a su material y se puede
  buscar; lo que es tuyo (un deber resuelto, tus apuntes) va al cuaderno.

## Repasos interactivos

Cuando le pides a Vinci repasar un tema o una explicación larga («explícame bien two-phase commit», «ármame un
repaso de la distribución normal para la lección»), te manda un botón **📚 Abrir el repaso**. La página trae lo que
sirve para ese tema:

- **Números y fórmulas** (Estadística, Cálculo, Física): la fórmula con qué significa cada símbolo, un gráfico con
  deslizadores (una función, la normal, la binomial o la de Poisson, con la probabilidad pintada) y un ejercicio
  resuelto que se revela paso a paso.
- **Protocolos y sistemas** (Sistemas Distribuidos, Redes): los mensajes entre nodos uno por uno, con un escenario
  donde todo sale bien y otro con una falla, y un diagrama de arquitectura que recorres.
- **Conceptos y procesos** (Ingeniería de Software, Dirección de Proyectos): código explicado línea por línea, una
  tabla que compara, casos para clasificar, pasos para ordenar y tarjetas para memorizar.

Arriba, una hoja blanca dice la materia, cuánto dura y cuántas preguntas llevas respondidas, con una cápsula por
respuesta: verde si acertaste, roja si no. Al final hay un quiz con tu resultado y las fuentes del material. Cuando bajas, una barra arriba cuenta cuántas
preguntas respondiste; tócala para saltar a la siguiente. Al terminar, **Repasar lo que fallé** te lleva a la primera
que fallaste y **Hacerlo otra vez** reinicia la página. Lo que respondes se queda en la página: Vinci no lo ve. Una pregunta corta la contesta en el chat, y si quieres algo para imprimir, pídele un resumen en PDF. En un
grupo el botón llega al grupo, y el repaso sale solo del material del curso.

## Exámenes anteriores (DSpace)

[DSpace](https://www.dspace.espol.edu.ec) es el repositorio público de ESPOL. Tiene unos 20 000 exámenes de todas
las facultades, del 2007 a hoy, sin solución. Vinci y los bots de materia saben que existe y lo usan solo cuando
les preguntas por exámenes: nada corre en segundo plano.

1. Le pides exámenes a Vinci (de cualquier materia) o al bot de la materia. Puedes pedir años o un parcial.
2. El bot te avisa «🔎 Un momento, busco exámenes anteriores en DSpace…» en el chat donde se lo pediste (por WhatsApp,
   en tu chat o en el grupo) y busca en vivo. Una búsqueda tarda de 1 a
   20 segundos.
3. Los títulos de DSpace no traen el código de la materia, así que el bot busca por el nombre y prueba otras formas
   si la primera no encuentra nada: el nombre completo, abreviado («Prog. Orientada a Objetos»), el nombre viejo o
   una materia parecida.
4. Te da la lista del más nuevo al más viejo, con período, parcial, paralelo y enlace.
5. Si le pides resolver uno, lo baja, lo lee como cualquier PDF del material y lo resuelve pregunta por pregunta,
   citando la página del examen. Te dice que la resolución es suya. Si le pides comparar, lee los más nuevos y te dice
   qué temas salen más y qué preguntas se repiten con otros datos.

Un examen bajado queda en el material del bot (`~/.local/share/espol-academic-bot/dspace/`) y no se vuelve a bajar.
Los Word viejos (`.doc`) no se pueden leer: el bot te da su enlace.

## Citas que puedes comprobar

Cuando un bot (el de la materia o Vinci) te responde con el material, cada dato lleva su cita: 📄 el archivo, la
página (o la diapositiva, o la sección de un DOCX o de una página web) y el enlace para abrirlo en el aula. Si el
material es un documento que le mandaste, la cita va sin enlace.

- **Las citas salen de lo que leyó.** La búsqueda y la lectura del material le dan al bot la cita de cada página,
  lista para copiar, y guardan qué páginas le mostraron. El bot no tiene que acordarse de una página ni armar un
  enlace.
- **Se revisan antes de llegarte.** Antes de enviar una respuesta, un script sin el modelo revisa cada cita
  contra las páginas que ese bot leyó: si cita una página que no leyó o un archivo que no está en su material,
  la cambia por «⚠️ «Capítulo 3 - Derivadas.pdf, página 9» (esa página no salió del material que leí: no la tomes
  como fuente)», y si el enlace falta o está mal, pone el del aula. Cada cambio queda en `bot.log`.
- **«No está en el material».** Si la búsqueda no encuentra el tema, el bot de la materia primero baja del catálogo
  lo que podría tratarlo; si nada lo trae, empieza su respuesta con «No está en el material». Después te lo puede
  explicar con lo que sabe (o Vinci, con la web), diciendo que eso no sale del material y sin cita.

## PDFs escaneados (OCR)

Una página de PDF sin texto (un escaneo, una foto de una hoja) se lee con OCR **una sola vez**, al indexar el
archivo, y su texto entra al índice: `buscar_material` la encuentra y `leer_archivo` la trae, marcada `ocr`.

- **Cuándo:** un archivo que el bot acaba de bajar, o que le mandaste, se lee en ese momento (hasta un minuto,
  unas 20 páginas); lo que falte, y lo que ya estaba bajado antes, lo lee el sondeo, 10 minutos por revisión, sin
  el modelo y con prioridad baja para no trabar tu PC. `aula ocr` lo lee todo ya.
- **Una vez:** el texto se guarda por el contenido del archivo, así que una copia en otra carpeta o el mismo
  archivo bajado otra vez no se vuelven a leer.
- **Lo que el OCR lee mal:** fórmulas, figuras, tablas, diagramas y letra a mano. El bot las mira como imagen
  (`ver_pagina`) antes de citarlas; una página que salió dudosa (poca confianza, o más símbolos que palabras,
  como un diagrama UML) se lo dice.
- **Qué necesita:** `tesseract`, un programa del sistema: `sudo pacman -S tesseract`. Los modelos de español e
  inglés (~6 MB) los baja `./setup.sh` a la carpeta de datos, sin sudo (o instálalos del sistema con
  `sudo pacman -S tesseract-data-spa tesseract-data-eng`). Sin `tesseract` todo sigue como antes: el bot mira las
  páginas escaneadas como imagen, y las que esperan su OCR se leen solas cuando lo instales.

## La calculadora de notas

Le preguntas a Vinci o al bot de una materia **«¿cómo voy?»** y te contesta con cuánto llevas, sobre cuánto ya te
calificaron y qué promedio necesitas en lo que falta para aprobar (o para la nota que le digas):

```
📊 Cálculo de una Variable: cómo vas (para aprobar: 60/100)
Llevas 4,8 de 6 puntos calificados (promedio 80 %). Falta calificar 94 de 100.
Para aprobar necesitas un promedio de 58,7 % en lo que falta (como máximo puedes sacar 98,8).
• Curso (100 % de la nota): 80 % en lo calificado
  ↳ Sin examen en el primer parcial por El Niño: lo reemplaza una lección que vale lo mismo.
  – Lección que reemplaza el examen del primer parcial (35 %): sin notas todavía
  – Examen del segundo parcial (35 %): sin notas todavía
  – Deberes y lecciones (30 %): 80 % en el 20 % calificado · Lección 1: Límites 8/10
```

En WhatsApp, si preguntas por todas tus materias («¿cómo voy en notas?», «muéstrame mis notas»), Vinci también te
manda un botón «📊 Ver mis notas». Abre la página «Tus notas»: una pestaña por materia, la que está en riesgo primero.
Cada materia muestra en grande lo que necesitas en lo que falta (o «Listo», o lo máximo que puedes sacar), una barra
con tus puntos ganados, lo que falta por evaluar y la meta, y una barra por componente con tus notas. Son las mismas cuentas del chat. La página no guarda nada: tus notas van dentro del enlace,
después del `#`, y el navegador nunca se lo manda a GitHub.

<p align="center">
  <img src="../../docs/images/notas.png" alt="La página Tus notas: pestañas por materia, lo que necesitas en lo que falta, la barra de puntos y una barra por componente" width="300">
</p>
<p align="center"><sub>Con datos ficticios.</sub></p>

- **Cómo se evalúa cada materia.** La primera vez, el bot busca los pesos en el sílabo, en las políticas del curso y
  en los anuncios (lo que diga un anuncio manda sobre el sílabo). Este semestre el primer parcial no tiene examen por
  El Niño y cada materia lo maneja distinto: en unas una lección vale lo que el examen, en otras todo el parcial sale
  de las actividades de clase. Lo que no encuentra no lo adivina: te lo pregunta.
- **Tú lo confirmas.** Te muestra el esquema en una tarjeta (cada parte, su peso y qué tareas del aula entran ahí) y se
  guarda solo cuando pulsas «✅ Guardar esquema». Si algo está mal, pulsa «✏️ Corregir» y díselo con tus palabras
  («el examen del primer parcial lo reemplaza una lección que vale lo mismo»).
- **Notas que el aula no tiene.** «Saqué 16/20 en la lección de ayer» la anota en su parte del esquema.
- **Suposiciones.** «¿Y si saco 70 en la lección?» calcula sin guardar nada.
- **Las cuentas son de un script.** El modelo solo te muestra el resultado; el promedio de cada parte se calcula por
  puntos (como el aula), y el mejoramiento reemplaza al parcial más bajo cuando ya tiene nota.
- **Ordena tus entregas.** Con el esquema guardado, el resumen de las 7:00 y «¿qué tengo esta semana?» te dicen
  cuánto vale cada entrega en tu nota y ponen primero lo que más pesa ([El resumen de las 7:00](#el-resumen-de-las-700)).

## Tu álbum de cartas

Vinci te regala un **sobre con 3 cartas** cuando:

- entregas una tarea en el aula antes de su fecha límite, o
- sacas 8/10 o más en una lección o un examen. Vinci los reconoce por el grupo de la nota en el aula («Lecciones»,
  «Exámenes») o por su nombre. Con la nota completa, el sobre es **dorado** y trae una carta épica o mejor.

Además, cada mañana te llega el **sobre del día** después del [resumen de las 7:00](#el-resumen-de-las-700). Ese
sobre no te asegura una carta rara.

Cuando alguien le escribe a Vinci por primera vez, recibe un **sobre de bienvenida** junto con el enlace para
conectar su aula. Lo puede abrir antes de conectarla, y sus cartas siguen en su álbum cuando lo haga.

El capitán también puede regalar un **sobre de regalo** a todos los que tienen Vinci. En la Terminal del servidor,
corre `espol-bot album-regalo "Porque sí"`, con el motivo entre comillas. Para regalarle solo a un amigo, agrega su
nombre o su número: `espol-bot album-regalo "Gracias" --para Angel`. A cada uno le llega en la siguiente
revisión del aula, en menos de 10 minutos. A quien le escribió a Vinci pero todavía no conecta su aula, le llega al
momento, con una invitación a conectarla: sus cartas siguen en su álbum cuando lo haga.

Te llega un mensaje con el botón «🎴 Abrir mi sobre». En la página subes el sobre con el dedo, deslizas cada carta
para ver la siguiente y al final las pegas en tu álbum. Para verlo sin un sobre nuevo, pídeselo a Vinci: «¿cómo va
mi álbum?».

- **Las cartas:** Polito, el campus y la gente de ESPOL, Ecuador (Julio Jaramillo, Barcelona, Emelec), música,
  series, juegos, tecnología e IA. Cada carta es común, rara, épica o legendaria; cada sobre por el aula trae al menos
  una rara.
- **Menos repetidas:** un sobre nunca trae la misma carta dos veces. Una carta que ya tienes sale con menos de la mitad
  de la probabilidad de una que te falta. Las repetidas siguen saliendo, para que puedas cambiarlas. Las cartas son de pixel art, con un marco por rareza: piedra, azul, morado y, la legendaria, dorado.
- **El álbum es una sola lista:** todas las cartas por número. Las que te faltan salen como silueta con «?» en el
  marco de su rareza. La hoja de arriba dice cuántas cartas tienes y cuántas de cada rareza: toca una rareza para ver
  solo esas.
  El buscador encuentra una carta tuya por su nombre, y puedes ordenar por número, por rareza o ver solo tus
  repetidas. El botón de la cuadrícula cambia entre 3 y 4 columnas, y tu teléfono lo recuerda.
- **Al tocar una carta:** si la tienes, se abre en grande. Si te falta y alguien la tiene repetida, puedes pedirle el
  cambio; si nadie la tiene, Vinci te dice cómo ganar sobres.
- **Las caras no son públicas:** el arte de una carta con personas reales está cifrado en GitHub. Solo lo abre la
  clave que va dentro del enlace de Vinci; sin ese enlace, la carta muestra sus iniciales.
- **Solo lo nuevo cuenta:** el álbum empieza el día que tu Vinci lo estrena; lo que entregaste o te calificaron antes
  no da sobres.
- **Cada uno tiene el suyo:** el Vinci de cada amigo lleva su propio álbum.
- **No guarda nada:** como «Tus notas», tus cartas van dentro del enlace, después del `#`, y el navegador nunca se
  lo manda a GitHub.

### Cambiar cartas

Por WhatsApp, cambias tus cartas repetidas con el capitán y con cada amigo que tiene su Vinci. Solo se cambian las
repetidas, así que nunca pierdes una carta de tu álbum.

1. Escribe `/cambio`. Vinci te dice tus repetidas, cuántas te faltan y quién tiene repetidas las que te faltan.
2. Escribe `/cambio Angel Bosque protector por Lago ESPOL`: primero la persona, después tu repetida y, tras «por», la
   suya. Basta con una parte del nombre de la carta si no hay otra parecida.
3. A Angel le llega tu oferta por privado, con una encuesta.
4. Si Angel vota «✅ Acepto el cambio», Vinci cambia las dos cartas y a los dos les llega el botón «🎴 Ver mi álbum».

La oferta dura 2 días. Si le mandas otra a la misma persona, la nueva reemplaza a la anterior. `/cambio` también
funciona en un grupo.

También puedes pedir un cambio desde el álbum, sin escribir el comando:

1. Toca «Cambios», debajo del resumen del álbum. El botón «🔁 Ver los cambios» de `/cambio` lo abre directo, y también
   «Cambiar mi repetida», que aparece al final de un sobre que trajo una repetida.
2. Mira tus repetidas y las cartas que te faltan y otra persona tiene repetidas, con su nombre en la carta.
3. Toca una carta. Elige a quién se la pides, si la tienen varias, y cuál de tus repetidas das.
4. Toca «Pedir el cambio en WhatsApp». Se abre tu chat con Vinci con el `/cambio` ya escrito: envíalo.

«Cambios» muestra las repetidas del momento en que Vinci te mandó el enlace. Si alguien ya cambió esa carta, Vinci
te lo dice al recibir tu `/cambio`.

### Canjear repetidas por un sobre

Si nadie quiere tus repetidas, las canjeas con Vinci: 3 repetidas te dan un sobre de 3 cartas.

1. Escribe `/canje` en tu chat con Vinci. En «Cambios», el botón «Canjear 3 repetidas por un sobre» abre el chat
   con el comando escrito.
2. Vinci entrega 3 repetidas y te dice cuáles. Elige primero las más comunes y las que más copias tienen.
3. Toca «🎴 Abrir mi sobre» para abrir el sobre del canje.

Vinci nunca entrega tu última copia de una carta. Si tienes menos de 3 repetidas, Vinci te dice cuántas tienes y no
cambia nada. Si escribes `/canje` en un grupo, el sobre te llega por privado.

### El ranking del álbum

Por WhatsApp, el ranking muestra quién tiene más cartas distintas del álbum. Nadie sale en él hasta que lo pide.

1. Escribe `/ranking entrar`. Vinci te pone en el ranking y te lo muestra, con 🥇, 🥈 y 🥉 para los tres primeros.
2. Escribe `/ranking` cuando quieras verlo. Si dos tienen las mismas cartas, va primero el que tiene más legendarias.
3. Toca el botón «🏆 Ver el ranking» para verlo en el álbum. En el álbum también está «Ranking», al lado de
   «Cambios», con tu puesto.
4. Toca a una persona del ranking para ver sus cartas. «Te faltan» muestra solo las que tiene y tú no.
5. Escribe `/ranking salir` para salir. Puedes volver cuando quieras.

Quien entra al ranking muestra sus cartas a los demás del ranking. Nadie más las ve.

`/ranking` también funciona en un grupo. Cuenta solo a quien tiene su Vinci: el capitán y cada amigo con su token.

### La sección TAWS

Si eres de TAWS, el club de la FIEC, tu álbum tiene una sección más, con cartas del club. Solo la ven sus miembros.

1. Escribe `/taws` a Vinci por WhatsApp. Vinci compara tu nombre del aula virtual con la lista de miembros de
   [taws.espol.edu.ec](https://taws.espol.edu.ec/nosotros).
2. Si estás en la lista, te llega al momento tu primer sobre TAWS. Si no, Vinci le pregunta al capitán, y el sobre te
   llega cuando él te acepta.
3. En tu álbum, arriba, eliges entre «Álbum» y «TAWS».

Las cartas TAWS llegan solo en sobres TAWS. Te llega uno junto con cada sobre normal (por una entrega a tiempo, una
buena nota, el del día o un regalo), y otro cuando el capitán regala sobres en los eventos del club. No salen en los
sobres normales, ni se cambian, ni cuentan para el ranking o `/canje`. Si sales de la lista de la web, conservas tus
cartas, pero ya no te llegan los regalos del club.

## Tu Académico de ESPOL

El Académico (academico.espol.edu.ec) tiene lo que el aula virtual no trae: tu promedio general y tu avance en la
carrera, tu historial con la nota y el estado de cada materia, los créditos de tu carrera, las calificaciones del
período, tus horarios de clases y de exámenes, las materias que registraste y las que puedes registrar con sus
paralelos, tus horas de prácticas y las ofertas abiertas, si tienes deudas y tus MOOC aprobados. No tiene API, así que Vinci lo lee como lo harías tú en el navegador,
una vez, y guarda una copia en tu PC.

1. Pregúntale a Vinci algo de ahí: «¿cuál es mi promedio?», «¿qué materias aprobé?», «¿cuándo son mis finales?»,
   «¿qué materias puedo registrar?», «¿cuántas horas de prácticas me faltan?», «¿tengo deudas?».
2. Si no tiene copia, te manda el botón «🎓 Conectar Académico» (en Telegram abre como Mini App; en WhatsApp, dentro
   de WhatsApp en el iPhone y en Android).
3. En la página, escribe tu usuario de ESPOL y toca «Siguiente».
4. Escribe tu contraseña y el código de la imagen, y toca «Ingresar». Si el código no era, la página te muestra lo
   que dijo el Académico y otra imagen.
5. Espera el «✅ Listo». Vinci te avisa en el chat qué guardó y te responde la pregunta del paso 1, sin que la
   repitas.

<p align="center">
  <img src="../../docs/images/academico-usuario.png" alt="La página «Conecta tu Académico» en el paso 1 de 2: el campo del usuario de ESPOL y el botón «Siguiente»" width="260">
  <img src="../../docs/images/academico-captcha.png" alt="El paso 2 de 2: la contraseña, la imagen del CAPTCHA que mandó el Académico y el aviso de que el código no era correcto" width="260">
</p>

Desde ahí te contesta con la copia y te dice de cuándo es y de qué período. Para ponerla al día, dile «actualiza mi
Académico»: te llega otro botón.

- **Tu contraseña no se guarda.** La página la cifra en tu celular con una llave de un solo uso. Viaja por el relé
  como texto ilegible hasta tu PC, que entra al Académico una vez y la olvida junto con la sesión. Nunca pasa por el
  chat ni por el modelo, y no queda en ningún archivo ni registro.
- **Qué lee:** la información general, el historial académico, las calificaciones del período, los créditos y
  requisitos, el horario de clases y el de exámenes (parcial, final y mejoramiento). Si una sección falla, guarda las
  demás y te dice cuál faltó.
- **Qué lee de «Información General»:** tu promedio general, tu avance en la carrera y los créditos que te faltan,
  tal como los muestra el portal. No guarda tu identificación, tu nombre, tu grupo étnico ni tu foto, que están en
  la misma página.
- **Qué no calcula:** el promedio es el del portal, nunca uno sacado de tus notas. Los créditos que te faltan son
  los que dice el portal en cada categoría, nunca una resta de las aprobadas a un total.
- **Necesita el relé** ([cómo publicarlo](whatsapp.md#vinci-en-whatsapp)): por ahí la página recibe la imagen del CAPTCHA y
  ve cómo va el ingreso.
- **Cada amigo con lo suyo.** El Vinci de un amigo le manda su propio botón y guarda su copia en su carpeta.

### Planear tu matrícula

Con la copia del Académico, Vinci te ayuda a elegir qué tomar el próximo semestre.

1. Pregúntale «¿qué materias puedo tomar el próximo semestre?» o «¿cuánto me falta?». Vinci te dice los créditos que
   te faltan en cada categoría de tu carrera (formación profesional, educación general, prácticas…), como los cuenta
   el portal.
2. Vinci lee tu malla del Académico al conectarlo: la misma que abres al tocar el nombre de tu carrera en
   «Información General», con los prerrequisitos y correquisitos de cada materia. No tienes que mandarle nada. Si
   conectaste el Académico antes de que Vinci leyera la malla, dile «actualiza mi Académico».
3. Vinci te dice qué materias ya puedes tomar, primero las que abren más materias, cuáles van junto con otra
   (correquisito) y cuáles todavía no, con lo que te falta. Lo que cursas este semestre lo cuenta aparte.
4. Si el Académico no trae tu malla, Vinci te pide una foto o el PDF. Te dice cuántas materias leyó y lo que no se
   lee bien, y la guarda recién cuando le dices que está bien.

Pregúntale también «¿cuánto me sube el promedio si saco 9 en Redes?». La cuenta la hace un script con los créditos de
cada materia, y Vinci te la da como un estimado: el portal no publica su fórmula exacta.

## El calendario de ESPOL

Vinci lee una vez al día el [calendario de grado](https://www.espol.edu.ec/es/vida-politecnica/calendario-grado) de
la web de ESPOL: feriados, inicio y fin de clases, semanas de exámenes, vacaciones y cuándo empieza cada período.

- **En el resumen de las 7:00**, el bloque «🏛️ En ESPOL esta semana» trae lo de esos siete días.
- **En el chat**, pregúntale «¿hay clases el lunes?», «¿cuándo es el próximo feriado?» o «¿cuándo empiezan las
  vacaciones?».
- **Si la web de ESPOL falla**, Vinci sigue con la última copia que leyó y lo intenta otra vez a las 3 horas.

## El resumen de las 7:00

Cada mañana Vinci te manda tu semana: lo que tienes por entregar (tareas del aula que aún no enviaste ni marcaste con
«✅ Ya lo entregué», y lo de tu lista que tiene fecha), lo atrasado, lo que ya entregaste, tu lista sin fecha y los
anuncios del último día. Lo por entregar va en este orden, y cada línea dice por qué, con su fecha y su peso:

```
Por entregar (5)
Vence en menos de 24 h
• hoy 23:59 — Cálculo de una Variable: Taller 3: Derivadas · vale 12 % de tu nota
• mañana 07:00 — Cálculo de una Variable (práctico): Práctica 4: Regla de la cadena · vale 6 % de tu nota
Después, lo que más pesa en tu nota
• vie 2 oct, 23:59 — Física I: Informe de laboratorio 1 · vale 25 % de tu nota
• vie 2 oct, 12:00 — Física I: Tarea 3: Dinámica · vale 8,3 % de tu nota
Sin peso conocido, por fecha
• mañana 09:00 — Cálculo de una Variable: Lectura guiada de Cálculo · no sé a qué parte de la nota va
```

En WhatsApp, después del resumen llega un botón «📋 Ver mis entregas» a tu [panel de entregas](#el-dashboard-de-entregas).
Ese botón sirve hasta el resumen del día siguiente.

1. **Lo que vence en menos de 24 h**, por fecha: ya no hay tiempo de cambiarlo por otra cosa.
2. **El resto de la semana, lo que más vale primero.** El peso sale del esquema de la materia que confirmaste para la
   [calculadora](#la-calculadora-de-notas): la parte de la nota donde entra esa tarea, repartida entre las tareas de esa
   parte según sus puntos (con 30 % para deberes y lecciones y 50 puntos en total, un taller de 20 puntos vale 12 %).
   Si dos valen lo mismo, primero la que vence antes.
3. **Lo que no tiene peso conocido**, por fecha: lo de una materia sin esquema guardado (el resumen las nombra una
   vez, debajo), una tarea que no entra en ninguna parte del esquema («no sé a qué parte de la nota va») y lo de tu
   lista (📌). Vinci no inventa un peso: cuéntale cómo se evalúa esa materia y la próxima vez entra en el orden.

Lo atrasado va aparte, debajo, con su peso. «¿Qué tengo esta semana?» usa el mismo orden y los mismos pesos. Si esa
semana hay un feriado o algo del [calendario de ESPOL](#el-calendario-de-espol), sale en el bloque «🏛️ En ESPOL esta
semana». El resumen lo arma un script, sin el modelo ni tokens.

**Lo que no se sube al aula.** Algunas actividades no tienen dónde subir nada en el aula. Vinci lee su consigna para
saber de cuál se trata:

- **Se entrega fuera** (un laboratorio en otra plataforma, una lectura en Perusall, un trabajo en papel): sigue en
  tus pendientes, y atrasada si ya venció, porque el aula nunca se entera. Sale cuando le dices «ya lo hice», votas
  «✅ Ya lo entregué» o el profesor le pone nota.
- **Es presencial** (un examen, una lección): cuando pasa su hora, sale sola de tus pendientes.
- **El aula no lo dice**: queda en tus pendientes. Si ya venció, Vinci te pregunta si la hiciste.

Si Vinci lo entendió mal, díselo («ese lab se entrega en AWS», «eso fue el examen en clase») y lo corrige para esa
tarea. Si marcaste algo por error, «todavía no lo hago» lo devuelve a tus pendientes. El chat, el resumen y el
dashboard usan la misma lista.

## Qué recuerda cada bot

| | Dónde vive | Quién lo escribe |
|---|---|---|
| **La conversación** | En el perfil de Hermes del bot. Al llegar a unos 80 000 tokens, Hermes la resume (por defecto esperaría a 256 000), porque cada mensaje viaja con todo el chat. En WhatsApp, un chat sin mensajes por 4 horas empieza una conversación nueva; la anterior queda guardada. | Hermes |
| **La memoria** | En el perfil de Hermes del bot: lo que el bot decide recordar de ti entre conversaciones, igual en todos tus chats. La hora y lo que hacen sus herramientas no van ahí: se los dicen ellas cada vez. | Cada bot, la suya |
| **Los recordatorios a una hora** | `espol.db` (tabla `group_reminders`): el texto y la hora de cada recordatorio que pediste en un grupo o en tu chat, y cuándo salió. | Vinci, cuando se lo pides en ese chat |
| **Las notas de un chat** | `espol.db` (tabla `chat_notes`): lo que vale en un solo chat, como la forma de hablarle a un grupo. Vinci las lee en cada mensaje de ese chat, junto con la hora de ahora. | Vinci, cuando se lo pides |
| **Lo que están haciendo** | `espol.db` (tablas `chat_focus` y `activities`): la materia de la que hablaban (3 horas) y lo que dejaron a medias en ese chat, como un quiz o una sesión de estudio, con por dónde iban. Vinci lo lee en cada mensaje de ese chat. | Vinci (la materia, sola, cuando nombras una) |
| **El cuaderno** | `cuadernos/<CÓDIGO>/` en la carpeta de datos: lo visto en clase, apuntes, dudas, temas débiles, fotos, audios, documentos, lo que Vinci le pasó y los quiz con tus respuestas. | Solo el bot de esa materia (Vinci lo lee) |
| **El aula** | `espol.db`: tus materias, tareas, anuncios, notas, el catálogo del material y su índice. | El sondeo (y el bot que baja un documento) |

## Fin de semestre

Pídele a Vinci «archiva el bot de Física» y confirma con el botón. Un bot archivado deja de responder y de mandar
briefs, pero **conserva su memoria y su cuaderno**. Para volver a usarlo: «reactiva el bot de Física». El
semestre siguiente, «arma mi equipo» te propone las materias nuevas y te avisa de las que ya no están en tu aula.
