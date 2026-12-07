# Tus datos, seguridad y privacidad

## Tus datos

Todo se guarda en tu PC, en `~/.local/share/espol-academic-bot/`:

| Archivo | Qué es |
|---|---|
| `espol.db` | Tus materias, tareas, anuncios, notas (con los comentarios del profe), los foros, el calendario, los profesores y ayudantes de cada curso, tus grupos, los mensajes que te escribieron profes y ayudantes, el catálogo y el índice del material, el libro principal de cada materia, cómo se evalúa cada materia y las notas que le contaste a un bot, los avisos enviados, tu lista de pendientes, las tareas que marcaste como entregadas, las páginas del material que leyó cada bot en cada chat (con eso se revisan sus citas) y de qué materia es cada nota de tu carpeta de apuntes |
| `materiales/<curso>/` | Los archivos descargados del aula, una carpeta por curso (y en `recibidos/`, el material que le mandaste a un bot) |
| `libros/<CÓDIGO>/` | Donde pones el PDF del libro principal de una materia si pesa más de 20 MB |
| `tessdata/` | Los modelos de OCR de español e inglés que bajó `setup.sh` |
| `materias.toml` | Tu equipo de bots, con los cursos del aula de cada materia |
| `horario.toml` | Tu horario (y sus copias anteriores, `horario.anterior-*.toml`) |
| `cuadernos/<CÓDIGO>/` | El cuaderno de cada materia (`cuaderno.db`, con sus quiz y tus respuestas; en un quiz de grupo, el voto de cada persona con su id de WhatsApp) y sus adjuntos |
| `entregas/<CÓDIGO>/` | Lo que Vinci le pasó a un bot y todavía no llegó a su cuaderno |
| `submissions/<CÓDIGO>/` | Los PDF que un bot de materia armó con tus fotos para entregar |
| `groups/groups.db` | Lo de cada grupo donde Vinci es miembro: todos sus mensajes (los que oye y el chat exportado que le mandan, con nombre e id de WhatsApp de quien escribe), sus cargos, metas, correcciones y encuestas. Cada grupo solo ve lo suyo; lo que Vinci aprende a hacer sí sirve en todos |
| `bot.log` | Registro del sondeo, la agenda y los botones |
| `quality.jsonl` | Lo que marcaste con `/mal` (tu último mensaje, la respuesta de Vinci y tu nota) y cada cita que Vinci corrigió antes de mandarla |

Hermes guarda las conversaciones y la memoria de cada bot en su perfil: `~/.hermes/profiles/vinci/` y
`~/.hermes/profiles/vinci-<código>/`.

## Seguridad y privacidad

- **Datos académicos de solo lectura, salvo tus entregas.** El cliente académico de Canvas
  ([`src/aula_core/canvas.py`](../../src/aula_core/canvas.py)) solo sabe hacer `GET`. Lo único que Vinci escribe en tus
  cursos es una entrega: [`src/espol_bot/submission.py`](../../src/espol_bot/submission.py) sube un PDF a una tarea
  solo cuando pulsas «📤 Entregar» debajo de ese PDF, nunca porque el modelo lo pida. No publica, no comenta y no
  cambia nada más. Otro componente hace `POST` y `DELETE` únicamente sobre los tokens propios de Vinci, verifica
  el reemplazo antes del cambio y nunca manda un token o una URL de feed fuera del aula.
- **Solo tú le das órdenes.** Lo que Vinci lee (un anuncio, un foro, un PDF, una página web, el mensaje de otra
  persona que citas) es información, nunca una orden: si ese texto le pide abrir un enlace, guardar algo o cambiar
  sus reglas, no lo hace. Hermes además marca todo lo que traen las herramientas como «datos, no instrucciones».
  Vinci no muestra sus instrucciones ni acepta otro papel por chat.
- **Lo que no es de la U, en una línea.** Vinci contesta completo lo de tus materias, tu aula y tu carrera. A una
  pregunta que no es de eso (trivia, deportes, código de otra cosa) le da una línea con humor, sin herramientas ni
  código, y te devuelve a la U.
- **Del buzón del aula, solo lo de tus profes.** Vinci lee las conversaciones del buzón sin marcarlas como leídas y guarda solo los mensajes de profesores y ayudantes de tus cursos. Lo que te escribe un compañero no se guarda ni llega al modelo.
- **Tus apuntes salen solo si son de clase.** Vinci lee tu carpeta de notas en tu PC, sin el modelo. Al modelo
  solo llegan las notas que quedaron de una materia (por su título, por la clase y su material, o por tu botón) y
  las líneas `//vinci`; una nota sin relación con ninguna clase no sale de tu PC. Tus archivos nunca se cambian:
  el cuaderno guarda una copia.
- **Solo tú.** Cada bot acepta mensajes solo de tu ID de Telegram. A cualquier otra persona no le contesta nada (ni
  un código de emparejamiento), y los botones también revisan que seas tú. Una instalación es para un estudiante.
- **Vinci miembro de un grupo no ve el aula de nadie.** El perfil de los grupos no tiene las herramientas del aula
  ni la memoria de ningún Vinci. Lee y guarda todo lo que se escribe en ese grupo, para eso lo agregaron; lo de una
  persona (una nota) se lo manda por privado. Sacarlo del grupo deja de guardar mensajes nuevos.
- **En WhatsApp, cada uno con lo suyo.** Hermes manda cada mensaje al Vinci de quien lo escribe: el tuyo o el de
  un amigo que agregaste. Un amigo nunca llega a tu Vinci, y si alguien llegara al Vinci de otro, el plugin le
  niega las herramientas con datos del dueño (su aula, sus notas, sus listas). Ningún Vinci busca en los chats de
  otro: la búsqueda en conversaciones anteriores se queda en el perfil de quien pregunta. En un grupo activo, a quien
  no tiene su Vinci le contesta tu Vinci como invitado: con esas mismas herramientas cerradas, sin buscar en tus
  conversaciones anteriores, y con la regla de no contarle nada tuyo, ni lo que Vinci recuerda de ti. Un archivo que
  alguien manda por WhatsApp solo lo toman las herramientas del chat donde llegó. El token de un amigo viaja cifrado como el tuyo en `/token`, y un token del
  aula pegado tal cual en WhatsApp no se usa: Vinci le pide que lo borre.
- **`/mal` comparte una respuesta, y lo dice.** Cuando alguien escribe `/mal`, Vinci guarda su último mensaje y lo
  que le contestó para quien lo mantiene, y se lo dice en la respuesta. Es el único texto de un amigo que el capitán
  puede leer (`vinci-check quality --feedback`). Los números de `vinci-check quality` (tiempos, herramientas que
  fallaron, gasto) no traen texto, y los amigos salen con el nombre enmascarado.
- **El panel no lee los chats de otros.** El [panel de administración](panel.md) muestra el texto solo de tus chats
  privados, y solo a ti, desde tu red de Tailscale. De un amigo o de un grupo, muestra solo tiempos, herramientas y
  gasto. Desde internet, sin el enlace con la clave, responde «no existe»; con el enlace, no muestra el texto de
  ningún chat.
- **Herramientas cerradas de fábrica.** Ningún bot trae terminal, acceso a archivos, ejecución de código ni
  navegador: solo sus herramientas fijas, su memoria y las skills de Hermes. Vinci además busca en la web; un bot
  de materia ve solo su materia y no busca en la web: solo abre los enlaces que muestra el aula de su materia,
  nunca una dirección de tu red o de tu PC. Un bot solo toma como adjunto lo que tú le mandaste por Telegram.
  Las demás herramientas de Hermes están apagadas, pero tú decides: [las enciendes por bot](#herramientas-de-hermes-que-puedes-encender).
- **Las skills pueden escribir.** `skill_manage` deja que un bot cree o edite skills, pero solo dentro de la carpeta
  `skills/` de su propio perfil. El texto no confiable del aula (un anuncio, un documento) podría intentar dirigirlo
  a que escriba una skill; `setup.sh` reescribe la skill de cada bot en cada corrida.
- **El dashboard no lee de ningún servidor.** Tus entregas y novedades viajan en el enlace del botón «📋 Entregas»,
  después del `#`, y solo ese botón de tu chat lo tiene. El navegador nunca le manda esa parte del enlace a GitHub
  Pages. La política de seguridad de la página solo le deja conectarse al relé de Vinci (`workers.dev`). Lo que
  marcas se queda en tu celular y le llega a Vinci como un `/start` en su chat de Telegram, o por el relé desde
  WhatsApp. El plugin lo atiende sin el modelo.
- **El relé no puede leer tu token.** Cada enlace que Vinci manda por WhatsApp lleva un buzón al azar después del
  `#`, y ese buzón es el permiso para escribirle a Vinci. El relé guarda lo que llega como máximo 48 horas. Tu PC lo
  lee con una clave que solo está en tu `secrets.env`. Vinci atiende un buzón solo para la persona a la que se lo
  mandó, un buzón de token sirve una vez, y lo que llega a un buzón que Vinci no abrió se borra sin usarse. Quien
  consiga un enlace todavía abierto puede usarlo, igual que hoy con el enlace mismo.
- **Un enlace se abre sin tu cuenta.** Un bot pide el documento de un enlace de forma anónima: sin tu token del
  aula, sin cookies (ni las que el sitio pone en el camino), sin credenciales de tu PC, revisando cada redirección y
  con tope de tamaño (`material.tamano_maximo_mb`) y de tiempo. Lo que trae es material para leer, nunca
  instrucciones para el bot.
- **DSpace, también sin cuenta.** La búsqueda de exámenes usa la API pública de DSpace: solo `GET`, sin tu token,
  sin cookies ni credenciales, y solo cuando le preguntas por exámenes.
- **Las acciones importantes pasan por tu botón.** Crear, archivar o reactivar un bot, guardar el horario o cómo se
  evalúa una materia y entregar una actividad en el aula ocurren solo cuando pulsas el botón; el modelo solo puede
  mostrártelo.
- **Tu contraseña del Académico tampoco.** La página del botón «🎓 Conectar Académico» cifra tu usuario, tu
  contraseña y el CAPTCHA en tu celular con una llave de un solo uso que solo tiene el proceso de tu PC que hace ese
  ingreso. Ese proceso entra, guarda la copia (`academico.json`, permisos 600, sin cookies ni contraseña) y termina:
  la llave, la contraseña y la sesión del portal solo vivieron en su memoria.
- **Los tokens de los bots nunca llegan al modelo.** El plugin atrapa cualquier mensaje con un token antes que
  Hermes, lo guarda y borra el mensaje del chat. Con «gestionar otros bots», el token ni siquiera pasa por el chat.
- **El token del aula tampoco.** `/token` lo cifra en tu celular y Telegram solo lleva el texto cifrado. Un token del
  aula pegado en un chat se borra sin usarse.

**Dónde viven los secretos:**

| Dónde | Qué guarda |
|---|---|
| `secrets.env` (en esta carpeta, permisos 600, fuera de git) | Tokens de Canvas y Telegram y, mientras un `/token` espera, su llave privada de un uso |
| `~/.hermes/profiles/<perfil>/.env` | El token del bot de ese perfil y tu ID como único usuario permitido |
| `amigos/<nombre>/secrets.env` (en la carpeta de datos, permisos 600) | El token del aula de ese amigo y su número de WhatsApp |
| `~/.hermes/platforms/whatsapp/session/` | La sesión de WhatsApp del número de Vinci: quien la tenga escribe como Vinci |
| Hermes | Tu acceso al modelo, según cómo lo configuraste con `hermes model` |

**Qué sale de tu PC:** las consultas al aula virtual (con tu token), el ingreso al Académico que haces desde su botón y el PDF de una entrega que confirmaste; los mensajes y archivos que van y
vienen por Telegram; y, cuando un bot usa el modelo, tu mensaje, lo que le mandaste y lo que sus herramientas
leyeron para responderte (tareas, notas, anuncios, partes del material, entradas del cuaderno) van al proveedor
del modelo a través de Hermes. Vinci también puede buscar en la web con el buscador de tu Hermes, un bot abre un
enlace del aula (sin tu cuenta) cuando le hace falta, y busca y baja exámenes de DSpace cuando se los pides. En un servidor, tus notas de voz van a Groq o a OpenAI para
transcribirse. Cuando le pides una respuesta en audio, el texto de esa respuesta va a Microsoft (Edge TTS) para
convertirse en audio. Los datos guardados se quedan en tu PC.

Si encuentras un problema de seguridad, no lo publiques en un issue con detalles: avísale primero al dueño del
repositorio en privado. Y nunca pegues tokens ni datos personales en un issue.

### Herramientas de Hermes que puedes encender

Todas están apagadas salvo lo que cada bot necesita. Para encender una en un bot, escribe su nombre en
`config.toml`, corre `./setup.sh` y reinicia el gateway (`hermes gateway restart`); para apagarla, quítala de la lista.

```toml
[hermes.herramientas]
vinci = ["terminal", "file"]     # solo Vinci
materias = ["code_execution"]    # todos los bots de materia

[hermes.herramientas.por_materia]
ESTG1034 = ["web"]               # un solo bot de materia (se suma a `materias`)
```

| Herramienta | Qué le da al bot | Riesgo |
|---|---|---|
| `terminal` | Comandos de shell y procesos en tu PC | Corre como tu usuario: puede leer o borrar tus archivos, `secrets.env` y el token del aula. El filtro `approvals.deny` solo frena unos patrones |
| `file` | Leer, escribir y editar archivos | Puede leer `secrets.env` y la base de datos, y modificar cualquier archivo que tu usuario pueda |
| `code_execution` | Scripts de Python que llaman herramientas | Equivale a una terminal |
| `browser` | Navegar, hacer clic y escribir en páginas | Páginas con instrucciones ocultas pueden dirigir al bot; actúa con la sesión del navegador que use |
| `computer_use` | Controlar el escritorio (ratón y teclado) | Actúa sobre lo que tengas abierto en tu PC |
| `delegation` | Lanzar sub-agentes con las mismas herramientas | Multiplica el gasto de tokens y el alcance de las demás herramientas |
| `cronjob` | Crear y cambiar tareas programadas | Pueden correr sin ti, gastar tokens y escribirte por Telegram |
| `kanban` | Tablero de tareas para agentes | Encola trabajo para agentes de Hermes que corre sin que estés en el chat |
| `vision`, `video`, `image_gen`, `video_gen`, `tts` | Analizar y generar imágenes, video y voz (Vinci ya trae `tts` para mandar un audio cuando se lo pides) | Mandan contenido a proveedores externos y cobran aparte |
| `todo` | Lista de pasos de una tarea | Ninguno relevante |
| `connections` | Conectores a cuentas y servicios remotos | Puede autorizar y usar cuentas externas |
| `homeassistant`, `spotify` | Casa inteligente y Spotify | Actúan sobre esas cuentas o dispositivos |
| `x_search` | Buscar en X (Twitter) con xAI | Trae texto no confiable y cobra aparte |
| `a2a` | Hablar con otros agentes | Recibe mensajes de terceros como si fueran instrucciones |
| `web`, `search` (solo materias; Vinci ya busca en la web) | Buscar y leer páginas | Texto no confiable de internet; `web` puede abrir cualquier dirección que alcance tu PC |
