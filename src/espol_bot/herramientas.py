"""The tools each bot gets, served over MCP by `espol-bot mcp vinci|materia`.

Vinci (the main bot): read-only queries over the aula data of every course (it opens the outside links
the aula shows without a login, like a subject bot) and over every subject notebook, the schedule (it
can read it and propose one extracted from a screenshot; only the captain's «Guardar» button saves it),
the captain's own to-do list (it adds items; the captain closes them with «✅ Hecho»), the grade calculator
of every subject (grades.py; a scheme is saved only by the captain's «Guardar esquema»), the handoff of an
item to a subject bot, and the team (it shows cards whose «Crear» / «Archivar» buttons, pressed by the
captain, create or archive a subject bot). No Vinci tool writes a notebook, reads arbitrary files, runs
commands, or sees a bot token.

A subject bot: the same queries restricted to its own courses (theory and práctico), the classes of its
subject, its grade calculator, its own notebook (read and write; attachments only from the files the
captain sent it, which Hermes keeps in the profile's media cache), short quizzes it sends as
Telegram quiz polls, each question citing a page of its material or an entry of its notebook (quiz.py), and
the PDF of a handwritten activity built from the captain's photos, shown to the captain with «Entregar» under
it; only that press hands it in (submission.py).

Material is a catalog, not a pile of text: `archivos` lists every document and outside link of the
courses (where it is, whether it is read yet) and each document is downloaded only when a bot needs
it (bajar_archivo). An outside link (a Google Doc, a SharePoint share, a professor's page) opens
without the student's login when a bot reads it (leer_archivo with its enlace_id), and an
announcement shows the links it carries, which its text alone loses. Search weighs the subject's
main book (libros.py) first and runs the question in two languages when the material is in English.
A scanned page is read with OCR once, when it is indexed (right away for a file a bot just brought, the rest
in the poll), so search finds it; `ver_pagina`, a tool of the vinci-botones plugin (an MCP result cannot
carry an image to the model in Hermes), shows it as an image for what OCR misreads: formulas, figures,
handwriting.
Each page a tool shows comes with its citation and is recorded, so the answer's citations can be
checked before they are sent (citations.py).

Past exams come from ESPOL's public DSpace, only when asked (aula_core/dspace.py): `find_past_exams` searches it
live, after a line in the captain's chat that says so, and `open_past_exam` downloads one into the material (a
subject bot's own course; for Vinci an inactive course of its own), so it is read and cited like any document.

ESPOL's Académico (history, GPA, credits, timetables) is a second source with no API: `academic_record` answers from
the copy a sign-in saved (academic_portal.py); with none, or asked to refresh it, it has the student sent a button
to sign in themselves (portal_login.py), and the question comes back once the copy is there. No tool sees their
password, and the copy holds none.

The Canvas token stays inside this process: no tool ever returns it.
"""

from __future__ import annotations

import base64
import html
import io
import json
import logging
import re
import shutil
import sqlite3
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from aula_core import Aula, dspace, extract, materials, ocr, queries, search, timefmt
from aula_core.canvas import CanvasError
from aula_core.catalog import PUBLIC, normalized_name
from aula_core.config import ConfigError, load_secret_values
from aula_core.materials import safe_filename
from aula_core.store import get_meta, set_delivery, set_meta
from espol_bot import (academic_portal, agenda, album, citations, conversation, course_groups, dashboard, diapositivas, espol_calendar,
                       grades, grades_page, group_policy, health, homework, horario, libros, materias, messages, plan, portal_login, priority,
                       quality, quiz, resumen, store, study_page, submission, token_form, visuales, whats_new)
from espol_bot.config import BotConfig, load_telegram_secrets, whatsapp_settings
from espol_bot.cuaderno import FILE_KINDS, KINDS, NOTE_KINDS, Notebook, NotebookError
from espol_bot.cuaderno import root as notebooks_root
from espol_bot.mcp_server import Tool, ToolError
from espol_bot.telegram import Telegram, TelegramError
from espol_bot.whatsapp import WhatsApp
from espol_bot.whatsapp import from_html as whatsapp_text

log = logging.getLogger(__name__)

MEDIA_DIRS = ("cache", "image_cache", "audio_cache", "document_cache")
# WhatsApp's attachments land in Hermes' own cache (~/.hermes/cache/…), not the profile's.
WHATSAPP_MEDIA_DIRS = ("images", "audio", "documents")
MEDIA_EXT = {
    "foto": {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"},
    "audio": {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav", ".aac"},
    "documento": {".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md", ".doc", ".ppt"},
}
MAX_ATTACHMENT = 50 * 1024 * 1024
MAX_READ_CHARS = 24000
RECENT_MEDIA = timedelta(minutes=30)
CATALOG_LIMIT = 60   # documents listed without a name filter; the rest is one `nombre` away
FILTERED_LIMIT = 100
LINK_LIMIT = 25
MODULE_ITEM_LIMIT = 150
HIT_CHARS = 1500
NOTICE_GAP = 20  # seconds between the end of one search and the next that says nothing
MAX_EXAM_NAMES = 6
INLINE_OCR_SECONDS = 60  # of OCR for a file a bot just brought, well inside Hermes' 180 s for a tool call
READ_WHAT = "Dime «archivo_id» (un documento de archivos) o «enlace_id» (un enlace de archivos o de un anuncio)."
READ_PROPERTIES = {
    "archivo_id": {"type": "integer"},
    "enlace_id": {"type": "integer", "description": "un enlace de «enlaces» (archivos) o de un anuncio"},
    "paginas": {"type": "string", "description": "rango, ej. 3-5"},
    "reintentar": {"type": "boolean", "description": "con enlace_id: pruébalo otra vez aunque hace poco pidió iniciar "
                                                     "sesión (el estudiante dice que ya lo compartieron)"},
}

EXAM_SEARCH = ("Busca exámenes anteriores de ESPOL en DSpace, el repositorio público de la universidad (sin cuenta), por el "
               "nombre de la materia: los títulos no traen el código. Del más nuevo al más viejo, con período, parcial, "
               "paralelo y enlace. Busca en vivo y le avisa al estudiante que estás buscando.")
EXAM_SEARCH_PROPERTIES = {
    "names": {"type": "array", "items": {"type": "string"},
              "description": "formas del nombre como puede estar en el título: el completo («Programación Orientada a "
                             "Objetos»), abreviado como lo escribe un profesor («Prog. Orientada a Objetos»), el nombre "
                             "viejo, una materia parecida. Cada una pide todas sus palabras, sin importar tildes ni "
                             "mayúsculas; una sigla («POO») casi nunca está en el título"},
    "from_year": {"type": "integer", "description": "solo desde este año"},
    "to_year": {"type": "integer", "description": "solo hasta este año"},
    "evaluation": {"type": "string", "enum": list(dspace.ORDER)},
    "n": {"type": "integer", "description": "cuántos mostrar (por defecto 20)"},
}
EXAM_OPEN = ("Baja un examen de DSpace (su exam_id, de find_past_exams) y lo lee por páginas, cada una con su «cita»: "
             "para resolverlo o comparar sus preguntas. Queda en el material (leer_archivo, buscar_material).")
EXAM_OPEN_PROPERTIES = {"exam_id": {"type": "integer"}, "pages": {"type": "string", "description": "rango, ej. 1-3"}}
SLIDES = ("Arma una presentación (.pptx) con el esquema que escribiste: una portada y una diapositiva por tema, con sus "
          "puntos y, si quieres, notas para el que expone. Devuelve la «ruta»: escríbela tal cual en tu respuesta, en "
          "una línea aparte y fuera de un bloque de código, y el archivo le llega al chat.")
SLIDES_PROPERTIES = {
    "titulo": {"type": "string", "description": "el título de la portada"},
    "subtitulo": {"type": "string", "description": "materia, integrantes o fecha, si los dijeron"},
    "diapositivas": {"type": "array", "maxItems": diapositivas.MAX_SLIDES, "items": {
        "type": "object",
        "properties": {"titulo": {"type": "string"},
                       "puntos": {"type": "array", "items": {"type": "string"}, "maxItems": diapositivas.MAX_POINTS,
                                  "description": "frases cortas, una idea cada una"},
                       "notas": {"type": "string", "description": "lo que dice el que expone (opcional)"}},
        "required": ["titulo", "puntos"]}},
}
SUMMARY = ("Arma un resumen en PDF con lo que escribiste: una portada con el título, una introducción corta, un "
           "índice, una sección por tema (su explicación, sus puntos, un visual, un ejemplo y sus fuentes) y al final "
           "«Para recordar». Usa **negrita** para los términos clave. Cada "
           "fuente es una «cita» que te dio buscar_material o leer_archivo, copiada tal cual; reviso que hayas leído "
           "esa página. Devuelve la «ruta»: escríbela tal cual en tu respuesta, en una línea aparte y fuera de un "
           "bloque de código, y el archivo le llega al chat.")
VISUAL = {
    "type": "object", "description": "un esquema dibujado, solo si ayuda a entender (opcional). Según «tipo»: "
    "flujo (pasos en orden) y ciclo (pasos que se repiten, con «centro») llevan «pasos»; comparacion lleva «columnas»; "
    "jerarquia lleva «raiz» y «ramas»; pantalla (maqueta de una app o web) lleva «elementos» y «formato»; pagina "
    "muestra una página de un PDF del material (su «archivo_id» y «pagina») con un diagrama o figura del profe",
    "properties": {
        "tipo": {"type": "string", "enum": list(visuales.KINDS)},
        "titulo": {"type": "string", "description": "el pie de la figura"},
        "pasos": {"type": "array", "items": {"type": "string"}, "maxItems": visuales.MAX_STEPS,
                  "description": "frases cortas, de 2 a 6 palabras"},
        "centro": {"type": "string", "description": "ciclo: lo que se repite (ej. «Sprint»)"},
        "columnas": {"type": "array", "maxItems": visuales.MAX_COLUMNS, "items": {
            "type": "object", "properties": {"titulo": {"type": "string"},
                                             "puntos": {"type": "array", "items": {"type": "string"}}}}},
        "raiz": {"type": "string"},
        "ramas": {"type": "array", "maxItems": visuales.MAX_BRANCHES, "items": {
            "type": "object", "properties": {"titulo": {"type": "string"},
                                             "hijos": {"type": "array", "items": {"type": "string"}}}}},
        "formato": {"type": "string", "enum": ["celular", "web"]},
        "elementos": {"type": "array", "maxItems": visuales.MAX_PARTS, "items": {
            "type": "object", "properties": {
                "tipo": {"type": "string", "enum": list(visuales.PARTS)},
                "texto": {"type": "string", "description": "lista y pestanas: sus partes separadas por «;»"}}}},
        "archivo_id": {"type": "integer"},
        "pagina": {"type": "integer"},
    },
    "required": ["tipo"],
}
SUMMARY_PROPERTIES = {
    "titulo": {"type": "string", "description": "el título del resumen"},
    "subtitulo": {"type": "string", "description": "la materia, o de qué clase o capítulo sale"},
    "introduccion": {"type": "string", "description": "dos o tres frases: qué cubre y para qué sirve"},
    "secciones": {"type": "array", "maxItems": resumen.MAX_SECTIONS, "items": {
        "type": "object",
        "properties": {"titulo": {"type": "string"},
                       "texto": {"type": "string", "description": "la explicación, en párrafos separados por una línea "
                                                                  "en blanco"},
                       "puntos": {"type": "array", "items": {"type": "string"}, "maxItems": resumen.MAX_POINTS,
                                  "description": "definiciones, pasos o ejemplos, uno por punto"},
                       "visual": VISUAL,
                       "ejemplo": {"type": "string", "description": "un caso concreto que aterriza la idea "
                                                                    "(opcional)"},
                       "fuentes": {"type": "array", "items": {"type": "string"},
                                   "description": "las «cita» de las páginas de donde sale la sección"}},
        "required": ["titulo"]}},
    "para_recordar": {"type": "array", "items": {"type": "string"}, "maxItems": resumen.MAX_TAKEAWAYS,
                      "description": "de 3 a 5 ideas, una frase cada una, lo que tiene que saber sí o sí"},
}
# What someone who is not this Vinci's owner may still run, should they reach it (the plugin's pre_tool_call hook
# blocks the rest), each with the arguments they may not pass: course material, past exams, slides and a quiz in
# their group (only from the material there). Nothing of the owner's own: deliverables, announcements, grades, lists,
# schedule, notebooks or Vinci's memory.
GUEST_TOOLS: dict[str, frozenset[str]] = {
    name: frozenset() for name in (
        "archivos", "modulos", "buscar_material", "leer_archivo", "find_past_exams", "open_past_exam", "crear_diapositivas",
        "crear_resumen", "send_quiz", "send_study_page")
} | {"libro_principal": frozenset({"titulo"})}
TASK = ("Una tarea del aula con su consigna (lo que escribió el profesor: qué pide, formato, extensión), tipo de "
        "entrega, puntos, la rúbrica con la que la califican, las fechas ya en hora de Ecuador («vence»; «cierra»: "
        "hasta cuándo el aula acepta una entrega atrasada) y los anexos de la consigna (archivos y enlaces; léelos "
        "con leer_archivo). Los anexos son de esta tarea aunque estén en una carpeta de otro año. «tu_entrega»: lo que "
        "subió al aula (sus archivos o su enlace, cuándo, qué intento). Úsala siempre que pregunten de qué trata o qué "
        "pide una tarea, o qué entregó en ella, antes de decir que no lo sabes.")
MARK_SUBMITTED = ("Cuenta una tarea del aula como entregada cuando dice que ya la entregó por fuera del aula (en papel, "
                  "por correo, en el laboratorio) o que no la va a entregar: deja de recordársela y sale de sus "
                  "pendientes. Con «entregada»: false vuelve a sus pendientes. No cambia nada en el aula.")
STUDY_ACTIVITY = ("Lo que están haciendo en este chat, para dejarlo y retomarlo: un quiz (se abre solo con send_quiz), "
                  "una sesión de estudio («tengo 20 minutos») o una práctica de exposición con jurado. start abre una "
                  "(kind, topic, materia; minutes y goal si las dijo; el jurado, con source o tarea_id) y te trae con "
                  "qué planearla; deja en pausa la que estaba. progress guarda un paso (done, next, practiced, "
                  "struggled); pause la deja; resume la retoma (un quiz: le vuelvo a mandar las preguntas que le "
                  "faltan); finish la cierra con done y, si aceptó, save_weak. Las abiertas te llegan en el contexto "
                  "de cada mensaje con su «#id».")
STUDY_GUIDE = ("Con «para_planear» (lo que le cuesta, sus dudas, lo que vence) propón en dos líneas qué cabe en sus "
               "minutos y arranca el primer paso. Un paso a la vez: explicas corto, le pides que lo intente y corriges. "
               "Guarda cada paso con progress (practiced o struggled). Cuando se acabe el tiempo, díselo; antes de "
               "finish, pregúntale si guardas en el cuaderno lo que le costó (save_weak).")
JURY_GUIDE = ("Eres el jurado: una pregunta a la vez sobre el documento o la rúbrica, como la haría el profesor, y "
              "esperas su respuesta. Después de cada una: qué estuvo bien, qué faltó y lo que debía decir con su cita; "
              "guarda progress (practiced o struggled, por criterio). Unas 5 preguntas, o hasta que diga basta. Al "
              "final, fortalezas, debilidades y qué repasar; pregúntale si guardas lo débil en el cuaderno (finish con "
              "save_weak). Es práctica: no le pongas una nota como si fuera la real.")
STUDY_PROPERTIES = {
    "action": {"type": "string", "enum": ["start", "progress", "pause", "resume", "finish"]},
    "activity_id": {"type": "integer", "description": "el #id del contexto; vacío: la última abierta"},
    "kind": {"type": "string", "enum": ["study", "jury"], "description": "start: study, o jury para practicar una "
                                                                          "exposición"},
    "topic": {"type": "string", "description": "start: el tema, corto"},
    "materia": {"type": "string", "description": "start: la materia"},
    "minutes": {"type": "integer", "description": "start: los minutos que tiene"},
    "goal": {"type": "string", "description": "start: la meta que cabe en ese tiempo"},
    "source": {"type": "string", "description": "start: el material (archivo y páginas) o el documento que usan"},
    "tarea_id": {"type": "integer", "description": "start: la tarea de la que trata (trae su rúbrica)"},
    "save_weak": {"type": "boolean", "description": "finish: true si aceptó guardar en el cuaderno lo que le costó"},
    "done": {"type": "string", "description": "progress: lo que hicieron en este paso; finish: el cierre"},
    "next": {"type": "string", "description": "progress: lo que sigue"},
    "practiced": {"type": "string", "description": "progress: un concepto que practicó bien"},
    "struggled": {"type": "string", "description": "progress: un concepto que le costó"},
}
CHAT_NOTE = ("Una nota que vale solo en este chat: cómo quiere un grupo que le hables, algo que acordaron ahí, algo que "
             "pidió solo para esta conversación. Te llega al final de cada mensaje de este chat y de ningún otro. Lo "
             "que vale en todos sus chats (sus preferencias, su contexto) va a tu memoria, no aquí. «remove» con el "
             "«id» borra una que ya no vale.")
CHAT_REMINDER = ("Un recordatorio que el sistema manda a este chat a la hora exacta que pidió, sin el modelo: en un grupo "
                 "(«recuérdanos mañana a las 9 y el viernes a mediodía que…») lo lee todo el grupo; en su chat privado "
                 "(«avísame a las 6», «recuérdame cada hora hasta las 7») le llega solo a él. «text» es el aviso tal "
                 "como lo van a leer (qué hay que hacer y para cuándo); «at», cada hora en que sale (para «cada hora», "
                 "una por hora). Los que faltan te llegan en el contexto de cada mensaje de ese chat con su «#id»: "
                 "«remove» con ese «id» borra uno.")
SET_DELIVERY = ("Corrige cómo se entrega una tarea cuando te lo dice él («ese lab se entrega en AWS», «eso fue el examen "
                "en clase»). external_submission: se hace fuera del aula y sigue en sus pendientes aunque venza, hasta "
                "que la marque entregada o tenga nota. scheduled_event: es presencial y sale de pendientes cuando pasa "
                "su hora. canvas_submission: se sube al aula. auto: vuelve a lo que dicen el aula y la consigna. No "
                "marca nada como entregado (eso es marcar_entregada).")
MARK_DONE = ("Cierra un pendiente de su lista personal (el «id» de un «tu_lista» en semana, o de «todos») cuando dice "
             "que ya lo hizo; con «hecho»: false lo reabre.")
MODULES = ("La página Módulos del aula tal como la ve el estudiante, en orden: cada ítem (archivo, video o grabación, "
           "página, tarea, quiz, foro, enlace, herramienta externa como Perusall o Zoom) con su «url» del aula, y los "
           "títulos que el profesor pone entre ellos (un ID de Zoom, «ANTES de clase»). Úsala cuando pida un link, una "
           "grabación, una lectura de una semana o algo que no está en archivos; antes de decir que algo no está en el "
           "aula, mira aquí, en tareas (con «buscar») y en anuncios.")
MODULE_NAME = {"type": "string", "description": "una palabra del ítem, del módulo o del título que lo encabeza "
                                                "(«grabación», «perusall», «semana 3»)"}
TASK_PROPERTIES = {"tarea_id": {"type": "integer", "description": "el «id» de la tarea en tareas o semana"}}
DRAFT_SUBMISSION = (
    "En WhatsApp: el trabajo que redactaste para una tarea (un taller, un análisis, un cuestionario) como el PDF "
    "sencillo que entregaría un estudiante (texto negro, título centrado, «Asignatura:», integrantes A., B., C., sus "
    "secciones con texto, puntos y tablas); "
    "se lo manda a su chat privado con una encuesta «Entregar / Cancelar», y se sube al aula solo si vota Entregar. "
    "Tú llenas el contenido; el formato lo pongo yo. Sigue la estructura que pide el documento del profesor (sus "
    "partes, en su orden, y sus tablas con las mismas columnas). Escribe como un estudiante: frases simples y "
    "concretas, en primera persona del grupo, sin negritas, sin guiones largos y sin frases de relleno. Si te pide "
    "cambios, vuelve a llamarla con el documento entero: la nueva reemplaza a la anterior.")
DRAFT_TABLE = {"type": "object", "description": "una tabla con borde, como la del documento del profesor",
               "properties": {"columns": {"type": "array", "items": {"type": "string"}, "description": "los títulos"},
                              "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}},
                                       "description": "las filas, cada una con una celda por columna"}},
               "required": ["columns", "rows"]}
DRAFT_PROPERTIES = {
    "assignment_id": {"type": "integer", "description": "el «id» de la tarea en tareas"},
    "document": {"type": "object", "properties": {
        "title": {"type": "string", "description": "el título del trabajo, el del documento del profesor"},
        "course": {"type": "string", "description": "la materia; vacío: la pongo yo"},
        "members": {"type": "array", "items": {"type": "string"},
                    "description": "los integrantes, si es en grupo (pregúntaselos, no los inventes)"},
        "sections": {"type": "array", "description": "las partes, en el orden del enunciado", "items": {
            "type": "object", "properties": {
                "heading": {"type": "string"},
                "text": {"type": "string", "description": "párrafos separados por una línea en blanco; admite "
                                                          "**negrita** y *cursiva*"},
                "points": {"type": "array", "items": {"type": "string"}},
                "table": DRAFT_TABLE}, "required": ["heading"]}},
        "references": {"type": "array", "items": {"type": "string"},
                       "description": "solo si el enunciado pide referencias o bibliografía: de dónde salió cada "
                                      "cosa, con su URL; si no las pide, vacío"}},
        "required": ["title", "sections"]}}

# A friend's own Vinci (amigos.py): Vinci's tools over the friend's aula, its list and its grading schemes (their cards
# are WhatsApp polls). No subject bots, notebooks or schedule: those are the captain's team.
FRIEND_TOOLS = frozenset({
    "semana", "my_groups", "tareas", "ver_tarea", "send_quiz", "prepare_submission", "draft_submission", "join_group", "marcar_entregada", "marcar_hecho",
    "add_todo", "chat_reminder", "propose_grading_scheme", "record_grade", "anuncios", "notas", "people", "inbox", "calendar", "discussions", "grade_status", "archivos", "modulos", "buscar_material",
    "leer_archivo", "find_past_exams", "open_past_exam", "libro_principal", "crear_diapositivas", "crear_resumen", "academic_record", "chat_note",
    "set_assignment_delivery", "study_activity", "show_page", "plan_carrera", "guardar_malla", "calendario_espol", "send_study_page"})


@dataclass
class Ctx:
    cfg: BotConfig
    hermes_home: Path | None = None
    code: str | None = None
    _aula: Aula | None = field(default=None, repr=False)
    stale: health.Stale | None = field(default=None, repr=False)  # set by refresh() when the aula's copy is old
    # where the conversation behind the current call happens: {canal, tipo, chat, sesion} (mcp_server.CHANNEL_ARG)
    channel: dict = field(default_factory=dict, repr=False)

    def set_channel(self, note: dict) -> None:
        self.channel = note

    @property
    def session(self) -> str:
        """The chat this call comes from (Hermes' session key): which pages a citation there may point at."""
        return str(self.channel.get("sesion") or "")

    @property
    def aula(self) -> Aula:
        if self._aula is None:
            self._aula = Aula(self.cfg.core)
            store.ensure(self._aula.conn)
        return self._aula

    @property
    def conn(self):
        return self.aula.conn

    def now(self) -> datetime:
        return self.aula.now()

    @property
    def bot(self) -> str:
        """Whose shown pages a citation may point at (citations.py)."""
        return self.code or citations.VINCI

    def subjects(self) -> list[materias.Subject]:
        try:
            if self.cfg.friend or not self.cfg.telegram:  # no subject bots: the subjects are the aula's courses
                from espol_bot import equipo
                return equipo.propose(self.cfg, self.conn)[0]
            return materias.load(self.cfg.core)
        except ConfigError as exc:
            raise ToolError(str(exc)) from None

    def subject(self) -> materias.Subject:
        subject = materias.by_code(self.subjects(), self.code or "")
        if subject is None:
            raise ToolError(f"La materia {self.code} ya no está en materias.toml.")
        return subject

    def refresh(self) -> None:
        """Re-read the aula virtual when the local copy is stale (GET only); fall back to it on errors, and
        while the poll is reading it (a chat answer does not wait for a paced background sync)."""
        try:
            self.aula.ensure_fresh(wait=False)
        except (CanvasError, ConfigError) as exc:
            if not queries.courses(self.conn):
                raise ToolError(f"No pude leer el aula virtual: {exc}") from None
            log.warning("uso los datos guardados: %s", exc)
        self.stale = health.aula_stale(self.aula, self.cfg.poll_minutes, self.now())


# -- shared helpers ------------------------------------------------------------------------


def _stale_note(ctx: Ctx) -> str:
    since = timefmt.human(ctx.stale.since, ctx.cfg.core.tz)
    if _group_chat(ctx):  # /token does not work there, and the form already went to his chat
        return (f"No pude leer el aula virtual desde el {since}: estos datos son de esa hora. Estás en un grupo: "
                f"dilo en media línea («según mi lectura del {since}»), sin la causa y sin pedirle el token, que "
                f"eso ya le llegó por privado. Nunca digas que algo sigue sin entregar o sin nota: di «al {since} no "
                f"estaba entregada».")
    fix = ""
    if ctx.stale.token and ctx.code is not None:
        fix = ", y que renueve el token mandándole /token a Vinci"
    elif ctx.stale.token and _whatsapp_chat(ctx, to_send=False) is not None:
        fix = (", y mándale el formulario del token con show_page (page: token) si todavía no se lo mandaste en esta "
               "conversación")
    elif ctx.stale.token:
        fix = ", y que renueve el token con /token en este chat"
    return (f"No pude leer el aula virtual desde el {since} ({ctx.stale.why}): estos datos son de esa hora, y lo que "
            f"entregó, publicaron o calificaron después no aparece. Empieza tu respuesta diciéndoselo{fix}. Nunca le "
            f"digas que algo sigue sin entregar o sin nota: di «al {since} no estaba entregada».")


def _local_dates(ctx: Ctx, task: dict) -> dict:
    """Dates as the student reads them: converting `…T04:59:59Z` by hand turned «mar 13» into «mié 14»."""
    tz, due, closes = ctx.cfg.core.tz, task["vence"], task.pop("cierra", None)
    task["vence"] = timefmt.human(due, tz)
    if closes and closes != due:
        task["cierra"] = timefmt.human(closes, tz)
    return task


def _auto_reminders(ctx: Ctx, task: dict) -> str:
    """When the poll reminds the student of this task on its own (poller._send_reminders), so the model never
    promises one that will not come: a task already due or handed in gets none."""
    due, now, tz = timefmt.parse(task["vence"]), ctx.now(), ctx.cfg.core.tz
    if task["entregada"]:
        return "Ya está entregada: no sale ningún aviso automático."
    if due is None or due <= now:
        return ("No sale ningún aviso automático: " + ("no tiene fecha." if due is None else "ya venció.")
                + " Si quiere uno, es un recordatorio aparte a la hora que te diga.")
    sent = {r[0] for r in ctx.conn.execute("SELECT hours FROM bot_reminders WHERE assignment_id = ? AND due_at = ?",
                                           (task["id"], task["vence"]))}
    left = sorted((h for h in ctx.cfg.reminder_hours if h not in sent), reverse=True)
    # an offset already passed goes out at the next poll, all of them in one message
    moments = (["en unos minutos"] if any(due - timedelta(hours=h) <= now for h in left) else []) + [
        f"el {timefmt.human(due - timedelta(hours=h), tz)} ({h} h antes)" for h in left
        if due - timedelta(hours=h) > now]
    if not moments:
        return "Ya le llegaron sus avisos automáticos; no sale otro."
    return (f"Si no la entrega, el sistema le avisa solo {' y '.join(moments)}. No prometas otros: uno a otra hora "
            f"es un recordatorio aparte.")


def _task(ctx: Ctx, task: dict) -> dict:
    task["avisos_automaticos"] = _auto_reminders(ctx, task)
    task = _local_dates(ctx, task)
    task["archivos"] = [{"archivo_id": f["id"], "archivo": f["archivo"],
                         "estado": queries.file_state(f, ctx.cfg.core.max_file_mb), "url": f["url"]}
                        for f in task["archivos"]]
    task["enlaces"] = [_link_entry(link) for link in task["enlaces"]]
    rubric = task["rubrica"]
    task["rubrica"] = "La tarea no tiene rúbrica en el aula." if rubric is None else {
        "titulo": rubric["title"], "puntos": rubric["points"],
        "criterios": [{"criterio": c["description"], "puntos": c["points"],
                       **({"detalle": c["long_description"]} if c["long_description"] else {}),
                       "niveles": [f"{r['description']}: {r['points']:g} pts"
                                   + (f" ({r['long_description']})" if r["long_description"] else "")
                                   for r in c["ratings"]]}
                      for c in rubric["criteria"]]}
    return task


def _noting_stale(ctx: Ctx, tools: list[Tool]) -> list[Tool]:
    """Every tool whose answer came from an old copy of the aula says so in «stale_data», so the model does not
    present how things were then (a homework not handed in yet) as how they are now. Called from a group, a tool in
    group_policy.TOOLS also says where its answer landed («en_grupo»)."""
    def wrap(name, handler):
        def run(args):
            ctx.stale = None
            result = handler(args)
            extra = {}
            if ctx.stale is not None:
                extra["stale_data"] = _stale_note(ctx)
            if line := group_policy.note(name, _channel(ctx)):
                extra["en_grupo"] = line
            if not extra:
                return result
            return {**result, **extra} if isinstance(result, dict) else {"items": result, **extra}
        return run
    for tool in tools:
        tool.handler = wrap(tool.name, tool.handler)
    return tools


def _int(value, name: str, default: int | None = None, lo: int = 1, hi: int = 365) -> int | None:
    if value in (None, ""):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ToolError(f"«{name}» debe ser un número.") from None
    return max(lo, min(hi, number))


def _pages(value) -> tuple[int | None, int | None]:
    if value in (None, ""):
        return None, None
    first, _, last = str(value).partition("-")
    try:
        return int(first), int(last or first)
    except ValueError:
        raise ToolError("«paginas» debe ser un rango como 3-5.") from None


def _trim_hits(hits: list[dict]) -> list[dict]:
    for hit in hits:
        hit["texto"] = hit["texto"][:HIT_CHARS]
        for key in ("ruta_local", "puntaje", *(k for k, v in hit.items() if v is None)):
            hit.pop(key, None)
        if hit.get("coincide") == "todas":
            del hit["coincide"]
    return hits


def _kinds(ctx: Ctx) -> set[str]:
    return {*ctx.cfg.core.material_extensions, "html"}


def _find_tasks(ctx: Ctx, words: str, course_ids: list[int] | None) -> dict:
    found = [_local_dates(ctx, t) for t in queries.find_assignments(ctx.conn, ctx.now(), words, course_ids)]
    if not found:
        return {"candidatas": [], "nota": "Ninguna tarea del semestre tiene esas palabras en el título ni en la "
                                          "consigna. Prueba con otras (el número, el tema) o pregúntale cómo se llama."}
    note = ("Están todas las del semestre, también las entregadas o vencidas, la que más coincide primero. Si dos o más "
            "encajan y nada dice cuál, pregúntale en una línea con su nombre y su fecha. Si te dijo que una no era, "
            "no la vuelvas a proponer.")
    return {"candidatas": found, "nota": note}


def _study_plan(ctx: Ctx, subject: materias.Subject | None, task_id: int | None) -> dict:
    """What a study session or a jury can build on: what the student finds hard, his open doubts, what is due soon
    in that subject, and the assignment's rubric when it is about one."""
    plan: dict = {}
    if subject:
        nb = Notebook(ctx.cfg.core, subject.code, read_only=True)
        try:
            seen = nb.overview()
        finally:
            nb.close()
        plan["le_cuesta"] = seen["temas_debiles"][:6]
        plan["dudas_abiertas"] = seen["dudas_abiertas"][:6]
        plan["vence_pronto"] = [{"id": t["id"], "tarea": t["tarea"], "vence": t["vence"]} for t in
                                (_local_dates(ctx, t) for t in queries.pending(
                                    ctx.conn, ctx.now(), agenda.course_ids_for(ctx.conn, subject), days=10)[:3])]
    if task_id:
        try:
            task = _task(ctx, queries.assignment(ctx.conn, ctx.now(), task_id))
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None
        plan["tarea"] = {"id": task["id"], "tarea": task["tarea"], "consigna": (task["consigna"] or "")[:1500],
                         "rubrica": task["rubrica"]}
    return plan


def _save_weak(ctx: Ctx, item: dict, concepts: list[str], now) -> list[str]:
    """What the student struggled with, as weak topics in the subject's notebook (he said yes): later sessions and
    quizzes start from there."""
    if not item["subject"]:
        raise ToolError("La sesión no tiene materia: no sé en qué cuaderno guardarlo. Pregúntale cuál.")
    label = "Práctica de exposición" if item["kind"] == "jury" else "Sesión de estudio"
    nb = Notebook(ctx.cfg.core, item["subject"])
    try:
        return [nb.add("tema_debil", f"{label} «{item['topic']}»: {concept}", now, origin="estudio")["texto"]
                for concept in concepts]
    finally:
        nb.close()


def _search_task(ctx: Ctx, task_id, course_ids: list[int] | None) -> dict:
    """The assignment a search is about, its attached files fetched first (a few, reading the aula only)."""
    try:
        task = queries.assignment(ctx.conn, ctx.now(), _int(task_id, "tarea_id", hi=10**12), course_ids)
    except queries.NotFound as exc:
        raise ToolError(str(exc)) from None
    for f in [f for f in task["archivos"] if queries.file_state(f, ctx.cfg.core.max_file_mb) == "sin bajar"][:3]:
        try:
            _fetch(ctx, f["id"])
        except ToolError:  # its state says so below
            pass
    return queries.assignment(ctx.conn, ctx.now(), task["id"], course_ids)


def _search(ctx: Ctx, args: dict, course_ids: list[int] | None, prefer: set[int], *, can_fetch: bool) -> dict:
    """The question, and its translation when given (the material is often in English), merged by relevance. With
    «tarea_id», that assignment's own attachments come first, marked, and the rest is its course's material."""
    n = _int(args.get("n"), "n", 5, 1, 10)
    questions = [str(args["pregunta"]), *([str(args["traduccion"])] if args.get("traduccion") else [])]
    task = _search_task(ctx, args["tarea_id"], course_ids) if args.get("tarea_id") not in (None, "") else None
    if task:
        course_ids = [task["curso_id"]]
    own = [f["id"] for f in task["archivos"]] if task else []

    def ranked(file_ids: list[int] | None) -> list[dict]:
        found: dict[tuple, dict] = {}
        for question in questions:
            for hit in search.search(ctx.conn, question, course_ids=course_ids, limit=n, prefer=prefer,
                                     file_ids=file_ids):
                key = (normalized_name(hit["archivo"]), hit["pagina"])
                if key not in found or hit["puntaje"] > found[key]["puntaje"]:
                    found[key] = hit
        return sorted(found.values(), key=lambda h: (h["coincide"] != "todas", -h["puntaje"]))

    hits = []
    if task:
        hits = ranked(own)[:n]
        for hit in hits:
            hit["de_la_tarea"] = True
    seen = {(h["archivo_id"], h["pagina"]) for h in hits}
    hits += [h for h in ranked(None) if h["archivo_id"] not in own and (h["archivo_id"], h["pagina"]) not in seen
             ][:n - len(hits)]
    for hit in hits:
        hit["cita"] = citations.cite(hit["archivo"], hit["unidad"], hit["pagina"], url=hit["url"])
        citations.record(ctx.conn, ctx.bot, ctx.session, hit["archivo_id"], [hit["pagina"]], ctx.now())
    result: dict = {"resultados": _trim_hits(hits)}
    ids = course_ids if course_ids is not None else [c["id"] for c in queries.courses(ctx.conn)]
    marks = ",".join("?" * len(ids)) or "NULL"
    english = ctx.conn.execute(f"SELECT COUNT(*) FROM files WHERE active = 1 AND language = 'en' AND course_id IN ({marks})",
                               ids).fetchone()[0]
    catalog = [f for f in queries.files(ctx.conn, course_ids) if f["extension"] in _kinds(ctx) and not f["copia_de"]]
    unread = sum(1 for f in catalog if not f["descargado"])
    # what a «not found» covers: a search finds only words, in the documents already read
    result["revisado"] = {"documentos_leidos": len(catalog) - unread, "sin_bajar": unread,
                          "materias": sorted({c["nombre"] for c in queries.courses(ctx.conn)
                                              if course_ids is None or c["id"] in course_ids})}
    notes = []
    if task:
        result["tarea"] = {"id": task["id"], "tarea": task["tarea"], "curso": task["curso"],
                           "anexos": [{"archivo_id": f["id"], "archivo": f["archivo"],
                                       "estado": queries.file_state(f, ctx.cfg.core.max_file_mb)}
                                      for f in task["archivos"]],
                           "enlaces": [_link_entry(link) for link in task["enlaces"]]}
        notes.append("Lo marcado «de_la_tarea» sale de los anexos de esa tarea: es lo oficial. Lo demás es material "
                     "del curso que comparte palabras, quizá de otra tarea o de otro año: si lo usas, dilo así."
                     + (" Sus enlaces (un Google Doc, un Drive) no entran en esta búsqueda: léelos con "
                        "leer_archivo(enlace_id) si la pregunta puede estar ahí." if task["enlaces"] else "")
                     + ("" if task["archivos"] or task["enlaces"] else " La tarea no trae anexos: lo oficial es su "
                        "consigna (ver_tarea)."))
    if not hits:
        result["en_el_material"] = False
        if not (unread and can_fetch):
            notes.append("No encontré esas palabras en el material leído («revisado» dice cuánto es). Eso no prueba que "
                         "no esté: prueba otras palabras o un sinónimo antes de concluir, y si no sale, di qué revisaste "
                         "(«No lo encontré en el material leído de …»), nunca que no existe. Después, si le sirve, "
                         "explícalo con conocimiento general" + ("" if can_fetch else " (o con la web, dando su enlace)")
                         + " diciendo que no sale del material, sin cita ni página.")
    if english and not args.get("traduccion"):
        notes.append(f"{english} documento(s) del material están en inglés: repite la búsqueda con «traduccion» "
                     "(la pregunta en inglés) para no perdértelos.")
    if unread and len(hits) < n:
        fetch = ("si uno de archivos parece tener el tema, bájalo con bajar_archivo y busca otra vez."
                 if can_fetch else "si uno de archivos parece tener el tema, léelo con leer_archivo (lo baja del aula).")
        notes.append(f"Solo busco en lo ya leído; {unread} documento(s) del catálogo siguen sin bajar: {fetch}")
    if notes:
        result["nota"] = " ".join(notes)
    return result


def _read_now(ctx: Ctx, file_id: int) -> None:
    """OCR what a file just brought still lacks, for a while; the poll reads the rest."""
    try:
        ctx.aula.read_scans(seconds=INLINE_OCR_SECONDS, file_id=file_id)
    except Exception:  # OCR is extra: the file is there and ver_pagina still shows it
        log.exception("OCR del archivo %s", file_id)


def _fetch(ctx: Ctx, file_id: int) -> None:
    """Downloads and indexes a document still «sin bajar» (reading the aula, never writing to it)."""
    try:
        ctx.aula.download(file_id)
    except CanvasError as exc:
        url = queries.file_by_id(ctx.conn, file_id)["url"]
        raise ToolError(f"No pude bajar el archivo: {exc}." + (f" Puede abrirlo en el aula: {url}" if url else "")) \
            from None
    _read_now(ctx, file_id)


def _scan_notice(ctx: Ctx, state: dict | None, *, can_fetch: bool) -> str:
    """What a bot is told about a scanned file: what OCR made of its pages, and when to look at one instead."""
    look = ("mírala con ver_pagina(archivo_id, pagina)" if can_fetch else "el bot de la materia la mira como imagen")
    if not state or not state["read"]:
        waiting = bool(state and state["pending"]) and ocr.engine(ctx.cfg.core.data_dir) is not None
        return ("Es un escaneo: sus páginas son imágenes y casi no tienen texto. "
                + ("Mira la página que necesites con ver_pagina(archivo_id, pagina)." if can_fetch else
                   "El bot de la materia puede mirar sus páginas como imagen.")
                + (" Su texto por OCR llega en el próximo sondeo." if waiting else ""))
    notes = [f"Es un escaneo: el texto de {state['read']} de sus {state['pages']} páginas de imagen salió por OCR y "
             f"puede traer errores. Una fórmula, una figura, una tabla o letra a mano: {look} antes de citarla."]
    if state["doubtful"]:
        notes.append(f"OCR dudoso en {'la página' if len(state['doubtful']) == 1 else 'las páginas'} "
                     f"{', '.join(map(str, state['doubtful']))}: esas, míralas como imagen.")
    if state["pending"]:
        notes.append(f"A {state['pending']} página(s) todavía les falta el OCR (llega en el próximo sondeo): "
                     f"mientras, {look}.")
    return " ".join(notes)


def _read(ctx: Ctx, file_id: int, pages, *, can_fetch: bool) -> dict:
    first, last = _pages(pages)
    data = queries.read_pages(ctx.conn, file_id, first, last)
    result = {"archivo_id": data["id"], "archivo": data["archivo"], "curso": data["curso"], "unidad": data["unidad"],
              "paginas": data["paginas"], "idioma": data["idioma"], "url": data["url"]}
    total = 0
    kept = []
    for page in data["contenido"]:
        total += len(page["texto"])
        if total > MAX_READ_CHARS and kept:
            result["aviso"] = f"Texto recortado en la {data['unidad']} {kept[-1]['pagina']}; pide un rango más corto."
            break
        kept.append({**page, "cita": citations.cite(data["archivo"], data["unidad"], page["pagina"], url=data["url"])})
    result["contenido"] = kept
    if kept:  # a blank page inside the range was read too
        citations.record(ctx.conn, ctx.bot, ctx.session, data["id"], range(kept[0]["pagina"], kept[-1]["pagina"] + 1),
                         ctx.now())
    if data["indexado"] == "escaneado":
        result["aviso"] = _scan_notice(ctx, data["ocr"], can_fetch=can_fetch)
    elif not data["descargado"]:
        result["aviso"] = "Todavía no lo bajé del aula: usa bajar_archivo y vuelve a leerlo."
    elif not kept:
        result["aviso"] = "El archivo no tiene texto indexado."
    return result


def _catalog_entry(ctx: Ctx, f: dict, main: set[int], copies: Counter, several_courses: bool) -> dict:
    entry = {"id": f["id"], "archivo": f["archivo"]}
    if several_courses:
        entry["curso"] = f["curso"]
    for key in ("modulo", "seccion", "carpeta"):
        if f[key]:
            entry[key] = f[key]
    if f["origen"] and not f["origen"].startswith(("Archivos", "Módulo")):
        entry["origen"] = f["origen"]
    entry["estado"] = queries.file_state(f, ctx.cfg.core.max_file_mb)
    if f["tamano"]:
        entry["mb"] = round(f["tamano"] / 1024 / 1024, 1)
    for key, value in (("paginas", f["paginas"]), ("idioma", f["idioma"]), ("subido", (f["subido"] or "")[:10]),
                       ("libro_principal", f["id"] in main), ("semestre_anterior", f["anterior"]),
                       ("copias", copies.get(f["id"]))):
        if value:
            entry[key] = value
    return entry


def _media_entry(f: dict, several_courses: bool) -> dict:
    entry = {"archivo": f["archivo"]}
    if several_courses:
        entry["curso"] = f["curso"]
    for key in ("modulo", "seccion", "carpeta"):
        if f[key]:
            entry[key] = f[key]
    if f["subido"]:
        entry["subido"] = f["subido"][:10]
    entry["url"] = f["url"]
    return entry


def _modules(ctx: Ctx, course_ids: list[int] | None, name: str | None) -> dict:
    """The Modules page of each course, in its order: a subheader («título») heads the items under it."""
    items = queries.module_items(ctx.conn, course_ids, name)
    missed = bool(name and not items and course_ids)
    if missed:  # the professor's words are not the student's: show the whole page rather than nothing
        items = queries.module_items(ctx.conn, course_ids)
    if not items:
        return {"modulos": [], "nota": (
            "Ningún ítem de los Módulos tiene ese nombre: prueba con otra palabra, o busca en tareas (con «buscar») y "
            "en anuncios." if name else "No tengo los Módulos de esa materia: el aula no los muestra o todavía no "
            "los leo. Busca en archivos, tareas y anuncios.")}
    tz, several = ctx.cfg.core.tz, len({i["curso_id"] for i in items}) > 1
    modules: list[dict] = []
    last = None
    for item in items[:MODULE_ITEM_LIMIT]:
        if (item["curso_id"], item["modulo"]) != last:
            last = (item["curso_id"], item["modulo"])
            modules.append({**({"curso": item["curso"]} if several else {}), "modulo": item["modulo"], "items": []})
        entry = {"tipo": item["tipo"], "titulo": item["titulo"]}
        if name and item["seccion"] and item["tipo"] != "título":
            entry["seccion"] = item["seccion"]
        for key in ("archivo_id", "tarea_id", "enlace_id"):
            if item.get(key) is not None:
                entry[key] = item[key]
        if item.get("vence"):
            entry["vence"] = timefmt.human(item["vence"], tz)
        if item["url"]:
            entry["url"] = item["url"]
        modules[-1]["items"].append(entry)
    result: dict = {"modulos": modules}
    notes = ["Si pide un link, una grabación o una herramienta (Perusall, Zoom), dale la «url» de cada ítem, sin "
             "explicar cómo se abre ni por qué se la das. Un «título» es texto que el profesor puso entre "
             "los ítems (un ID de Zoom, una indicación): léelo. Un archivo se lee con leer_archivo(archivo_id); una "
             "tarea, con ver_tarea(tarea_id)."]
    if missed:
        notes.insert(0, f"Ningún ítem dice «{name}»: te muestro todos los Módulos de la materia; búscalo tú entre ellos.")
    if len(items) > MODULE_ITEM_LIMIT:
        notes.append(f"Muestro {MODULE_ITEM_LIMIT} de {len(items)} ítems: filtra con «materia» o «nombre».")
    result["nota"] = " ".join(notes)
    return result


def _link_entry(link: dict) -> dict:
    """«se puede abrir» (leer_archivo with its enlace_id tries it without a login), «abierto» (its document is
    archivo_id), «no se abre» (it asked for a login, or is gone) or «solo enlace» (a video, a form); `motivo` says why."""
    if link["acceso"] != PUBLIC:
        access = "solo enlace"
    elif link["motivo"]:
        access = "no se abre"
    else:
        access = "abierto" if link["archivo_id"] is not None else "se puede abrir"
    entry = {"enlace_id": link["enlace_id"], "titulo": link["titulo"], "tipo": link["tipo"], "acceso": access}
    for key in ("motivo", "modulo", "seccion", "origen", "archivo_id"):
        if link[key] is not None and not (key == "origen" and str(link[key]).startswith("Módulo")):
            entry[key] = link[key]
    entry["url"] = link["url"]
    return entry


MONTH_NAMES = {name: n for n, names in enumerate((
    ("enero",), ("febrero",), ("marzo",), ("abril",), ("mayo",), ("junio",), ("julio",), ("agosto",),
    ("septiembre", "setiembre"), ("octubre",), ("noviembre",), ("diciembre",)), 1) for name in names}
DATE_IN_TEXT = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MONTH_NAMES) + r")\b", re.I)


def _dates_in(text: str | None, posted: str | None) -> dict[str, str]:
    """«13 de Octubre» → «martes 13 oct 2026»: the model got the weekday of an announcement's dates wrong."""
    base = timefmt.parse(posted) or datetime.now()
    found = {}
    for m in DATE_IN_TEXT.finditer(text or ""):
        year = base.year
        try:
            day = datetime(year, MONTH_NAMES[m[2].lower()], int(m[1]))
            if day.date() < base.date() - timedelta(days=120):  # «5 de enero» written in December
                day = day.replace(year=year + 1)
        except ValueError:
            continue
        found[m[0]] = f"{timefmt.DAYS_LONG[day.weekday()]} {day.day} {timefmt.MONTHS[day.month - 1]} {day.year}"
    return found


def _announcements(conn, course_ids: list[int] | None, n: int, tz) -> list[dict]:
    items = queries.announcements(conn, course_ids, limit=n)
    for item in items:
        if dates := _dates_in(item.get("texto"), item.get("publicado")):
            item["fechas_del_texto"] = dates  # the weekday of each date in it: copy these, never work one out
        if item.get("publicado"):  # Canvas gives UTC: the model shifted «19:27» to «mar 13, 00:27»
            item["publicado"] = timefmt.human(item["publicado"], tz)
        item["enlaces"] = [_link_entry(link) for link in item["enlaces"]]
        for key in ("archivos", "enlaces"):
            if not item[key]:
                del item[key]
    return items


def _open_link(ctx: Ctx, link_id: int, retry: bool) -> int:
    try:
        file_id = ctx.aula.fetch_link(link_id, retry=retry)
    except CanvasError as exc:
        raise ToolError(str(exc)) from None
    _read_now(ctx, file_id)
    return file_id


@contextmanager
def _working(ctx: Ctx, kind: str, text: str):
    """A line in the captain's chat while a slow tool works («busco exámenes…»). Not again while the same work goes
    on (a bot trying another name a few seconds after the last search ended). Wall-clock time: AULA_NOW only moves
    the academic calendar."""
    key = f"notice:{ctx.bot}:{kind}"
    last = get_meta(ctx.conn, key)
    if (not last or time.time() - float(last) >= NOTICE_GAP) and not _no_chat(ctx):
        try:
            group = _group_chat(ctx)
            chat = WhatsApp(group, ctx.cfg.whatsapp_bridge) if group else _whatsapp_chat(ctx)
            (chat or Telegram(load_telegram_secrets(ctx.code), api=ctx.cfg.telegram_api)).send(text)
        except (TelegramError, ConfigError) as exc:  # a courtesy: the work goes on without it
            log.warning("aviso «%s»: %s", kind, exc)
    try:
        yield
    finally:
        try:
            set_meta(ctx.conn, key, str(time.time()))
            ctx.conn.commit()  # an open write would lock every other bot's tools out of the database
        except sqlite3.Error as exc:
            log.warning("aviso «%s»: %s", kind, exc)


def _find_exams(ctx: Ctx, args: dict) -> dict:
    names = list(dict.fromkeys(" ".join(str(n).split()) for n in args.get("names") or [] if str(n).strip()))
    if not names:
        raise ToolError("Dime en «names» al menos un nombre de la materia.")
    if len(names) > MAX_EXAM_NAMES:
        raise ToolError(f"Hasta {MAX_EXAM_NAMES} nombres por búsqueda: deja los más probables.")
    first = _int(args.get("from_year"), "from_year", None, 1990, 2100)
    last = _int(args.get("to_year"), "to_year", None, 1990, 2100)
    evaluation = args.get("evaluation") or None
    if evaluation and evaluation not in dspace.ORDER:
        raise ToolError(f"«evaluation» debe ser uno de: {', '.join(dspace.ORDER)}.")
    n = _int(args.get("n"), "n", 20, 1, 60)
    try:
        with _working(ctx, "dspace", "🔎 Un momento, busco exámenes anteriores en DSpace, el repositorio de ESPOL…"):
            exams, counts = dspace.search(ctx.cfg.core, names)
    except dspace.DSpaceError as exc:
        raise ToolError(f"No pude buscar en DSpace: {exc}. Dile que lo intente más tarde o que busque en "
                        f"{dspace.BASE}.") from None
    kept = [e for e in exams if (not first or (e.year or 0) >= first) and (not last or (e.year or 9999) <= last)
            and (not evaluation or e.evaluation == evaluation)]
    subjects: dict[str, dict] = {}
    for exam in kept:  # newest first, so each subject is shown as its newest exam spells it
        entry = subjects.setdefault(normalized_name(exam.subject), {"subject": exam.subject, "exams": 0, "years": []})
        entry["exams"] += 1
        entry["years"] += [exam.year] if exam.year else []
    result: dict = {"exams": [{key: value for key, value in (
        ("exam_id", e.exam_id), ("title", e.title), ("subject", e.subject), ("period", e.period),
        ("evaluation", e.evaluation), ("group", e.group), ("faculty", e.faculty), ("url", e.url)) if value}
        for e in kept[:n]], "total": len(kept), "found_by_name": counts}
    if len(subjects) > 1:
        result["subjects"] = [{"subject": s["subject"], "exams": s["exams"],
                               **({"years": f"{min(s['years'])}–{max(s['years'])}"} if s["years"] else {})}
                              for s in sorted(subjects.values(), key=lambda s: -s["exams"])[:15]]
    notes = []
    if not kept:
        notes.append(f"Con esos filtros no queda ninguno (sin filtros hay {len(exams)})." if exams else
                     "DSpace no tiene exámenes con esos nombres.")
        notes.append("Antes de decirle que no hay, prueba otras formas del nombre: el completo, abreviado como lo "
                     "escribe un profesor («Prog. Orientada a Objetos»), el nombre viejo de la materia, una materia "
                     "parecida o una palabra clave del nombre. Si tampoco aparece, díselo así; nunca inventes un examen.")
    else:
        notes.append("Van del más nuevo al más viejo; dile el período de cada uno (los de hace muchos años pueden ser "
                     "de otro sílabo). Para leerlo o resolverlo, open_past_exam con su exam_id.")
    if result.get("subjects"):
        notes.append("Salieron varias materias («subjects»): quédate con las que son la suya o pregúntale.")
    if len(kept) > n:
        notes.append(f"Muestro {n} de {len(kept)}: filtra con from_year, to_year o evaluation, o pide más con «n».")
    if any(count < 0 for count in counts.values()):
        notes.append(f"Un nombre es demasiado general (más de {dspace.MAX_MATCHES} títulos): usa más palabras.")
    result["note"] = " ".join(notes)
    return result


def _open_exam(ctx: Ctx, args: dict, course_id: int, scope: list[int] | None) -> dict:
    """Downloads an exam from DSpace into the material of `course_id` (once: a copy another bot already has is
    reused) and reads it like any document, each page with its citation."""
    exam_id = _int(args.get("exam_id"), "exam_id", None, 1, 10**9)
    if exam_id is None:
        raise ToolError("Dime «exam_id» (de find_past_exams).")
    url = dspace.page_url(exam_id)
    copies = [r for r in ctx.conn.execute("SELECT id, course_id, display_name, local_path FROM files "
                                          "WHERE html_url = ? AND active = 1 ORDER BY id DESC", (url,))
              if r["local_path"] and Path(r["local_path"]).exists()]
    file_id = next((r["id"] for r in copies if scope is None or r["course_id"] in scope), None)
    if file_id is None and copies:
        file_id = materials.add_local(ctx.conn, ctx.cfg.core, course_id, Path(copies[0]["local_path"]),
                                      name=copies[0]["display_name"], source=dspace.SOURCE, html_url=url, in_place=True)
    if file_id is None:
        try:
            with _working(ctx, "dspace-open", "📥 Bajo el examen de DSpace para leerlo…"):
                exam, document, kind = dspace.fetch(ctx.cfg.core, exam_id)
        except dspace.DSpaceError as exc:
            raise ToolError(f"No pude bajar ese examen: {exc}. Dale el enlace para que lo abra: {url}") from None
        path = ctx.cfg.core.data_dir / "dspace" / f"{exam_id}.{kind}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(document)
        name = re.sub(r"\.(?:pdf|docx?|pptx?)$", "", exam.title, flags=re.I)
        file_id = materials.add_local(ctx.conn, ctx.cfg.core, course_id, path, name=safe_filename(f"{name}.{kind}"),
                                      source=dspace.SOURCE, html_url=url, in_place=True)
        _read_now(ctx, file_id)
    result = _read(ctx, file_id, args.get("pages"), can_fetch=ctx.code is not None)
    result["nota"] = ("Es un examen de DSpace, sin resolución oficial: si lo resuelves, hazlo pregunta por pregunta con "
                      "su explicación y di que la resolución es tuya. Cita cada pregunta con la «cita» de su página. Si "
                      "te faltan páginas, leer_archivo con su archivo_id.")
    return result


def _material(ctx: Ctx, course_ids: list[int] | None, name: str | None, book: dict | None) -> dict:
    """The catalog: every document of the courses (read or not), then their outside links. Only files a
    bot can read count (a Canvas course page also holds images like anuncios.png or silabos.png, which a
    model reads as «the syllabus is uploaded»); copies of the same file are listed once."""
    kinds = _kinds(ctx)
    found = queries.files(ctx.conn, course_ids, name)
    readable = [f for f in found if f["extension"] in kinds]
    media = [f for f in found if queries.is_media(f) and not f["copia_de"]]
    main = libros.file_ids(book) if book else set()
    copies = Counter(f["copia_de"] for f in readable if f["copia_de"])
    kept = sorted((f for f in readable if not f["copia_de"]), key=lambda f: (f["id"] not in main, f["anterior"]))
    limit = FILTERED_LIMIT if name else CATALOG_LIMIT
    several = len({f["curso_id"] for f in kept}) > 1
    result: dict = {}
    if book and book["titulo"]:
        result["libro_principal"] = {"titulo": book["titulo"], "archivo_ids": sorted(main)}
    result["material"] = [_catalog_entry(ctx, f, main, copies, several) for f in kept[:limit]]
    notes = []
    if not readable:
        notes.append(f"No hay material del curso que puedas leer ({', '.join(k.upper() for k in sorted(kinds))})"
                     + (" con ese nombre." if name else " en el aula virtual todavía."))
    if any(e["estado"] == "sin bajar" for e in result["material"]):
        notes.append("«sin bajar» no es un límite: leer_archivo lo baja y lo lee en el momento. Si lo que pide puede "
                     "estar ahí, léelo ya, sin ofrecerlo ni preguntar.")
    if media:
        result["videos"] = [_media_entry(f, several) for f in media[:LINK_LIMIT]]
        notes.append("«videos» son grabaciones de clase, videos y audios subidos al aula: no los ves ni los oyes, pero "
                     "existen. Si piden una grabación o un video, pásale su «url» (abre en el aula con su sesión).")
    if len(kept) > limit:
        notes.append(f"Muestro {limit} de {len(kept)} documentos (primero el libro principal y lo de este semestre): "
                     "pide con «nombre» (parte del nombre, módulo, sección o carpeta) para ver otros.")
    if copies:
        notes.append(f"{sum(copies.values())} copia(s) del mismo archivo en otra carpeta o año no se listan "
                     "(«copias» dice cuántas tiene cada uno).")
    others = len(found) - len(readable) - sum(1 for f in found if queries.is_media(f))
    if others:
        result["otros_archivos"] = others
        notes.append(f"Hay {others} archivo(s) más que no son material que puedas leer (imágenes u otros formatos, casi "
                     "siempre adornos de la página del aula): no hables de ellos como sílabo, módulos, temas o "
                     "contenido del curso.")
    links = queries.links(ctx.conn, course_ids, name)
    if links:
        result["enlaces"] = [_link_entry(link) for link in links[:LINK_LIMIT]]
        if len(links) > LINK_LIMIT:
            notes.append(f"Muestro {LINK_LIMIT} de {len(links)} enlaces; filtra con «nombre».")
    if notes:
        result["nota"] = " ".join(notes)
    return result


def _book_json(ctx: Ctx, subject: materias.Subject, book: dict, *, own_bot: bool) -> dict:
    result = {k: v for k, v in book.items() if k != "pedido" and v not in (None, [], "")}
    result["complementaria"] = book["complementaria"][:6]
    if not book["titulo"]:
        result["nota"] = ("No sé cuál es: el sílabo no lo dice o no está en el aula. Si el estudiante te lo dice, "
                          "guárdalo con libro_principal(titulo=…).")
    elif not libros.readable_files(book):
        result["nota"] = ("No tengo un PDF suyo que pueda leer. " + libros.handover(ctx.cfg.core, subject)
                          + (" Ya se lo pedí una vez; no insistas: dilo solo si pregunta." if book["pedido"] else ""))
    elif own_bot and any(f["estado"] != "leído" for f in book["archivos"]):
        result["nota"] = "Un archivo sin bajar se baja con bajar_archivo; uno escaneado se mira con ver_pagina."
    return result


def _schedule_json(ctx: Ctx, code: str | None = None) -> dict:
    try:
        classes = horario.load(ctx.cfg.core)
    except ConfigError as exc:
        raise ToolError(str(exc)) from None
    if code:
        classes = horario.for_subject(classes, code)
    subjects = ctx.subjects()
    return {"archivo": str(horario.path(ctx.cfg.core)), "clases": horario.to_json(classes),
            "texto": horario.render(classes, subjects, html=False) if classes else
            "Todavía no hay horario guardado. Pídele una captura de su horario de ESPOL (con la columna de horas)."}


def _upcoming(ctx: Ctx, days: int, code: str | None = None) -> list[dict]:
    try:
        classes = horario.load(ctx.cfg.core)
    except ConfigError:
        return []
    names = horario.names(ctx.subjects())
    now = ctx.now()
    return [{"materia": c.materia, "nombre": names.get(c.materia, c.materia),
             "cuando": f"{timefmt.DAYS_LONG[start.weekday()]} {start.day} {timefmt.MONTHS[start.month - 1]}, "
                       f"{c.inicio:%H:%M}–{c.fin:%H:%M}", "aula": c.aula}
            for start, c in horario.occurrences(classes, now, now + timedelta(days=days), ctx.cfg.core.tz, code,
                                                ctx.cfg.classes_resume)]


def _todo_due(ctx: Ctx, value, now: datetime) -> tuple[datetime | None, bool]:
    """(due moment, all day) from «AAAA-MM-DD» or «AAAA-MM-DD HH:MM»; a date alone is due at the end of that day."""
    text = str(value or "").strip()
    if not text:
        return None, False
    try:
        moment = datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        raise ToolError("«due» debe ser AAAA-MM-DD o AAAA-MM-DD HH:MM.") from None
    all_day = len(text) <= 10
    if all_day:
        moment = moment.replace(hour=23, minute=59)
    moment = moment.replace(tzinfo=ctx.cfg.core.tz) if moment.tzinfo is None else moment
    if moment < now:
        raise ToolError(f"Esa fecha ya pasó (hoy es {timefmt.human(now, ctx.cfg.core.tz)}): revisa qué día "
                        "quiso decir.")
    return moment, all_day


def _todo_json(ctx: Ctx, todo: dict, now: datetime) -> dict:
    result = {"id": todo["id"], "text": todo["text"]}
    if todo["subject"]:
        result["subject"] = todo["subject"]
    if todo["due_at"]:
        result["due"] = messages.todo_due(todo, ctx.cfg.core.tz)
        result["overdue"] = timefmt.parse(todo["due_at"]) < now
    return result


DELIVERABLE_GROUP = {"overdue": "atrasada", "urgent": "vence en menos de 24 h", "weighted": "por lo que vale en su nota",
                     "unweighted": "sin peso conocido, por fecha"}


def _deliverable_json(ctx: Ctx, entry: priority.Entry, now: datetime) -> dict:
    """An assignment (tipo «entrega») or a dated to-do of his list (tipo «tu_lista»), as semana lists them."""
    data = {"tipo": "tu_lista", **_todo_json(ctx, entry.item, now)} if entry.todo else {"tipo": "entrega", **entry.item}
    data["grupo"] = DELIVERABLE_GROUP[entry.tier]
    if messages.weight_text(entry):
        data["peso"] = messages.weight_text(entry)
    return data


def _notebook_json(nb: Notebook, kind: str | None, n: int, open_only: bool = False) -> dict:
    if kind and kind not in KINDS:
        raise ToolError(f"«tipo» debe ser uno de: {', '.join(KINDS)}.")
    return {"materia": nb.code, "resumen": nb.overview(),
            "entradas": nb.entries(kind=kind, limit=n, open_only=open_only)}


NO_SCHEME = ("No sé cómo se evalúa {name} este semestre: no hay un esquema guardado. Búscalo en el sílabo o las "
             "políticas del curso (archivos, leer_archivo) y en los anuncios (este semestre el primer parcial no tiene "
             "examen por El Niño y cada materia lo maneja distinto), y propónselo con propose_grading_scheme. Si no lo "
             "encuentras, díselo así y pregúntale cómo se evalúa: nunca inventes pesos.")
SCHEME_PROPERTIES = {
    "periods": {"type": "array", "description": "las partes de la nota final: «Primer parcial», «Segundo parcial», "
                                                "«Mejoramiento», o una sola («Curso») si el sílabo pesa todo junto",
                "items": {"type": "object", "properties": {
                    "name": {"type": "string"},
                    "weight": {"type": "number", "description": "% de la nota final; los períodos suman 100 (el "
                                                                "mejoramiento no lleva)"},
                    "improvement": {"type": "boolean", "description": "true si es el mejoramiento: reemplaza al período "
                                                                      "más bajo si sale mayor"},
                    "replaces": {"type": "array", "items": {"type": "string"},
                                 "description": "mejoramiento: qué períodos puede reemplazar (vacío: cualquiera)"},
                    "start": {"type": "string", "description": "AAAA-MM-DD: desde cuándo cuentan sus tareas del aula"},
                    "end": {"type": "string", "description": "AAAA-MM-DD: hasta cuándo"},
                    "exception": {"type": "string", "description": "en qué cambia este semestre respecto del sílabo y "
                                                                   "por qué (ej. sin examen por El Niño: la lección de la "
                                                                   "semana 7 vale lo del examen)"},
                    "components": {"type": "array", "items": {"type": "object", "properties": {
                        "name": {"type": "string", "description": "«Examen», «Lecciones», «Talleres»…"},
                        "weight": {"type": "number", "description": "% del período; los componentes suman 100"},
                        "match": {"type": "array", "items": {"type": "string"},
                                  "description": "partes del nombre de sus tareas en el aula («lección», «taller»)"},
                        "assignment_ids": {"type": "array", "items": {"type": "integer"},
                                           "description": "IDs de tareas del aula (de notas) que van aquí"},
                        "expected_count": {"type": "integer", "description": "cuántas notas tendrá en total, si el "
                                                                             "documento lo dice («4 lecciones»)"}},
                        "required": ["name", "weight"]}}},
                    "required": ["name", "components"]}},
    "passing_grade": {"type": "number", "description": "nota para aprobar, sobre 100 (por defecto 60)"},
    "sources": {"type": "array", "items": {"type": "string"},
                "description": "de dónde sale cada peso: «Políticas del curso, pág. 2», «anuncio del 29/09», «me lo dijo "
                               "el estudiante»"},
    "open_questions": {"type": "array", "items": {"type": "string"},
                       "description": "lo que no pudiste confirmar, como pregunta (ej. «¿Cómo se reemplaza el examen del "
                                      "primer parcial?»)"},
}
STATUS_PROPERTIES = {
    "what_if": {"type": "array", "description": "supón este % en lo que falta de esas partes («¿y si saco 70 en la "
                                               "lección?»)",
                "items": {"type": "object", "properties": {"period": {"type": "string"}, "component": {"type": "string"},
                                                           "score": {"type": "number", "description": "0 a 100"}},
                          "required": ["period", "component", "score"]}},
    "target": {"type": "number", "description": "la nota final a la que apunta, si no es solo aprobar"},
}
GRADE_PROPERTIES = {
    "period": {"type": "string", "description": "el período del esquema"},
    "component": {"type": "string", "description": "el componente de ese período"},
    "label": {"type": "string", "description": "qué fue: «Lección 2», «Examen»"},
    "score": {"type": "number"},
    "out_of": {"type": "number", "description": "sobre cuánto (10, 20, 100…)"},
    "remove": {"type": "boolean", "description": "true para borrar una nota que anotaste mal"},
}


def _bounded(value, name: str, lo: float, hi: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ToolError(f"«{name}» debe ser un número.") from None
    if not lo <= number <= hi:
        raise ToolError(f"«{name}» debe estar entre {lo:g} y {hi:g}.")
    return number


def _saved_scheme(ctx: Ctx, subject: materias.Subject) -> dict:
    saved = store.grading_scheme(ctx.conn, subject.code)
    if saved is None:
        raise ToolError(NO_SCHEME.format(name=subject.name))
    return saved["scheme"]


def _component(scheme: dict, subject: materias.Subject, period, component) -> tuple[str, str]:
    found = grades.find_component(scheme, str(period or ""), str(component or ""))
    if found is None:
        raise ToolError(f"No hay «{period} · {component}» en el esquema de {subject.name}. Sus partes: "
                        + "; ".join(grades.component_names(scheme)) + ".")
    return found


def _grade_status(ctx: Ctx, subject: materias.Subject, args: dict) -> dict:
    saved = store.grading_scheme(ctx.conn, subject.code)
    if saved is None:
        return {"subject": subject.name, "scheme": None, "message": NO_SCHEME.format(name=subject.name)}
    what_if = {}
    for entry in args.get("what_if") or []:
        if not isinstance(entry, dict):
            raise ToolError("«what_if» es una lista de {period, component, score}.")
        what_if[_component(saved["scheme"], subject, entry.get("period"), entry.get("component"))] = \
            _bounded(entry.get("score"), "score", 0, 100)
    target = _bounded(args["target"], "target", 1, 100) if args.get("target") not in (None, "") else None
    data = grades.status(ctx.conn, subject, ctx.cfg.core.tz, what_if=what_if, target=target)
    result = data["result"]
    message = "Muéstrale «summary» tal cual: son cuentas ya hechas, no las rehagas ni las redondees distinto."
    if result["open_questions"]:
        message += " Hay cosas sin confirmar («open_questions»): pregúntaselas y, con su respuesta, propón el esquema corregido."
    if result["unassigned_grades"]:
        message += " Hay notas del aula que no van en ninguna parte del esquema: pregúntale a cuál van."
    return {"subject": subject.name, "summary": data["summary"], "details": result, "saved_at": data["saved_at"],
            "message": message}


QUIZ_QUESTIONS = {"type": "array", "maxItems": quiz.MAX_QUESTIONS, "items": {
    "type": "object",
    "properties": {
        "question": {"type": "string", "description": f"hasta {quiz.QUESTION_CHARS} caracteres"},
        "options": {"type": "array", "items": {"type": "string"},
                    "description": f"de {quiz.MIN_OPTIONS} a {quiz.MAX_OPTIONS} opciones, hasta {quiz.OPTION_CHARS} "
                                   "caracteres cada una (yo las mezclo)"},
        "answer": {"type": "string", "description": "la opción correcta, escrita igual que en options"},
        "explanation": {"type": "string", "description": "por qué es la correcta, en una frase de hasta ~120 "
                                                         "caracteres (se ve al responder)"},
        "file_id": {"type": "integer", "description": "el archivo del material de donde sale"},
        "page": {"type": "integer", "description": "su página o diapositiva"},
        "entry_id": {"type": "integer", "description": "o la entrada del cuaderno de la materia de donde sale "
                                                       "(una foto, un apunte, un texto que te pasó)"}},
    "required": ["question", "options", "answer", "explanation"]}}
PORTAL_TOPICS = ("historial", "promedio", "avance", "calificaciones", "horario", "examenes", "registro", "practicas",
                 "deudas", "moocs", "todo")
# topic → the copy's sections it answers from, as they are
PORTAL_PLAIN = {"registro": ("registradas", "disponibles", "itinerario"), "practicas": ("practicas", "ofertas"),
                "deudas": ("deudas",), "moocs": ("moocs",)}
PORTAL_OLD = timedelta(days=30)
GPA_NOTE = ("Give the GPA exactly as the portal shows it (`gpa`, from Información General), never one you work out "
            "from the grades. If `gpa` is empty this copy was saved before Vinci read that page: say so and offer to "
            "update it (refresh: true).")
PORTAL = ("ESPOL's Académico (academico.espol.edu.ec), not the aula virtual: the student's academic history (every "
          "subject with its grade and status: approved, failed, credited, in progress), the GPA and the progress "
          "through the degree as the portal shows them, credits and requirements of the degree, this term's grades, "
          "the class and exam timetables (parcial, final, mejoramiento), the subjects registered this term with their "
          "exam grades, the subjects the portal offers to register now with their paralelos (and the itinerary ones), "
          "the internship hours done and missing and the open internship offers, whether they owe anything, and the "
          "MOOCs passed. Use it for those questions, never "
          "`notas` or `semana`. With a saved copy it answers from it, with when it was read and its term. With none "
          "(or with refresh) it sends the student a «🎓 Conectar Académico» button to sign in on a page of their own; "
          "their question comes back to you by itself once the copy is saved. Never ask for their user, password or "
          "CAPTCHA in the chat.")
PORTAL_PROPERTIES = {
    "topic": {"type": "string", "enum": list(PORTAL_TOPICS),
              "description": "historial: approved/failed subjects; promedio: GPA; avance: credits and progress; "
                             "calificaciones: this term's grades; horario: class timetable; examenes: exam timetable; "
                             "registro: registered and offered subjects; practicas: internship hours and offers; "
                             "deudas: what they owe; moocs: MOOCs passed"},
    "question": {"type": "string", "description": "the student's question, in their words (it comes back to you "
                                                  "after they connect)"},
    "refresh": {"type": "boolean", "description": "true only when they ask to update or reconnect the Académico"},
}


def _submission(ctx: Ctx, row, code: str, paths, document: dict | None = None) -> tuple:
    """Checks that the aula takes files (of these kinds) for the assignment `row`, and gets what goes up ready: one PDF
    from the photos the student sent, their files as they are, or the PDF of a `document` Vinci wrote (homework.py);
    (name, proposal id, folder, files, pages, thumbnail, card) for the bot to show with «Entregar»."""
    assignment_id, name, now = row["id"], row["name"], ctx.now()
    if not row["active"]:
        raise ToolError(f"«{name}» ya no está en el aula.")
    types = set((row["submission_types"] or "").split(",")) - {""}
    if "online_upload" not in types:
        raise ToolError(f"«{name}» no recibe archivos en el aula (se entrega: {', '.join(sorted(types)) or 'nada'}). "
                        "Díselo; no prepares nada.")
    lock = timefmt.parse(row["lock_at"])
    if lock and lock < now:
        raise ToolError(f"El aula cerró «{name}» el {timefmt.human(lock, ctx.cfg.core.tz)}. Díselo.")
    if document is not None:
        return _drafted(ctx, row, code, document)
    if not isinstance(paths, list) or not paths or not all(isinstance(f, str) and f.strip() for f in paths):
        raise ToolError("«files» es la lista de rutas de las fotos, en el orden de las páginas, o la de sus archivos.")
    sources = [_document(ctx, str(f)) for f in paths]
    photos = [f for f in sources if f.suffix.lower() in submission.IMAGE_TYPES]
    if photos and len(photos) < len(sources):
        raise ToolError("Mezclaste fotos con archivos: las fotos van en un PDF y los archivos tal cual, en entregas "
                        "aparte. Pregúntale cuál de las dos entrega.")
    if photos and len(photos) > submission.MAX_PAGES:
        raise ToolError(f"Son muchas fotos: armo PDF de hasta {submission.MAX_PAGES} páginas.")
    if not photos and len(sources) > submission.MAX_FILES:
        raise ToolError(f"Son muchos archivos: entrego hasta {submission.MAX_FILES} juntos. Que te mande un ZIP.")
    names = [submission.upload_name(name)] if photos else [submission.sent_name(f) for f in sources]
    allowed = sorted(set((row["allowed_extensions"] or "").split(",")) - {""})
    refused = submission.refused(names, allowed)
    if refused:
        raise ToolError(f"«{name}» solo acepta {', '.join(allowed)} en el aula, y esto es {', '.join(refused)}. "
                        "Díselo; no prepares nada.")
    dest = submission.new_folder(ctx.cfg.core, code, assignment_id, now)
    try:
        if photos:
            pages, thumb = submission.build_pdf(sources, dest / names[0])
        else:
            pages, thumb = submission.take_files(sources, dest)
    except submission.SubmitError as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise ToolError(str(exc)) from None
    files = submission.files_of(dest)
    proposal_id = store.new_submission_proposal(ctx.conn, code, row["course_id"], assignment_id, name,
                                                str(dest), pages, now, group_chat=_group_chat(ctx))
    card = messages.submission_card(name, row["course_name"], row["due_at"], pages, ctx.cfg.core.tz, now,
                                    has_submission=bool(row["done"]), from_photos=bool(photos),
                                    files=[f.name for f in files])
    return name, proposal_id, dest, files, pages, thumb, card


def _drafted(ctx: Ctx, row, code: str, document: dict) -> tuple:
    name, now = row["name"], ctx.now()
    upload = submission.upload_name(name)
    allowed = sorted(set((row["allowed_extensions"] or "").split(",")) - {""})
    if submission.refused([upload], allowed):
        raise ToolError(f"«{name}» solo acepta {', '.join(allowed)} en el aula, no PDF. Díselo; no prepares nada.")
    if isinstance(document, dict) and not str(document.get("course") or "").strip():
        document = {**document, "course": materias.short_name(row["course_name"])}
    dest = submission.new_folder(ctx.cfg.core, code, row["id"], now)
    try:
        pages, thumb = homework.build(dest / upload, document, now)
    except homework.HomeworkError as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise ToolError(f"No pude armar el documento: {exc}. Corrígelo y vuelve a llamarme.") from None
    files = submission.files_of(dest)
    proposal_id = store.new_submission_proposal(ctx.conn, code, row["course_id"], row["id"], name, str(dest), pages,
                                                now, group_chat=_group_chat(ctx))
    card = messages.submission_card(name, row["course_name"], row["due_at"], pages, ctx.cfg.core.tz, now,
                                    has_submission=bool(row["done"]), from_photos=False, drafted=True,
                                    files=[f.name for f in files])
    return name, proposal_id, dest, files, pages, thumb, card


def _press(ctx: Ctx, data: str) -> dict:
    """What the button with this callback data does (botones.py), as a tool: «ya lo entregué» typed instead of pressed."""
    from espol_bot import botones
    answer = botones.handle(ctx.cfg, data, ctx.now())
    return {"hecho": whatsapp_text(answer.get("respuesta") or answer.get("aviso") or ""),
            "mensaje": "Confírmaselo en una línea, con tus palabras."}


def _no_chat(ctx: Ctx) -> bool:
    """A terminal session (`hermes chat`, `vinci-check eval`): it is nobody's chat, so nothing goes out to one."""
    return _channel(ctx).get("canal") == "cli"


def _whatsapp_chat(ctx: Ctx, *, to_send: bool = True) -> WhatsApp | None:
    """The owner's private WhatsApp chat when this conversation happens on WhatsApp; a friend's Vinci lives there.
    None: Telegram. `to_send` False only asks where the conversation is."""
    if to_send and _no_chat(ctx):
        raise ToolError("Esta conversación es de la terminal, no de un chat: no hay a dónde mandarlo. Contesta con "
                        "texto.")
    owner = None
    if ctx.cfg.friend:
        owner = load_secret_values().get("WHATSAPP_OWNER")
    elif not ctx.cfg.telegram:
        settings = whatsapp_settings()
        owner = settings.captain if settings else None
    elif _channel(ctx).get("canal") == "whatsapp":
        settings = whatsapp_settings()
        owner = settings.captain if settings else None
    return WhatsApp(owner, ctx.cfg.whatsapp_bridge, polls=ctx.cfg.core.data_dir) if owner else None


def _group_chat(ctx: Ctx) -> str | None:
    """The WhatsApp group («…@g.us») this tool call's conversation happens in; None in a private chat."""
    return group_policy.group_of(_channel(ctx))


def _show_card(ctx: Ctx, text: str, buttons: list[tuple[str, str]], sender: str | None = None) -> tuple[str, str]:
    """Shows a card with buttons where the conversation is: Telegram's buttons (in `sender`'s chat, a subject code;
    None: Vinci's), or on WhatsApp a message and a poll in the owner's private chat. Returns (where it went, the verb
    for choosing), how the model must refer to it, so it never tells a WhatsApp user to press a button."""
    chat = _whatsapp_chat(ctx) if sender is None else None
    try:
        if chat is not None:
            chat.send(text, buttons)
            return ("le llegó a su chat privado de WhatsApp como mensaje con una encuesta (votar una opción es lo "
                    "mismo que pulsar el botón)", "vote")
        Telegram(load_telegram_secrets(sender), api=ctx.cfg.telegram_api).send(text, buttons)
        return "se lo mostré en una tarjeta con botones en Telegram", "pulse"
    except (TelegramError, ConfigError) as exc:
        raise ToolError(f"No pude mostrarle la tarjeta: {exc}") from None


def _propose_scheme(ctx: Ctx, subject: materias.Subject, args: dict, sender: str | None) -> dict:
    """Validates the scheme and shows it to the captain from `sender`'s chat (a subject code; None: Vinci's)."""
    try:
        scheme = grades.validate({k: args[k] for k in ("periods", "passing_grade", "sources", "open_questions")
                                  if args.get(k) is not None})
    except grades.SchemeError as exc:
        raise ToolError("No puedo proponer ese esquema:\n- " + "\n- ".join(exc.errors)
                        + "\nCorrígelo (con lo que dice el documento, o pregúntale) y vuelve a proponer.") from None
    slots, loose = grades.assign(scheme, grades.assignments(ctx.conn, agenda.course_ids_for(ctx.conn, subject)),
                                 ctx.cfg.core.tz)
    lines = grades.scheme_text(scheme, slots)
    if loose:
        lines.append("❓ Notas del aula que no van en ninguna parte: " + ", ".join(a["name"] for a in loose))
    proposal_id = store.new_scheme_proposal(ctx.conn, subject.code, scheme, ctx.now())
    card = messages.grading_card(subject.name, lines, scheme["open_questions"], scheme["sources"])
    shown, verb = _show_card(ctx, card, [(messages.SCHEME_SAVE_BUTTON, f"v1:g:{proposal_id}:ok"),
                                         (messages.SCHEME_FIX_BUTTON, f"v1:g:{proposal_id}:no")], sender)
    message = (f"El esquema, con «{messages.SCHEME_SAVE_BUTTON}» y «{messages.SCHEME_FIX_BUTTON}», {shown}. Se guarda "
               f"solo cuando {verb} Guardar; tú no puedes guardarlo. Dile en una línea de dónde lo sacaste.")
    if scheme["open_questions"]:
        message += " Pregúntale ahora lo que no pudiste confirmar («open_questions»), una línea por pregunta."
    return {"proposal": proposal_id, "open_questions": scheme["open_questions"],
            "unassigned_grades": [a["name"] for a in loose], "message": message}


def _record_grade(ctx: Ctx, subject: materias.Subject, args: dict) -> dict:
    scheme = _saved_scheme(ctx, subject)
    period, component = _component(scheme, subject, args["period"], args["component"])
    label = " ".join(str(args["label"]).split())[:80]
    if not label:
        raise ToolError("«label» dice qué fue: «Lección 2», «Examen».")
    now = ctx.now()
    if args.get("remove"):
        if not store.set_manual_grade(ctx.conn, subject.code, period, component, label, None, None, now):
            raise ToolError(f"No tenía anotada «{label}» en {period} · {component}.")
        recorded = {"removed": label}
    else:
        if args.get("score") in (None, "") or args.get("out_of") in (None, ""):
            raise ToolError("Dime «score» y «out_of» (8 sobre 10: score 8, out_of 10).")
        out_of = _bounded(args["out_of"], "out_of", 0.01, 1000)
        score = _bounded(args["score"], "score", 0, out_of)
        store.set_manual_grade(ctx.conn, subject.code, period, component, label, score, out_of, now)
        recorded = {"period": period, "component": component, "label": label, "score": score, "out_of": out_of}
    return {"recorded": recorded, **_grade_status(ctx, subject, {})}


# -- Vinci ---------------------------------------------------------------------------------


def _vinci_course_ids(ctx: Ctx, materia: str | None) -> list[int] | None:
    if not materia:
        return None
    subjects = ctx.subjects()
    ambiguous = None
    if subjects:
        try:
            subject = materias.resolve(subjects, materia)
            course_ids = agenda.course_ids_for(ctx.conn, subject)
            if course_ids:
                return course_ids
        except materias.Ambiguous as exc:
            ambiguous = exc
    try:
        return queries.course_ids(ctx.conn, materia)
    except queries.NotFound as exc:
        raise ToolError(str(ambiguous or exc)) from None


def _vinci_subject(ctx: Ctx, materia: str | None) -> materias.Subject | None:
    try:
        return materias.resolve(ctx.subjects(), materia) if materia else None
    except materias.Ambiguous:
        return None


def _books(ctx: Ctx, subjects: list[materias.Subject]) -> dict[str, dict]:
    return {s.code: libros.main_book(ctx.conn, ctx.cfg.core, s, agenda.course_ids_for(ctx.conn, s)) for s in subjects}


def _media_file(ctx: Ctx, path: str) -> Path:
    """A file the student sent this bot (Hermes keeps it in the profile's media cache, or in its own cache for
    WhatsApp: <hermes>/profiles/<bot> → <hermes>/cache, which every profile shares, so there only one this chat
    sent)."""
    if ctx.hermes_home is None:
        raise ToolError("Este servidor no conoce la carpeta de Hermes del bot; no puedo tomar adjuntos.")
    try:
        real = Path(path).expanduser().resolve(strict=True)
    except (FileNotFoundError, RuntimeError, OSError):
        raise ToolError(f"No encuentro el archivo {path}.") from None
    own = [(ctx.hermes_home / d).resolve() for d in MEDIA_DIRS if (ctx.hermes_home / d).exists()]
    shared = ctx.hermes_home.parent.parent / "cache" if ctx.hermes_home.parent.name == "profiles" else None
    whatsapp = [(shared / d).resolve() for d in WHATSAPP_MEDIA_DIRS if shared and (shared / d).exists()]
    if not real.is_file() or not (any(real.is_relative_to(root) for root in own) or
                                  any(real.is_relative_to(root) for root in whatsapp) and _sent_here(ctx, real)):
        raise ToolError("Solo puedo tomar archivos que el estudiante te mandó en este chat por Telegram o WhatsApp "
                        "(los que Hermes guarda en su caché), no otros archivos del computador.")
    if real.stat().st_size > MAX_ATTACHMENT:
        raise ToolError("El archivo es demasiado grande (máximo 50 MB).")
    return real


def _sent_here(ctx: Ctx, path: Path) -> bool:
    """Whether this call's chat sent `path` (adjuntos.json, which the vinci-whatsapp plugin keeps in the profile)."""
    try:
        owners = json.loads((ctx.hermes_home / "adjuntos.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    chat = _channel(ctx).get("chat")
    return bool(chat) and (owners.get(str(path)) or {}).get("chat") == chat


def _document(ctx: Ctx, path: str) -> Path:
    """A document the captain sent: straight to this bot (media cache) or through Vinci (by then in the notebook)."""
    attachments = (notebooks_root(ctx.cfg.core) / (ctx.code or "") / "adjuntos").resolve()
    try:
        real = Path(path).expanduser().resolve(strict=True)
    except (FileNotFoundError, RuntimeError, OSError):
        real = None
    if ctx.code and real and real.is_file() and real.is_relative_to(attachments):
        return real
    return _media_file(ctx, path)


def _kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    return next((kind for kind, exts in MEDIA_EXT.items() if ext in exts), "documento")


def _newest_audio(ctx: Ctx) -> Path | None:
    """The latest audio file in the media cache from the last 30 minutes (for voice notes,
    which Hermes turns into text without telling the agent where the audio is)."""
    if ctx.hermes_home is None:
        return None
    cutoff = datetime.now().timestamp() - RECENT_MEDIA.total_seconds()
    found = []
    for d in MEDIA_DIRS:
        base = ctx.hermes_home / d
        if base.is_dir():
            found += [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXT["audio"]
                      and p.stat().st_mtime >= cutoff]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def _slides_tool(ctx: Ctx) -> Tool:
    def crear(args):
        if ctx.hermes_home is None:
            raise ToolError("No sé dónde guardar el archivo: este servidor corre sin --hermes-home.")
        try:
            path = diapositivas.build(ctx.hermes_home / "cache" / "documents", args.get("titulo"),
                                      args.get("diapositivas") or [], args.get("subtitulo") or "", ctx.now())
        except diapositivas.SlidesError as exc:
            raise ToolError(f"No pude armar la presentación: {exc}.") from None
        return {"ruta": str(path), "diapositivas": len(args["diapositivas"]) + 1}

    return Tool("crear_diapositivas", SLIDES, crear, SLIDES_PROPERTIES, ["titulo", "diapositivas"], read_only=False)


def _page_for_summary(ctx: Ctx, course_ids, visual: dict) -> dict:
    """A page of the material for a summary's visual: its image and its citation."""
    try:
        file_id, page = int(visual.get("archivo_id")), int(visual.get("pagina"))
        info = queries.file_by_id(ctx.conn, file_id)
    except (TypeError, ValueError):
        raise ToolError("Un visual «pagina» lleva el «archivo_id» y la «pagina» de un PDF del material.") from None
    except queries.NotFound as exc:
        raise ToolError(str(exc)) from None
    if course_ids is not None and info["curso_id"] not in course_ids:
        raise ToolError("Ese archivo es de otra materia; solo puedes usar el material de la tuya.")
    if info["extension"] != "pdf" or not info["descargado"]:
        raise ToolError(f"No puedo mostrar páginas de «{info['archivo']}»: solo de un PDF ya bajado del aula.")
    try:
        image = extract.render_page(Path(info["descargado"]), page)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    citations.record(ctx.conn, ctx.bot, ctx.session, file_id, [page], ctx.now())
    return {"imagen": image, "cita": citations.cite(info["archivo"], "página", page, url=info["url"])}


def _summary_tool(ctx: Ctx) -> Tool:
    def crear(args):
        if ctx.hermes_home is None:
            raise ToolError("No sé dónde guardar el archivo: este servidor corre sin --hermes-home.")
        course_ids = agenda.course_ids_for(ctx.conn, ctx.subject()) if ctx.code else None
        sections, wrong = [], []
        for section in args.get("secciones") or []:
            if isinstance(section, dict):
                section = dict(section)
                # The PDF skips the plugin's citation check on replies, so each citation is checked here.
                for key in ("texto", "puntos", "ejemplo", "fuentes"):
                    values = section.get(key)
                    checked = []
                    for value in values if isinstance(values, list) else [values] if values else []:
                        text, changes = citations.check(ctx.conn, ctx.bot, ctx.session, course_ids, str(value),
                                                        ctx.now())
                        wrong += [c["cita"] for c in changes if not c["cambio"].startswith("enlace")]
                        checked.append(text)
                    if checked:
                        section[key] = checked if isinstance(values, list) else checked[0]
            sections.append(section)
            visual = section.get("visual") if isinstance(section, dict) else None
            if isinstance(visual, dict) and visual.get("tipo") == "pagina":
                section["visual"] = {**visual, **_page_for_summary(ctx, course_ids, visual)}
        if wrong:
            raise ToolError("Estas citas no salen de páginas que leíste: " + "; ".join(f"«{c}»" for c in wrong)
                            + ". Léelas con leer_archivo o buscar_material y copia su «cita», o quítalas.")
        try:
            path, pages = resumen.build(ctx.hermes_home / "cache" / "documents", args.get("titulo"), sections,
                                        args.get("subtitulo") or "", args.get("introduccion") or "",
                                        args.get("para_recordar") or [], ctx.now())
        except resumen.SummaryError as exc:
            raise ToolError(f"No pude armar el resumen: {exc}.") from None
        return {"ruta": str(path), "paginas": pages}

    return Tool("crear_resumen", SUMMARY, crear, SUMMARY_PROPERTIES, ["titulo", "secciones"], read_only=False)


def _open_activity(ctx: Ctx, session: str, activity_id) -> dict:
    """The activity named by its #id, else the newest open one in this conversation."""
    found = conversation.open_activities(ctx.conn, session, ctx.now())
    if activity_id not in (None, ""):
        wanted = _int(activity_id, "activity_id", hi=10**12)
        found = [a for a in found if a["id"] == wanted]
    if not found:
        raise ToolError("No hay una actividad abierta con eso en este chat.")
    return found[0]


def _channel(ctx: Ctx) -> dict:
    """Where this tool call's conversation happens, as the vinci-botones plugin passed it with the call."""
    return ctx.channel


def _reminder_at(ctx: Ctx, value, now: datetime) -> datetime:
    try:
        moment = datetime.strptime(str(value or "").strip(), "%Y-%m-%d %H:%M").replace(tzinfo=ctx.cfg.core.tz)
    except ValueError:
        raise ToolError("Cada «at» debe ser AAAA-MM-DD HH:MM (con la hora; si no la dijeron, elige una y díselo).") from None
    if moment <= now:
        raise ToolError(f"{timefmt.human(moment, ctx.cfg.core.tz)} ya pasó (ahora es "
                        f"{timefmt.human(now, ctx.cfg.core.tz)}): revisa el día.")
    return moment


def _portal_answer(ctx: Ctx, copy: dict, topic: str) -> dict:
    sections, now = copy["sections"], ctx.now()
    saved = timefmt.parse(copy.get("saved_at"))
    answer = {"saved_at": timefmt.human(saved, ctx.cfg.core.tz), "period": copy.get("period") or "unknown",
              "source": "Académico ESPOL"}
    if saved is not None and now - saved > PORTAL_OLD:
        answer["old"] = (f"This copy is from {answer['saved_at']}: say so, and offer to update it (refresh: true).")
    if copy.get("errors"):
        answer["not_read"] = copy["errors"]
    history = sections.get("historial") or {}
    subjects = history.get("materias") or []
    by_kind = {kind: [{k: v for k, v in s.items() if k != "status_kind" and v} for s in subjects
                      if s["status_kind"] == kind]
               for kind in ("approved", "credited", "failed", "in_progress", "withdrawn", "other")}
    career = (sections.get("general") or {}).get("datos") or {}
    gpa = {label: value for label, value in career.items() if re.search(r"promedio", label, re.I)}
    if topic == "historial":
        answer["subjects"] = {kind: items for kind, items in by_kind.items() if items}
        answer["counts"] = {kind: len(items) for kind, items in by_kind.items() if items}
        answer["gpa"] = gpa
        if not subjects:
            answer["tables"] = history.get("tablas") or []
        answer["note"] = ("Credited (convalidada, homologada) subjects are not approved ones taken here: name them "
                          "apart. " + GPA_NOTE)
    elif topic == "promedio":
        answer["gpa"] = gpa
        answer["counts"] = {kind: len(items) for kind, items in by_kind.items() if items}
        answer["note"] = GPA_NOTE
    elif topic == "avance":
        credits = sections.get("creditos") or {}
        answer.update({"career": career,
                       "credits": {"facts": credits.get("datos") or {}, "tables": credits.get("tablas") or []},
                       "counts": {kind: len(items) for kind, items in by_kind.items() if items},
                       "in_progress": by_kind["in_progress"]})
        answer["note"] = ("The curriculum (malla) is not read yet. Report only what the portal states about credits, "
                          "requirements and progress (`career`: Avance de la carrera, Créditos por tomar). The portal "
                          "marks the progress with * as referential: the career's coordinator confirms it at the end. "
                          "Never work out the remaining subjects or credits by subtracting the approved ones from a "
                          "total: electives, credited subjects and each degree's requirements change that count.")
    elif topic in PORTAL_PLAIN:
        found = {key: _portal_section(sections[key]) for key in PORTAL_PLAIN[topic] if sections.get(key)}
        answer.update(found)
        if not found:
            answer["note"] = ("This copy does not have it: it was saved before Vinci read that page. Offer to update it "
                              "(refresh: true).")
        elif topic == "registro":
            answer["note"] = ("«disponibles» is what the portal offers to register in the term it names, with each "
                              "subject's paralelos; «registradas» is what they registered, with exams 1, 2 and Mej.")
    elif topic in ("calificaciones", "horario", "examenes"):
        section = _portal_section(sections.get(topic) or {})
        answer.update({"selected": section.pop("selected", {}), **section})
        if not any(section.get(k) for k in ("breakdowns", "classes", "exams", "tables", "tables_by_kind")):
            answer["note"] = "The portal showed nothing for this term: say so."
    else:
        answer.update({"counts": {kind: len(items) for kind, items in by_kind.items() if items}, "gpa": gpa,
                       "sections": {key: _portal_section(s) for key, s in sections.items() if key != "malla"},
                       "subjects": {kind: items for kind, items in by_kind.items() if items},
                       "note": GPA_NOTE})
    return answer


def _portal_section(section: dict) -> dict:
    """A section of the copy, named in English, without what a shorter form already holds (the history's table is
    its subjects, a timetable's half-hour grid its classes, the exam grids their exams) and without empty parts."""
    drop = {"materias"}
    if section.get("classes"):
        drop.add("tablas")
    if any((section.get("exams") or {}).values()):
        drop.add("por_tipo")
    names = {"tablas": "tables", "datos": "facts", "seleccion": "selected", "por_tipo": "tables_by_kind"}
    return {names.get(k, k): v for k, v in section.items() if k not in drop and v}


def _academic_record(ctx: Ctx, args: dict) -> dict:
    topic = args.get("topic") if args.get("topic") in PORTAL_TOPICS else "todo"
    copy = academic_portal.load(ctx.cfg)
    if copy is not None and copy.get("just_saved"):
        academic_portal.mark_used(ctx.cfg, copy)
        return _portal_answer(ctx, copy, topic)
    if copy is not None and not args.get("refresh"):
        return _portal_answer(ctx, copy, topic)
    question = str(args.get("question") or "").strip()
    try:
        sent = portal_login.request(ctx.cfg, _channel(ctx), topic, question, ctx.now())
    except portal_login.LoginError as exc:
        raise ToolError(str(exc)) from None
    where = "their private chat" if _group_chat(ctx) else "this chat"
    return {"connect": "button on its way",
            "mensaje": (f"I am sending the student a «🎓 Conectar Académico» button in {where} (it may take a few "
                        "seconds). Tell them in one or two lines to open it and sign in there with their ESPOL user, "
                        f"password and the code in the picture; it expires in {sent['minutes']} min. Their password "
                        "never goes through the chat. When they finish, their question comes back to you with the "
                        "data saved: answer it then. Do not ask for anything else now.")}


PAGE = ("En WhatsApp: le manda a su chat privado un botón que abre una página, ya con sus datos. «deliverables»: su "
        "panel de entregas (lo pendiente y atrasado en orden de prioridad, lo nuevo del aula y el avance del semestre; "
        "ahí las marca como entregadas). «grades»: «Tus notas», cómo va en cada materia con esquema guardado (lo "
        "asegurado, lo que necesita para aprobar y el detalle por parcial, las mismas cuentas de grade_status). "
        "«album»: su álbum de cartas (las que tiene y las que le faltan; gana sobres al entregar a tiempo y al sacar "
        "8/10 o más en una lección o un examen). "
        "«token»: el formulario para crear un token nuevo del aula, con una imagen con los pasos. «features»: «Todo "
        "lo que hace Vinci», cada función con un ejemplo que se manda con un toque. Una página por "
        "respuesta como máximo. Pedida en un grupo, también va a su chat privado.")
PEOPLE = ("Los profesores y ayudantes de cada materia (nombre, rol «teacher» o «ta», y correo cuando el aula lo "
          "muestra; null si lo esconde) y sus grupos del aula con quién está en cada uno.")
INBOX = ("Lo que le escribieron los profesores y ayudantes por el buzón del aula (mensajes directos o a la clase), lo "
         "más nuevo primero, con sus adjuntos. Los mensajes de compañeros no se guardan.")
CALENDAR = ("Lo que los profesores pusieron en el calendario del aula y no es una tarea (un examen, una clase en "
            "vivo, una tutoría), con hora y lugar, y las revisiones entre pares que le tocan («peer_reviews»).")
DISCUSSIONS = ("Los foros de discusión del aula (no los anuncios): de qué tratan, si vence o está calificado, si ya "
               "participó («participated»: null si no lo he abierto) y cuántas respuestas le dejaron.")
GRADES_FEEDBACK = ("Cada tarea trae «feedback»: los comentarios que dejó el profe en la entrega (y sus adjuntos) y "
                   "la rúbrica calificada por criterio. Sin «feedback», el profe no escribió nada; con "
                   "«feedback_read: false», todavía no lo leí del aula. «curso» trae el promedio (mean), la nota más alta "
                   "(max) y la más baja (min) del curso en esa tarea, en los mismos puntos; sin «curso», el profe no "
                   "lo muestra.")
PAGE_PROPERTIES = {"page": {"type": "string", "enum": ["deliverables", "grades", "album", "token", "features"],
                            "description": "deliverables: su panel de entregas; grades: sus notas en todas las "
                                           "materias; album: su álbum de cartas; token: el formulario del token; "
                                           "features: «Todo lo que hace Vinci», cada función con un ejemplo"}}


def _send_grades(ctx: Ctx, chat: WhatsApp, now: datetime) -> dict:
    found = grades_page.whatsapp_link(ctx.conn, ctx.cfg, now)
    if found is None:
        raise ToolError("La página de notas está apagada en esta instalación.")
    if not found["subjects"]:
        raise ToolError("Ninguna materia tiene su esquema de evaluación guardado: la página saldría vacía. Usa "
                        "grade_status con una materia y, si no tiene esquema, propónselo con propose_grading_scheme.")
    chat.send("📊 Tus notas: lo que llevas en cada materia y lo que te falta para aprobar.",
              link={"text": found["text"], "url": found["url"]})
    without = found["without"]
    return {"enviado": "un botón «📊 Ver mis notas» a su chat privado", "sin_esquema": without,
            "mensaje": "Ya le llegó el botón. Dile en una o dos líneas lo más importante (la materia en riesgo, o "
                       "que va bien) sin repetir las cuentas de cada materia."
                       + (" Las de «sin_esquema» no salen en la página: ofrécele armar su esquema." if without else "")}


PLAN = ("Su camino en la carrera, para planear la matrícula: los créditos que le faltan en cada categoría del flujo "
        "(«categories»: taken, required, missing), sus materias aprobadas con nota y créditos, su promedio y avance del "
        "Académico, y su malla, que llega con el Académico (o la que guardó de una foto): lo que cursa ahora "
        "(«in_course»), lo que ya puede tomar («can_take», primero lo que abre más materias: «unlocks»; «take_with» es un "
        "correquisito del mismo semestre) y lo que todavía no, con lo que le falta («locked»). Sin malla («curriculum»: "
        "null), ofrécele actualizar su Académico, que la trae; solo si no la trae, pídele una foto o el PDF. "
        "Con «simular» ([{subject, grade, credits?}]) estima su promedio general si saca esas notas: dilo como estimado.")
PLAN_PROPERTIES = {"simular": {"type": "array", "items": {"type": "object", "properties": {
    "subject": {"type": "string"}, "grade": {"type": "number", "description": "de 0 a 10"},
    "credits": {"type": "number", "description": "solo si la sabes; si no, la saco de su malla o te la pido"}},
    "required": ["subject", "grade"]}, "description": "notas supuestas, para estimar su promedio"}}
CURRICULUM = ("Solo si el Académico no trajo su malla: guarda la que leíste de una foto o un PDF que te mandó, cada "
              "materia con su código "
              "si lo trae, nombre, créditos, nivel (semestre) y la lista de sus prerrequisitos (código o nombre). "
              "Antes de guardarla, muéstrale en pocas líneas cuántas materias leíste y los prerrequisitos que dudas, y "
              "guárdala solo cuando te diga que está bien. Reemplaza la malla que tenía.")
CURRICULUM_PROPERTIES = {
    "carrera": {"type": "string"},
    "materias": {"type": "array", "items": {"type": "object", "properties": {
        "code": {"type": "string"}, "name": {"type": "string"}, "credits": {"type": "number"},
        "level": {"type": "integer"}, "prerequisites": {"type": "array", "items": {"type": "string"}}},
        "required": ["name"]}},
}


ESPOL_CALENDAR = ("El calendario oficial de ESPOL para grado (de su web, no del aula): feriados, inicio y fin de "
                  "clases, semanas de exámenes, vacaciones entre períodos, registro de materias, cuándo empieza cada "
                  "PAO. Úsalo para «¿hay clases el lunes?», «¿cuándo es feriado?», «¿cuándo empiezan las vacaciones?». "
                  "Sin «buscar», trae lo de los próximos «dias». Di de cuándo es la copia si tiene más de una semana.")
ESPOL_CALENDAR_PROPERTIES = {
    "buscar": {"type": "string", "description": "palabras de la actividad («feriado», «vacaciones», «PAO I»)"},
    "dias": {"type": "integer", "description": "cuántos días hacia adelante, sin buscar (60 si no lo dices)"},
}


def _espol_calendar(ctx: Ctx, args: dict) -> dict:
    copy = espol_calendar.load(ctx.cfg)
    if not copy or not copy.get("entries"):
        raise ToolError("Todavía no pude leer el calendario de ESPOL de su web: dile que lo revise en "
                        f"{espol_calendar.URL}.")
    if words := str(args.get("buscar") or "").strip():
        found = espol_calendar.search(copy, words)
    else:
        today = ctx.now().astimezone(ctx.cfg.core.tz).date()
        found = espol_calendar.between(copy, today, today + timedelta(days=_int(args.get("dias"), "dias", 60, 1, 400)))
    return {"read_at": copy.get("read_at"), "source": copy.get("url"),
            "entries": [{**e, "when": espol_calendar.when(e)} for e in found[:60]]}


def _plan(ctx: Ctx, args: dict) -> dict:
    try:
        if args.get("simular"):
            return plan.simulate(ctx.cfg, list(args["simular"]))
        return plan.progress(ctx.cfg)
    except plan.PlanError as exc:
        raise ToolError(str(exc)) from None


def _save_curriculum(ctx: Ctx, args: dict) -> dict:
    try:
        saved = plan.save_curriculum(ctx.cfg, args.get("carrera") or "", list(args.get("materias") or []))
    except plan.PlanError as exc:
        raise ToolError(str(exc)) from None
    return {"saved": len(saved["subjects"]), "next": "Call plan_carrera to tell them what they can take now."}


STUDY_PAGE = ("Le manda un repaso interactivo: una página que se abre desde un botón en el chat (en un grupo, al grupo). Úsalo "
         "cuando te pide repasar un tema, prepararse para una lección o una explicación larga; una pregunta corta se "
         "contesta en el chat. Tú no escribes HTML: armas de 4 a 8 «blocks», cada uno con su «type» y sus campos, y la "
         "página los dibuja. En los textos: **negrita**, `código` y fórmulas entre $…$ (LaTeX). Tipos:\n"
         "- text {body}: la explicación, en párrafos cortos separados por una línea en blanco.\n"
         "- callout {kind: tip | warning | key, body}: un consejo, un error común o lo que no puede olvidar.\n"
         "- formula {latex, legend: [{symbol, meaning}]}: una fórmula grande con qué significa cada símbolo.\n"
         "- function_plot {curves: [{expr, label}], x: [min, max], y?: [min, max], params: [{name, min, max, value, "
         "label}]}: curvas en x con deslizadores; expr con + - * / ^, sin cos tan exp ln log sqrt abs, pi, e y los "
         "«name» de params; cada multiplicación con * (2*x).\n"
         "- distribution {dist: normal (mu, sigma) | binomial (n, p) | poisson (lambda), query: {kind: less | greater "
         "| between, a, b?}}: la distribución con deslizadores y la probabilidad pintada.\n"
         "- steps {problem, steps: [...], answer}: un ejercicio resuelto que se revela paso a paso.\n"
         "- sequence {actors: [2 a 4 nombres], scenarios: [{name, messages: [{from, to, label, note, fail?}]}]}: "
         "un protocolo o intercambio de mensajes paso a paso (2PC, Raft, TCP, una llamada REST); label corto "
         "(PREPARE, ACK), note explica el paso; from = to es un evento local; fail: true lo pinta en rojo. Varios "
         "escenarios para comparar (todo bien / un nodo falla).\n"
         "- diagram {nodes: [{id, label}], edges: [{from, to, label?}], tour?: [{nodes: [ids], note}]}: una "
         "arquitectura o un flujo de cajas y flechas (cliente → balanceador → réplicas), con un recorrido opcional.\n"
         "- compare {columns: [2 o 3], rows: [{aspect, values: [uno por columna]}]}: una tabla lado a lado.\n"
         "- code {language, code, walkthrough: [{lines: [números desde 1], note}]}: código que se explica línea por "
         "línea (un patrón, un code smell).\n"
         "- flashcards {cards: [{front, back}]}: tarjetas para memorizar definiciones.\n"
         "- classify {options: [...], cases: [{text, answer, explanation}]}: casos que el estudiante clasifica "
         "(¿qué principio SOLID se rompe?, ¿qué patrón es?).\n"
         "- order {items: [en el orden correcto], explanation}: pasos que debe ordenar (yo los mezclo).\n"
         "- quiz {questions: [{question, options, answer, explanation}]}: answer es una de las options, escrita igual.\n"
         "Todo sale del material que leíste (buscar_material, leer_archivo), y sus «cita» van en «sources». Si algo "
         "está mal te digo qué corregir: arréglalo y vuelve a llamarme.")
STUDY_PAGE_BLOCK = {"type": "object", "description": "un bloque; sus campos según «type» (ver la descripción)",
               "properties": {"type": {"type": "string", "enum": list(study_page.BLOCKS)},
                              "title": {"type": "string", "description": "el título de la tarjeta, corto (opcional)"}},
               "required": ["type"], "additionalProperties": True}
STUDY_PAGE_PROPERTIES = {
    "title": {"type": "string", "description": "el tema, corto («Two-phase commit», «Distribución normal»)"},
    "subject": {"type": "string", "description": "la materia"},
    "blocks": {"type": "array", "minItems": study_page.MIN_BLOCKS, "maxItems": study_page.MAX_BLOCKS,
               "items": STUDY_PAGE_BLOCK},
    "sources": {"type": "array", "items": {"type": "string"},
                "description": "las «cita» de las páginas del material de donde sale, copiadas tal cual"},
}
STUDY_PAGE_KINDS = {"text": "explicación", "callout": "", "formula": "fórmulas", "function_plot": "gráficos",
               "distribution": "gráficos", "steps": "ejercicio resuelto", "flashcards": "tarjetas", "quiz": "quiz",
               "sequence": "diagrama paso a paso", "compare": "tabla", "classify": "casos para clasificar",
               "order": "pasos para ordenar", "code": "código explicado", "diagram": "diagrama"}


def _checked_citations(ctx: Ctx, value, wrong: list[str]):
    """`value` with every citation in its texts checked, as crear_resumen does: the page skips the plugin's check."""
    if isinstance(value, str):
        if "📄" not in value:
            return value
        text, changes = citations.check(ctx.conn, ctx.bot, ctx.session, None, value, ctx.now())
        wrong += [c["cita"] for c in changes if not c["cambio"].startswith("enlace")]
        return text
    if isinstance(value, list):
        return [_checked_citations(ctx, v, wrong) for v in value]
    if isinstance(value, dict):
        return {k: _checked_citations(ctx, v, wrong) for k, v in value.items()}
    return value


def _send_study_page(ctx: Ctx, args: dict) -> dict:
    if not ctx.cfg.study_page:
        raise ToolError("Los repasos están apagados en esta instalación: explícaselo en el chat.")
    wrong: list[str] = []
    args = _checked_citations(ctx, args, wrong)
    if wrong:
        raise ToolError("Estas citas no salen de páginas que leíste: " + "; ".join(f"«{c}»" for c in wrong)
                        + ". Léelas con leer_archivo o buscar_material y copia su «cita», o quítalas.")
    try:
        data = study_page.build(args)
        url = study_page.page_url(ctx.cfg, data)
    except study_page.StudyPageError as exc:
        raise ToolError(f"No armé el repaso. Corrige esto y vuelve a llamarme: {exc}.") from None
    group = _group_chat(ctx)
    chat = WhatsApp(group, ctx.cfg.whatsapp_bridge) if group else _whatsapp_chat(ctx)
    result = {"bloques": len(data["blocks"]), "minutos": data["minutes"]}
    if chat is None:
        return {**result, "url": url, "mensaje": "Pon este enlace solo, en una línea aparte, y antes una frase con "
                                                 "lo que trae el repaso."}
    kinds = list(dict.fromkeys(k for b in data["blocks"] if (k := STUDY_PAGE_KINDS[b["type"]])))
    what = ", ".join(kinds[:-1]) + f" y {kinds[-1]}" if len(kinds) > 1 else kinds[0]
    about = f" ({html.escape(data['subject'])})" if data["subject"] else ""
    try:
        chat.send(f"📚 <b>{html.escape(data['title'])}</b>{about}: {what}. Unos {data['minutes']} min.",
                  link={"text": study_page.BUTTON, "url": url})
    except (TelegramError, ConfigError) as exc:
        raise ToolError(f"No pude mandarle el repaso: {exc}") from None
    return {**result, "enviado": f"un botón «{study_page.BUTTON}» " + ("al grupo" if group else "a su chat privado"),
            "mensaje": "Ya le llegó el botón con el repaso. Escribe una o dos líneas: qué trae y por dónde empezar. No "
                       "repitas en el chat lo que dice el repaso."}


def _show_page(ctx: Ctx, args: dict) -> dict:
    return _send_page(ctx, args)  # the page holds their data: from a group too, it goes to their private chat


def _send_page(ctx: Ctx, args: dict) -> dict:
    page = args.get("page")
    if page not in PAGE_PROPERTIES["page"]["enum"]:
        raise ToolError("page es deliverables, grades, album, token o features.")
    chat = _whatsapp_chat(ctx)
    if chat is None:
        raise ToolError("En Telegram el panel está en el botón «📋 Entregas» del menú, y /token abre el formulario.")
    now = ctx.now()
    try:
        if page == "deliverables":
            found = dashboard.whatsapp_link(ctx.conn, ctx.cfg, now)
            if found is None:
                raise ToolError("El panel de entregas está apagado en esta instalación.")
            button, after = found
            chat.send(f"📋 Tus entregas, el semestre y lo nuevo del aula. {after}", link=button)
            return {"enviado": "un botón «📋 Ver mis entregas» a su chat privado",
                    "mensaje": "Ya le llegó el botón. No repitas la lista completa: lo que vence hoy o mañana y lo "
                               "atrasado, en pocas líneas, y que el resto está en el panel."}
        if page == "grades":
            return _send_grades(ctx, chat, now)
        if page == "features":
            url = whats_new.page_url(ctx.cfg, now)
            if not url:
                raise ToolError("La página de funciones está apagada en esta instalación: cuéntaselo tú en el chat.")
            chat.send("✨ Todo lo que hago, con un ejemplo para probar cada cosa.",
                      link={"text": whats_new.BUTTON, "url": url})
            return {"enviado": f"un botón «{whats_new.BUTTON}» a su chat privado",
                    "mensaje": "Ya le llegó el botón. Dile en dos o tres líneas lo principal (avisos y entregas del "
                               "aula, estudiar con su material, su Académico) y que en la página toca un ejemplo para "
                               "probarlo. No hagas la lista completa."}
        if page == "album":
            found = album.whatsapp_link(ctx.conn, ctx.cfg, now)
            if found is None:
                raise ToolError("El álbum está apagado en esta instalación.")
            chat.send(f"🎴 Tu álbum: {found['cards']} de {found['total']} cartas.",
                      link={"text": found["text"], "url": found["url"]})
            return {"enviado": "un botón «🎴 Ver mi álbum» a su chat privado",
                    "mensaje": "Ya le llegó el botón. Dile en una línea cuántas cartas tiene y que gana sobres al "
                               "entregar a tiempo y al sacar 8/10 o más en lecciones y exámenes; sus repetidas las "
                               "cambia con /cambio."}
        form = token_form.open_form(ctx.cfg, now, whatsapp=True)
        chat.send(form["respuesta"], link=form["button"], image=form.get("image"))
    except (TelegramError, ConfigError) as exc:
        raise ToolError(f"No pude mandarle la página: {exc}") from None
    return {"enviado": "la imagen con los pasos y el botón del formulario del token, a su chat privado",
            "mensaje": "Ya le llegó el formulario con los pasos. Dile en una línea que lo siga ahí y que nunca pegue el "
                       "token en el chat."}


def vinci_tools(ctx: Ctx) -> list[Tool]:
    tools = _vinci_tools(ctx)
    if not ctx.cfg.telegram:  # their private chat gathers what is theirs in the groups where Vinci is a member
        from espol_bot import groups, relay
        tools.append(groups.mine_tool(ctx.cfg, lambda: [relay.owner(ctx.cfg)], ctx.now))
    if not ctx.cfg.telegram and not ctx.cfg.friend:
        tools.append(_program_feature_tool(ctx))
    if ctx.cfg.telegram or ctx.cfg.friend:
        return tools
    work = _noting_stale(ctx, _subject_work_tools(ctx))
    names = {t.name for t in work}
    return [t for t in tools if t.name not in TEAM_TOOLS and t.name not in names] + work


PROGRAM_FEATURE = ("Solo para el capitán, en su chat privado: cuando te pide una funcionalidad nueva de Vinci («agreguemos "
                   "que…», «quiero que Vinci haga…»), la programas tú. Empieza en segundo plano: clona el repo, la "
                   "programa, abre el PR, espera sus pruebas y le manda el PR con una encuesta para mergearlo. No la "
                   "uses para preguntas ni para cosas que ya sabes hacer.")


def _program_feature_tool(ctx: Ctx) -> Tool:
    def program_feature(args):
        from espol_bot import dev
        if _channel(ctx).get("tipo") == "group":
            raise ToolError("Eso se pide en el chat privado del capitán, no en un grupo.")
        try:
            return dev.start(ctx.cfg, str(args.get("request") or ""), ctx.now())
        except dev.DevError as exc:
            raise ToolError(str(exc)) from None
    return Tool("program_feature", PROGRAM_FEATURE, program_feature,
                {"request": {"type": "string", "description": "Lo que pidió, con sus palabras y el detalle que dio."}},
                ["request"], read_only=False)


def _vinci_tools(ctx: Ctx) -> list[Tool]:
    def materias_(args):
        subjects = ctx.subjects()
        if not ctx.cfg.telegram:
            return {"materias": [{"codigo": s.code, "nombre": s.name, "estado": s.state} for s in subjects]}
        if not subjects:
            return {"materias": [], "nota": "Todavía no hay bots de materia. Usa proponer_equipo para armarlo."}
        return {"materias": [{"codigo": s.code, "nombre": s.name, "bot": s.display, "usuario": s.handle(),
                              "estado": s.state} for s in subjects]}

    def semana(args):
        days = _int(args.get("dias"), "dias", 7, 1, 31)
        ctx.refresh()
        now = ctx.now()
        tasks = queries.pending(ctx.conn, now, days=days, overdue_days=7)
        notebooks = {}
        for s in ctx.subjects():
            nb = Notebook(ctx.cfg.core, s.code, read_only=True)
            notebooks[s.code] = {"nombre": s.name, "estado": s.state, **nb.overview()}
            nb.close()
        local_midnight = now.astimezone(ctx.cfg.core.tz).replace(hour=0, minute=0, second=0, microsecond=0)
        todos = store.open_todos(ctx.conn, local_midnight + timedelta(days=days))
        entries = priority.ordered(ctx.conn, ctx.subjects(), ctx.cfg.core.tz, now, tasks, todos)
        return {"hoy": timefmt.human(now, ctx.cfg.core.tz), "clases": _upcoming(ctx, days),
                "pendientes": [_deliverable_json(ctx, entry, now) for entry in entries],
                "todos": [_todo_json(ctx, t, now) for t in todos if not t["due_at"]], "cuadernos": notebooks}

    def tareas(args):
        ctx.refresh()
        if args.get("buscar"):
            return _find_tasks(ctx, str(args["buscar"]), _vinci_course_ids(ctx, args.get("materia")))
        pending = queries.pending(ctx.conn, ctx.now(), _vinci_course_ids(ctx, args.get("materia")),
                                  days=_int(args.get("dias"), "dias"))
        return [_local_dates(ctx, t) for t in pending]

    def ver_tarea(args):
        ctx.refresh()
        try:
            task = queries.assignment(ctx.conn, ctx.now(), _int(args.get("tarea_id"), "tarea_id", hi=10**12))
            return _task(ctx, task)
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None

    def send_quiz(args):
        chat = _whatsapp_chat(ctx)
        if chat is None:
            raise ToolError("En Telegram el quiz lo hace el bot de la materia: pásale el pedido con entregar_a_materia.")
        group = _group_chat(ctx)
        if group:
            chat = WhatsApp(group, ctx.cfg.whatsapp_bridge, polls=ctx.cfg.core.data_dir)
        subject = one_subject(args.get("materia") or "")
        course_ids = set(agenda.course_ids_for(ctx.conn, subject))
        items = args.get("questions")
        if not isinstance(items, list) or not items or not all(isinstance(q, dict) for q in items):
            raise ToolError("«questions» debe ser una lista de preguntas (question, options, answer, explanation y "
                            "su fuente: file_id y page, o entry_id).")
        nb = Notebook(ctx.cfg.core, subject.code)
        try:
            questions = []
            for position, item in enumerate(items, 1):
                if item.get("file_id") not in (None, ""):
                    fid = _int(item["file_id"], "file_id", lo=-10**12, hi=10**12)
                    if queries.file_by_id(ctx.conn, fid)["curso_id"] not in course_ids:
                        raise ToolError(f"El archivo de la pregunta {position} no es de {subject.name}.")
                    source = quiz.file_source(ctx.conn, fid, item.get("page"))
                elif item.get("entry_id") not in (None, "") and group:
                    raise ToolError(f"La pregunta {position} cita el cuaderno, que es privado: en un grupo cada "
                                    "pregunta sale del material del curso («file_id» y «page»).")
                elif item.get("entry_id") not in (None, ""):
                    source = quiz.entry_source(nb, item["entry_id"])
                else:
                    raise ToolError(f"La pregunta {position} no dice de dónde sale: «file_id» y «page» del material "
                                    "que leíste, o «entry_id» del cuaderno de la materia.")
                questions.append(quiz.question(item, position, source))
            sent = quiz.send(chat, nb, str(args["topic"]), questions, ctx.now())
            session = _channel(ctx).get("sesion", "")
            if session and not group:  # a group's quiz is everyone's: nothing to take up later
                conversation.start_activity(ctx.conn, session, "quiz", subject.code, sent["topic"],
                                            {"code": subject.code, "quiz_id": sent["quiz"]}, ctx.now())
                conversation.set_focus(ctx.conn, session, subject.code, ctx.now(), "activity")
            return sent
        except (quiz.QuizError, queries.NotFound) as exc:
            raise ToolError(str(exc)) from None
        finally:
            nb.close()

    def prepare_submission(args, document: dict | None = None):
        chat = _whatsapp_chat(ctx)
        if chat is None:
            raise ToolError("En Telegram la entrega la arma el bot de la materia: pásale las fotos con "
                            "entregar_a_materia.")
        assignment_id = _int(args.get("assignment_id"), "assignment_id", hi=10**12)
        row = ctx.conn.execute(f"SELECT a.*, c.name AS course_name, c.course_code, {queries.DONE_SQL} AS done "
                               "FROM assignments a JOIN courses c ON c.id = a.course_id WHERE a.id = ?",
                               (assignment_id,)).fetchone()
        if row is None:
            raise ToolError("No conozco esa tarea: busca su «id» con tareas.")
        subject = materias.for_course(ctx.subjects(), row["course_id"], row["course_code"])
        code = subject.code if subject else materias.base_code(row["course_code"]) or f"C{row['course_id']}"
        name, proposal_id, dest, files, pages, _, card = _submission(ctx, row, code, args.get("files"), document)
        try:
            for f in files[:-1]:
                chat.send_document(f, f.name, "")
            chat.send_document(files[-1], files[-1].name, card,
                               [(messages.submit_button(name), f"v1:u:{proposal_id}:ok"),
                                (messages.SUBMIT_CANCEL_BUTTON, f"v1:u:{proposal_id}:no")])
        except TelegramError as exc:
            store.set_submission_state(ctx.conn, proposal_id, "cancelled", ctx.now())
            raise ToolError(f"No pude mandarle la entrega por WhatsApp: {exc}") from None
        where = "Dile en una línea que lo revise y vote."
        return {"proposal": proposal_id, "assignment": name, "files": [f.name for f in files], "pages": pages,
                "message": "Le mandé a su chat privado de WhatsApp lo que se va a entregar, con una encuesta «Entregar "
                           f"/ Cancelar». Se entrega solo cuando vote Entregar; tú no puedes entregarlo. {where}"}

    def draft_submission(args):
        document = args.get("document")
        if not isinstance(document, dict):
            raise ToolError("«document» es un objeto con «title», «sections» y, si los hay, «members» y «references».")
        return prepare_submission(args, document)

    def join_group(args):
        chat = _whatsapp_chat(ctx)
        if chat is None:
            raise ToolError("Unirse a un grupo del aula va por WhatsApp.")
        course_ids = _vinci_course_ids(ctx, str(args.get("materia") or "").strip() or None)
        if not course_ids:
            raise ToolError("Dime de qué materia es el grupo («materia»).")
        aula = ctx.aula
        try:
            groups = course_groups.open_groups(aula, course_ids)
            if not groups:
                raise ToolError("En esa materia no hay grupos con inscripción abierta: los arma el profesor. Díselo.")
            wanted = str(args.get("grupo") or "").strip()
            if not wanted:
                sets: dict[str, list[str]] = {}
                for g in groups:
                    sets.setdefault(g["set"], []).append(course_groups.describe(g))
                return {"conjuntos": sets, "mensaje": "Estos son los grupos con inscripción abierta (integrantes/cupo). "
                                                      "Pregúntale a cuál lo uno."}
            group = course_groups.choose(groups, wanted, str(args.get("conjunto") or "").strip() or None)
            people = course_groups.members(aula, group["id"])
            current = course_groups.current_in_set(aula, group["set_id"])
        except course_groups.GroupError as exc:
            raise ToolError(str(exc)) from None
        if current and current.get("id") == group["id"]:
            return {"ya_esta": group["name"], "mensaje": "Ya está en ese grupo. Díselo en una línea."}
        if group.get("max") and group["members"] >= group["max"]:
            raise ToolError(f"«{group['name']}» está lleno ({group['members']}/{group['max']}). Díselo.")
        row = ctx.conn.execute("SELECT name FROM courses WHERE id = ?", (group["course_id"],)).fetchone()
        card = messages.join_group_card(group["name"], group["set"], row["name"] if row else "", people,
                                        group.get("max"), current.get("name") if current else None)
        buttons = [(messages.join_group_button(group["name"]), f"v1:j:{group['id']}:ok"),
                   (messages.JOIN_GROUP_CANCEL_BUTTON, f"v1:j:{group['id']}:no")]
        if (here := _group_chat(ctx)) is not None:  # only the one who asked can vote it (amigos.group_vote)
            try:
                WhatsApp(here, ctx.cfg.whatsapp_bridge, polls=ctx.cfg.core.data_dir).send(card, buttons)
            except TelegramError as exc:
                raise ToolError(f"No pude mandar la tarjeta al grupo: {exc}") from None
            where = "salió aquí en el grupo con una encuesta"
        else:
            where, _ = _show_card(ctx, card, buttons)
        return {"grupo": group["name"], "conjunto": group["set"], "integrantes": people,
                "mensaje": f"La tarjeta {where}. Se une solo si vota Unirme; tú no puedes unirlo. Dile en una línea "
                           "que vote."}

    def study_activity(args):
        session = _channel(ctx).get("sesion", "")
        if not session:
            raise ToolError("No sé en qué chat estás: una actividad se abre desde una conversación.")
        action, now = str(args.get("action") or ""), ctx.now()
        try:
            if action == "start":
                kind = str(args.get("kind") or "study")
                subject = one_subject(args["materia"]) if args.get("materia") else None
                data = {k: args[k] for k in ("minutes", "goal", "source") if args.get(k) not in (None, "")}
                if args.get("minutes") not in (None, ""):
                    data["minutes"] = _int(args["minutes"], "minutes", lo=5, hi=240)
                if args.get("tarea_id") not in (None, ""):
                    data["tarea_id"] = _int(args["tarea_id"], "tarea_id", hi=10**12)
                if kind == "jury" and not (data.get("source") or data.get("tarea_id")):
                    raise ToolError("El jurado pregunta sobre algo concreto: pásame «source» (el documento y sus "
                                    "páginas) o «tarea_id» (la tarea con su rúbrica). Si no lo dijo, pregúntale cuál.")
                plan = _study_plan(ctx, subject, data.get("tarea_id"))
                data["steps"] = []
                item = conversation.start_activity(ctx.conn, session, kind, subject.code if subject else None,
                                                   args.get("topic") or "", data, now)
                if subject:
                    conversation.set_focus(ctx.conn, session, subject.code, now, "activity")
                return {"activity": item, "para_planear": plan,
                        "message": "Abierta: desde ahora la ves en el contexto de cada mensaje. "
                                   + (JURY_GUIDE if kind == "jury" else STUDY_GUIDE)}
            item = _open_activity(ctx, session, args.get("activity_id"))
            if action == "progress":
                step = {"at": timefmt.iso(now), "done": " ".join(str(args.get("done") or "").split())[:300]}
                if not step["done"]:
                    raise ToolError("Con «progress» va «done»: qué hicieron en este paso, corto.")
                if args.get("next"):
                    step["next"] = " ".join(str(args["next"]).split())[:200]
                data = {**item["data"], "steps": [*item["data"].get("steps", []), step][-12:]}
                for key in ("practiced", "struggled"):
                    if args.get(key):
                        data[key] = sorted({*data.get(key, []), " ".join(str(args[key]).split())[:120]})
                return {"activity": conversation.update_activity(ctx.conn, item["id"], now, state="active", data=data)}
            if action == "pause":
                return {"activity": conversation.update_activity(ctx.conn, item["id"], now, state="paused"),
                        "message": "En pausa: queda para cuando la pida."}
            if action == "resume":
                item = conversation.update_activity(ctx.conn, item["id"], now, state="active")
                result = {"activity": item}
                if item["kind"] == "quiz":
                    chat = _whatsapp_chat(ctx)
                    if chat is None:
                        raise ToolError("El quiz se retoma en WhatsApp.")
                    sent = quiz.resend(chat, ctx.cfg.core, item["data"]["code"], int(item["data"]["quiz_id"]))
                    result["message"] = (f"Le mandé de nuevo las {sent} pregunta(s) que le faltaban, como encuestas al "
                                         "final de su chat privado. Díselo en una línea, sin repetirlas."
                                         if sent else "Ya respondió todas: el quiz terminó.")
                return result
            if action == "finish":
                data = {**item["data"], "summary": " ".join(str(args.get("done") or "").split())[:500]}
                result = {"activity": conversation.update_activity(ctx.conn, item["id"], now, state="completed",
                                                                   data=data),
                          "practicado": data.get("practiced", []), "le_costo": data.get("struggled", []),
                          "minutos": int((now - timefmt.parse(item["started_at"])).total_seconds() // 60)}
                if args.get("save_weak") and data.get("struggled"):
                    result["guardado_en_cuaderno"] = _save_weak(ctx, item, data["struggled"], now)
                return result
        except (conversation.NoteError, quiz.QuizError) as exc:
            raise ToolError(str(exc)) from None
        raise ToolError("«action» debe ser start, progress, pause, resume o finish.")

    def marcar_entregada(args):
        tid = _int(args.get("tarea_id"), "tarea_id", hi=10**12)
        return _press(ctx, f"v1:s:{tid}:{'no' if args.get('entregada') is False else 'ok'}")

    def set_assignment_delivery(args):
        tid = _int(args.get("tarea_id"), "tarea_id", hi=10**12)
        kind = str(args.get("delivery") or "")
        if kind not in (*queries.DELIVERIES, "auto"):
            raise ToolError(f"«delivery» debe ser uno de: {', '.join(queries.DELIVERIES)} o auto.")
        try:
            queries.assignment(ctx.conn, ctx.now(), tid)
            set_delivery(ctx.conn, tid, None if kind == "auto" else kind, timefmt.iso(ctx.now()))
            task = queries.assignment(ctx.conn, ctx.now(), tid)
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None
        return {"tarea": task["tarea"], "delivery": task["delivery"], "delivery_basis": task["delivery_basis"],
                "entregada": task["entregada"],
                "message": f"Guardado: {queries.DELIVERY_LABEL[task['delivery']]}. Díselo en una línea."}

    def marcar_hecho(args):
        todo_id = _int(args.get("id"), "id", hi=10**12)
        return _press(ctx, f"v1:t:{todo_id}:{'no' if args.get('hecho') is False else 'ok'}")

    def chat_note(args):
        chat = _channel(ctx).get("chat")
        if not chat:
            raise ToolError("No sé en qué chat estás: las notas de un chat se guardan desde esa conversación.")
        try:
            if args.get("action") == "remove":
                if not conversation.remove_note(ctx.conn, chat, _int(args.get("note_id"), "note_id", hi=10**12)):
                    raise ToolError("Este chat no tiene una nota con ese «id».")
                done = "Borrada."
            else:
                note = conversation.add_note(ctx.conn, chat, args.get("text") or "", ctx.now())
                done = f"Guardada como #{note['id']}: desde ahora la ves en cada mensaje de este chat."
        except conversation.NoteError as exc:
            raise ToolError(str(exc)) from None
        return {"chat_notes": conversation.notes(ctx.conn, chat), "message": done}

    def chat_reminder(args):
        where = _channel(ctx)
        chat = str(where.get("chat") or "")
        if not chat.startswith("whatsapp:"):
            raise ToolError("Un recordatorio a una hora se programa desde un chat de WhatsApp; aquí usa add_todo.")
        group = _group_chat(ctx)
        tz, now = ctx.cfg.core.tz, ctx.now()
        try:
            if args.get("action") == "remove":
                if not conversation.remove_reminder(ctx.conn, chat, _int(args.get("reminder_id"), "reminder_id",
                                                                         hi=10**12)):
                    raise ToolError("Este chat no tiene un recordatorio pendiente con ese «id».")
                done = "Borrado."
            else:
                added = conversation.add_reminders(ctx.conn, chat, args.get("text") or "",
                                                   [_reminder_at(ctx, v, now) for v in args.get("at") or []], now)
                done = (f"Programado: sale en {'este grupo' if group else 'su chat'} el "
                        + " y el ".join(timefmt.human(r["remind_at"], tz) for r in added) + ". Díselo así.")
        except conversation.NoteError as exc:
            raise ToolError(str(exc)) from None
        return {"chat_reminders": [{**r, "remind_at": timefmt.human(r["remind_at"], tz)}
                                    for r in conversation.reminders(ctx.conn, chat)], "message": done}

    def anuncios(args):
        ctx.refresh()
        return _announcements(ctx.conn, _vinci_course_ids(ctx, args.get("materia")), _int(args.get("n"), "n", 5, 1, 30),
                              ctx.cfg.core.tz)

    def notas(args):
        ctx.refresh()
        return queries.grades(ctx.conn, _vinci_course_ids(ctx, args.get("materia")))

    def people(args):
        ctx.refresh()
        return queries.people(ctx.conn, _vinci_course_ids(ctx, args.get("materia")))

    def inbox(args):
        ctx.refresh()
        return queries.inbox(ctx.conn, _vinci_course_ids(ctx, args.get("materia")), _int(args.get("n"), "n", 5, 1, 30))

    def calendar(args):
        ctx.refresh()
        return queries.calendar(ctx.conn, ctx.now(), _vinci_course_ids(ctx, args.get("materia")),
                                _int(args.get("dias"), "dias", 30, 1, 120))

    def discussions(args):
        ctx.refresh()
        return queries.discussions(ctx.conn, _vinci_course_ids(ctx, args.get("materia")))

    def archivos(args):
        subject = _vinci_subject(ctx, args.get("materia"))
        book = _books(ctx, [subject])[subject.code] if subject else None
        return _material(ctx, _vinci_course_ids(ctx, args.get("materia")), args.get("nombre"), book)

    def modulos(args):
        if not args.get("materia") and not args.get("nombre"):
            raise ToolError("Dime «materia» (o «nombre» para buscar en los Módulos de todas).")
        return _modules(ctx, _vinci_course_ids(ctx, args.get("materia")), args.get("nombre"))

    def buscar(args):
        subject = _vinci_subject(ctx, args.get("materia"))
        books = _books(ctx, [subject] if subject else ctx.subjects())
        prefer = set().union(*(libros.file_ids(b) for b in books.values()))
        return _search(ctx, args, _vinci_course_ids(ctx, args.get("materia")), prefer, can_fetch=False)

    def leer(args):
        if args.get("enlace_id") not in (None, ""):
            fid = _open_link(ctx, _int(args["enlace_id"], "enlace_id", hi=10**12), bool(args.get("reintentar")))
        elif args.get("archivo_id") not in (None, ""):
            fid = _int(args["archivo_id"], "archivo_id", lo=-10**12, hi=10**12)
        else:
            raise ToolError(READ_WHAT)
        try:
            if not queries.file_by_id(ctx.conn, fid)["descargado"]:
                _fetch(ctx, fid)
            return _read(ctx, fid, args.get("paginas"), can_fetch=False)
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None

    def find_exams(args):
        return _find_exams(ctx, args)

    def open_exam(args):
        return _open_exam(ctx, args, dspace.shelf(ctx.conn, ctx.now()), None)

    def libro(args):
        try:
            subject = materias.resolve(ctx.subjects(), str(args["materia"]))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None
        if str(args.get("titulo") or "").strip():
            libros.set_main(ctx.conn, subject.code, ctx.now(), title=str(args["titulo"]))
        return {"materia": subject.name, **_book_json(ctx, subject, _books(ctx, [subject])[subject.code], own_bot=False)}

    def cuaderno(args):
        try:
            subject = materias.resolve(ctx.subjects(), str(args["materia"]))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None
        nb = Notebook(ctx.cfg.core, subject.code, read_only=True)
        try:
            return _notebook_json(nb, args.get("tipo"), _int(args.get("n"), "n", 20, 1, 100))
        finally:
            nb.close()

    def horario_(args):
        return _schedule_json(ctx)

    def proponer_horario(args):
        classes, errors, warnings = horario.validate(args.get("clases"), ctx.subjects())
        if errors:
            raise ToolError("No puedo proponer ese horario:\n- " + "\n- ".join(errors)
                            + "\nCorrige con lo que ves en la captura (o pregúntale) y vuelve a proponer.")
        now = ctx.now()
        proposal_id = store.new_proposal(ctx.conn, horario.to_json(classes), now)
        card = messages.schedule_card(horario.render(classes, ctx.subjects()), len(classes), warnings)
        shown, verb = _show_card(ctx, card, [("✅ Guardar horario", f"v1:h:{proposal_id}:ok"),
                                             ("✏️ Corregir", f"v1:h:{proposal_id}:no")])
        return {"propuesta": proposal_id, "clases": len(classes), "advertencias": warnings,
                "mensaje": f"El horario extraído, con «Guardar horario» y «Corregir», {shown}. Se guarda solo "
                           f"cuando {verb} Guardar; tú no puedes guardarlo. Dile que lo revise (sobre todo días y "
                           "horas) y, si algo está mal, que te diga qué corregir."}

    def add_todo(args):
        text = " ".join(str(args["text"]).split())
        if not text or len(text) > 300:
            raise ToolError("«text» debe tener entre 1 y 300 caracteres.")
        now = ctx.now()
        due, all_day = _todo_due(ctx, args.get("due"), now)
        subject = str(args.get("subject") or "").strip() or None
        if subject:
            try:
                subject = materias.resolve(ctx.subjects(), subject).name
            except materias.Ambiguous:
                pass  # no bot for it (yet): keep the student's own words
        todo = store.add_todo(ctx.conn, text, subject, due, all_day, now)
        try:
            shown, _ = _show_card(ctx, messages.todo_card(todo, ctx.cfg.core.tz, ctx.cfg.reminder_hours),
                                  [(messages.TODO_DONE_BUTTON, f"v1:t:{todo['id']}:ok")])
        except ToolError:
            store.delete_todo(ctx.conn, todo["id"])
            raise
        return {"todo": _todo_json(ctx, todo, now),
                "message": f"El pendiente anotado, con «✅ Hecho», {shown}. Confírmaselo en una línea (qué y para "
                           "cuándo), sin repetirlo."}

    def one_subject(text) -> materias.Subject:
        try:
            return materias.resolve(ctx.subjects(), str(text))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None

    def grade_status(args):
        ctx.refresh()
        if str(args.get("subject") or "").strip():
            return _grade_status(ctx, one_subject(args["subject"]), args)
        if args.get("what_if") or args.get("target") not in (None, ""):
            raise ToolError("Para suponer notas o apuntar a una nota, dime la materia («subject»).")
        overview = [_grade_status(ctx, s, {}) for s in ctx.subjects()]
        return {"subjects": [{"subject": o["subject"], **({"summary": o["summary"]} if "summary" in o else {"scheme": None})}
                             for o in overview],
                "message": "Muéstrale el «summary» de cada materia tal cual (son cuentas ya hechas). De las que no "
                           "tienen esquema, dile que todavía no sé cómo se evalúan y ofrécele buscarlo."}

    def propose_scheme(args):
        return _propose_scheme(ctx, one_subject(args["subject"]), args, None)

    def record_grade(args):
        return _record_grade(ctx, one_subject(args["subject"]), args)

    def entregar(args):
        try:
            subject = materias.resolve(ctx.subjects(), str(args["materia"]))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None
        if not subject.active:
            raise ToolError(f"{subject.display} está {subject.state}: no puede recibir cosas. "
                            "Díselo al estudiante (si todavía no tiene bot, puede crearlo con proponer_equipo).")
        text = str(args["mensaje"]).strip()
        paths = args.get("adjuntos") or []
        if not isinstance(paths, list) or len(paths) > 10:
            raise ToolError("«adjuntos» debe ser una lista de hasta 10 rutas.")
        files = [_media_file(ctx, str(p)) for p in paths]
        now = ctx.now()
        folder = ctx.cfg.core.data_dir / "entregas" / subject.code
        folder.mkdir(parents=True, exist_ok=True)
        attachments = []
        for source in files:
            dest = folder / f"{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}-{safe_filename(source.name)}"
            shutil.copy2(source, dest)
            attachments.append({"tipo": _kind_of(source), "archivo": str(dest), "nombre": source.name})
        handoff_id, _ = store.queue_handoff(ctx.conn, subject.code, "vinci", text, now, attachments=attachments)
        extra = f" con {len(attachments)} adjunto(s)" if attachments else ""
        return {"entrega": handoff_id, "bot": subject.display, "usuario": subject.handle(),
                "confirmacion": f"Listo: se lo pasé a {subject.display} ({subject.handle()}){extra}. "
                                "Te responde en su chat en un minuto más o menos."}

    def card(text: str, buttons: list[tuple[str, str]]) -> None:
        try:
            Telegram(load_telegram_secrets(), api=ctx.cfg.telegram_api).send(text, buttons)
        except (TelegramError, ConfigError) as exc:
            raise ToolError(f"No pude mostrarle la tarjeta por Telegram: {exc}") from None

    def proponer_equipo(args):
        from espol_bot import equipo
        ctx.refresh()
        team, notes, gone = equipo.sync_team(ctx.cfg, ctx.conn)
        text, buttons = equipo.team_card(team, notes, gone)
        card(text, buttons)
        return {"materias": [{"codigo": s.code, "bot": s.display, "estado": s.state} for s in team],
                "mensaje": "Le mostré su equipo con un botón «➕ Crear» por cada bot que falta. Un bot se crea solo "
                           "cuando pulse ese botón y lo confirme en Telegram; tú no puedes crearlo. Si pregunta, "
                           "explícale los pasos y dile que tú nunca ves el token: se guarda solo y, si llega en un mensaje, se borra."}

    def confirm_card(args, state: str, kind: str, question: str, label: str) -> dict:
        try:
            subject = materias.resolve(ctx.subjects(), str(args["materia"]))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None
        if subject.state != state:
            raise ToolError(f"{subject.display} está «{subject.state}», no «{state}».")
        card(question.format(bot=f"<b>{messages.e(subject.display)}</b>"),
             [(f"{label} {subject.display}", f"v1:{kind}:0:{subject.code}"), ("Cancelar", f"v1:n:0:{subject.code}")])
        return {"bot": subject.display,
                "mensaje": f"Le mostré el botón «{label}». Solo pasa si lo pulsa; tú no puedes hacerlo por tu cuenta."}

    def archivar(args):
        return confirm_card(args, "activa", "x", "🗄️ ¿Archivo {bot}? Deja de mandar briefs y de responder; su "
                            "memoria y su cuaderno quedan guardados y puedes reactivarlo cuando quieras.", "🗄️ Archivar")

    def reactivar(args):
        return confirm_card(args, "archivada", "r", "♻️ ¿Reactivo {bot}? Vuelve a responder y a mandar sus briefs.",
                            "♻️ Reactivar")

    materia = {"materia": {"type": "string", "description": "materia (nombre o código); vacío = todas"}}
    return _noting_stale(ctx, [
        Tool("materias", "Los bots de materia del estudiante: nombre, código, @usuario y estado.", materias_),
        Tool("semana", "Vista general: clases de los próximos días (según el horario); en «pendientes», las entregas "
             "pendientes y atrasadas de todas las materias y lo de su lista con fecha, ya en orden de prioridad "
             "(lo atrasado, lo que vence en 24 h, después lo que más vale en su nota y al final lo que no tiene peso "
             "conocido), cada una con su «grupo» y su «peso»; en «todos», lo de su lista sin fecha; y lo que dice "
             "cada cuaderno (dudas abiertas y temas débiles). "
             "Úsala para «¿qué tengo esta semana?», «¿cómo voy en todo?» y planes de estudio.", semana,
             {"dias": {"type": "integer", "description": "cuántos días hacia adelante (por defecto 7)"}}),
        Tool("tareas", "Entregas pendientes del aula virtual, por fecha. Con «buscar», encuentra la tarea que nombra "
             "entre todas las del semestre.", tareas,
             {**materia, "dias": {"type": "integer", "description": "solo las que vencen en N días"}, "buscar": {"type": "string", "description": "palabras de la tarea que nombra (título, número, tema): la busco entre todas las del semestre, no solo las pendientes"}}),
        Tool("ver_tarea", TASK, ver_tarea, TASK_PROPERTIES, ["tarea_id"]),
        Tool("send_quiz", "En WhatsApp: manda un quiz corto (/quiz) a su chat privado, una encuesta por pregunta; al "
             "votar cada una le digo si acertó y por qué, y al terminar su puntaje con la fuente de cada pregunta (lo "
             "que falló queda como tema débil en el cuaderno de la materia). Pedido en un grupo, las encuestas van a "
             "ese grupo: vota quien quiera, y cuando todos responden, o a los 15 minutos, mando ahí los resultados "
             "de todos. Cada pregunta sale "
             "del material que leíste (file_id y page) o, en su chat privado, de una entrada del cuaderno "
             "(entry_id); la cita la pongo yo. En Telegram, el quiz lo hace el bot de la materia.", send_quiz,
             {"materia": {"type": "string"}, "topic": {"type": "string", "description": "el tema, corto"},
              "questions": QUIZ_QUESTIONS}, ["materia", "topic", "questions"], read_only=False),
        Tool("join_group", "Une al estudiante a un grupo de una materia en el aula (un equipo de proyecto, «Semana 7 "
             "6»), cuando el profesor abrió la inscripción: le manda a su chat privado el grupo, quién está y una "
             "encuesta «Unirme / Cancelar»; se une solo si vota Unirme. Sin «grupo», lista los grupos abiertos con "
             "su cupo.", join_group,
             {"materia": {"type": "string", "description": "nombre o código de la materia"},
              "grupo": {"type": "string", "description": "el número («6») o el nombre del grupo"},
              "conjunto": {"type": "string", "description": "el conjunto de grupos, si lo nombró («Semana 7», "
                                                            "«Proyectos»)"}},
             ["materia"], read_only=False),
        Tool("prepare_submission", "En WhatsApp: prepara una entrega en el aula, con el PDF que armas de las fotos de "
             "una actividad hecha a mano (una página por foto, en su orden) o con los archivos que te mandó tal cual "
             "(PDF, Word, Excel, ZIP, código…), y se la manda a su chat privado con una encuesta «Entregar / "
             "Cancelar». Se sube al aula solo si vota Entregar. En Telegram, pásale las fotos al bot de la materia.",
             prepare_submission,
             {"assignment_id": {"type": "integer", "description": "el «id» de la tarea en tareas"},
              "files": {"type": "array", "items": {"type": "string"},
                        "description": "las rutas de las fotos, en el orden de las páginas, o las de sus archivos "
                                       "(saved at: …)"}},
             ["assignment_id", "files"], read_only=False),
        Tool("draft_submission", DRAFT_SUBMISSION, draft_submission, DRAFT_PROPERTIES, ["assignment_id", "document"],
             read_only=False),
        Tool("study_activity", STUDY_ACTIVITY, study_activity, STUDY_PROPERTIES, ["action"], read_only=False),
        Tool("marcar_entregada", MARK_SUBMITTED, marcar_entregada,
             {**TASK_PROPERTIES, "entregada": {"type": "boolean", "description": "false: vuelve a sus pendientes"}},
             ["tarea_id"], read_only=False),
        Tool("set_assignment_delivery", SET_DELIVERY, set_assignment_delivery,
             {**TASK_PROPERTIES, "delivery": {"type": "string", "enum": [*queries.DELIVERIES, "auto"]}},
             ["tarea_id", "delivery"], read_only=False),
        Tool("marcar_hecho", MARK_DONE, marcar_hecho,
             {"id": {"type": "integer"}, "hecho": {"type": "boolean", "description": "false: lo reabre"}}, ["id"],
             read_only=False),
        Tool("chat_note", CHAT_NOTE, chat_note,
             {"action": {"type": "string", "enum": ["add", "remove"], "description": "por defecto add"},
              "text": {"type": "string", "description": "la nota, corta (add)"},
              "note_id": {"type": "integer", "description": "el «id» de la nota (remove)"}}, read_only=False),
        Tool("chat_reminder", CHAT_REMINDER, chat_reminder,
             {"action": {"type": "string", "enum": ["add", "remove"], "description": "por defecto add"},
              "text": {"type": "string", "description": "el aviso, corto (add)"},
              "at": {"type": "array", "items": {"type": "string"},
                     "description": "cuándo sale cada uno: AAAA-MM-DD HH:MM, hora de Ecuador (add)"},
              "reminder_id": {"type": "integer", "description": "el «id» del recordatorio (remove)"}}, read_only=False),
        Tool("anuncios", "Anuncios recientes de los profesores, con los archivos y enlaces que traen (un Google Doc, "
             "un SharePoint): léelos con leer_archivo. «fechas_del_texto» da el día de la semana de "
             "cada fecha que nombra: usa ese día, nunca lo calcules tú.", anuncios,
             {**materia, "n": {"type": "integer", "description": "cuántos (por defecto 5)"}}),
        Tool("notas", "Notas publicadas por materia. " + GRADES_FEEDBACK, notas, dict(materia)),
        Tool("people", PEOPLE, people, dict(materia)),
        Tool("inbox", INBOX, inbox, {**materia, "n": {"type": "integer", "description": "cuántos (por defecto 5)"}}),
        Tool("calendar", CALENDAR, calendar,
             {**materia, "dias": {"type": "integer", "description": "los próximos N días (por defecto 30)"}}),
        Tool("discussions", DISCUSSIONS, discussions, dict(materia)),
        Tool("grade_status", "La calculadora de notas: aplica el esquema de evaluación guardado de una materia (sus "
             "pesos de este semestre) a sus notas del aula y a las que te dijo, y dice cómo va y qué promedio necesita "
             "en lo que falta para aprobar. Sin «subject», todas. Las cuentas vienen hechas en «summary».", grade_status,
             {"subject": {"type": "string", "description": "materia (nombre o código); vacío = todas"},
              **STATUS_PROPERTIES}),
        Tool("propose_grading_scheme", "Le muestra en una tarjeta cómo se evalúa una materia este semestre (del sílabo, "
             "las políticas del curso, un anuncio o lo que te dijo), con «✅ Guardar esquema» y «✏️ Corregir». Solo se "
             "guarda si pulsa Guardar. Úsala también para corregirlo: manda el esquema completo otra vez.",
             propose_scheme, {"subject": {"type": "string"}, **SCHEME_PROPERTIES}, ["subject", "periods", "sources"],
             read_only=False),
        Tool("record_grade", "Anota una nota que te dijo y que no está en el aula (una lección en papel), en su parte "
             "del esquema; devuelve cómo va con ella.", record_grade,
             {"subject": {"type": "string"}, **GRADE_PROPERTIES}, ["subject", "period", "component", "label"],
             read_only=False),
        Tool("archivos", "Catálogo del material de las materias: cada documento (PDF, PPTX, DOCX, páginas) con su "
             "ID, módulo, sección, carpeta, de dónde salió y su estado (leído, sin bajar, escaneado…), y los enlaces "
             "de fuera (Google Docs, Drive, SharePoint, Dropbox, videos) con su «enlace_id». Con «materia», también su "
             "libro principal.", archivos,
             {**materia, "nombre": {"type": "string", "description": "parte del nombre, módulo, sección o carpeta"}}),
        Tool("modulos", MODULES, modulos, {**materia, "nombre": MODULE_NAME}),
        Tool("buscar_material", "Busca en el texto del material ya leído; devuelve archivo, página, fragmento y la "
             "«cita» lista para copiar, con el libro principal primero. Mucho material está en inglés: pasa también "
             "«traduccion». Si la pregunta es sobre una tarea, pasa «tarea_id»: sus anexos van primero, marcados.",
             buscar, {"pregunta": {"type": "string"},
                      "traduccion": {"type": "string", "description": "la misma pregunta en inglés"},
                      **materia, "n": {"type": "integer"}, "tarea_id": {"type": "integer", "description": "si la pregunta es sobre una tarea: su «id»; busco primero en sus anexos"}}, ["pregunta"]),
        Tool("leer_archivo", "Lee el texto de un archivo del material por páginas, cada una con su «cita»; con "
             "«enlace_id», el de un enlace de fuera (un Google Doc, un Drive, un SharePoint): lo abre sin la cuenta del "
             "estudiante y lo lee como un PDF del aula, o dice por qué no se abre.", leer, READ_PROPERTIES),
        Tool("find_past_exams", EXAM_SEARCH, find_exams, EXAM_SEARCH_PROPERTIES, ["names"]),
        Tool("open_past_exam", EXAM_OPEN, open_exam, EXAM_OPEN_PROPERTIES, ["exam_id"], read_only=False),
        Tool("libro_principal", "El libro principal de una materia (la bibliografía BÁSICA del sílabo): cuál es y "
             "si hay PDF. Si el estudiante te dice cuál es («el libro de Estadística es Zurita»), pásalo en «titulo» "
             "y queda guardado para su bot.", libro,
             {"materia": {"type": "string"}, "titulo": {"type": "string", "description": "lo que dijo el estudiante"}},
             ["materia"], read_only=False),
        Tool("cuaderno", "Lee (solo lectura) el cuaderno de un bot de materia: clases, apuntes, dudas, temas "
             "débiles y adjuntos.", cuaderno,
             {"materia": {"type": "string"}, "tipo": {"type": "string", "enum": list(KINDS)},
              "n": {"type": "integer", "description": "cuántas entradas (por defecto 20)"}}, ["materia"]),
        Tool("horario", "El horario de clases guardado.", horario_),
        Tool("proponer_horario", "Muestra al estudiante, en una tarjeta con botones, el horario que extrajiste de "
             "su captura. Solo se guarda si el estudiante pulsa «Guardar horario». Una entrada por bloque de clase.",
             proponer_horario,
             {"clases": {"type": "array", "items": {
                 "type": "object",
                 "properties": {"materia": {"type": "string", "description": "código, ej. CCPG1055"},
                                "dia": {"type": "string", "description": "lunes … sábado"},
                                "inicio": {"type": "string", "description": "HH:MM (24 h)"},
                                "fin": {"type": "string", "description": "HH:MM (24 h)"},
                                "aula": {"type": "string"}, "paralelo": {"type": "string"}},
                 "required": ["materia", "dia", "inicio", "fin"]}}},
             ["clases"], read_only=False),
        Tool("add_todo", "Anota un pendiente personal en su lista («anota: …», «recuérdame …»): lecturas, trámites, "
             "lo que el profe dijo en clase y no subió. Le muestra una tarjeta con el botón «✅ Hecho»; se lo "
             "recuerdo 24 h y 3 h antes y sale en el resumen de las 7:00 y en semana hasta que lo marque. Un aviso a una "
             "hora exacta («avísame a las 6», «cada hora») es chat_reminder.", add_todo,
             {"text": {"type": "string", "description": "qué hacer, corto y en sus palabras (sin la fecha)"},
              "subject": {"type": "string", "description": "la materia, si la dijo"},
              "due": {"type": "string", "description": "para cuándo, si lo dijo: AAAA-MM-DD, o AAAA-MM-DD HH:MM si "
                                                       "dijo la hora (calcula «el viernes» desde hoy)"}},
             ["text"], read_only=False),
        Tool("entregar_a_materia", "Pasa algo (texto, y fotos/PDF/audios que el estudiante te mandó) al bot de "
             "una materia, que le responde en su propio chat. Úsala solo si sabes con certeza de qué materia es; "
             "si no, pregúntale.", entregar,
             {"materia": {"type": "string", "description": "nombre o código de la materia"},
              "mensaje": {"type": "string", "description": "qué le pasas: sus palabras y qué contienen los adjuntos"},
              "adjuntos": {"type": "array", "items": {"type": "string"},
                           "description": "rutas de los archivos que te mandó por Telegram"}},
             ["materia", "mensaje"], read_only=False),
        Tool("proponer_equipo", "Arma o revisa su equipo de bots de materia: lee las materias del aula virtual y le "
             "muestra una tarjeta con un botón «➕ Crear» por cada bot que falta. El bot se crea cuando lo pulsa y lo "
             "confirma en Telegram; el token nunca llega a ti.", proponer_equipo, read_only=False),
        Tool("archivar_materia", "Fin de semestre: le muestra un botón para archivar el bot de una materia (deja de "
             "responder y de mandar briefs; conserva memoria y cuaderno). Solo se archiva si lo pulsa.", archivar,
             {"materia": {"type": "string"}}, ["materia"], read_only=False),
        Tool("reactivar_materia", "Le muestra un botón para reactivar el bot archivado de una materia.", reactivar,
             {"materia": {"type": "string"}}, ["materia"], read_only=False),
        _slides_tool(ctx),
        _summary_tool(ctx),
        Tool("academic_record", PORTAL, lambda args: _academic_record(ctx, args), PORTAL_PROPERTIES, ["topic", "question"],
             read_only=False),
        Tool("plan_carrera", PLAN, lambda args: _plan(ctx, args), PLAN_PROPERTIES),
        Tool("calendario_espol", ESPOL_CALENDAR, lambda args: _espol_calendar(ctx, args), ESPOL_CALENDAR_PROPERTIES),
        Tool("guardar_malla", CURRICULUM, lambda args: _save_curriculum(ctx, args), CURRICULUM_PROPERTIES,
             ["materias"], read_only=False),
        Tool("show_page", PAGE, lambda args: _show_page(ctx, args), PAGE_PROPERTIES, ["page"], read_only=False),
        Tool("send_study_page", STUDY_PAGE, lambda args: _send_study_page(ctx, args), STUDY_PAGE_PROPERTIES,
             ["title", "blocks"], read_only=False),
    ])


RECENT_CLASS = timedelta(hours=1)  # a photo or a voice note this long after a class still belongs to it
TEAM_TOOLS = ("entregar_a_materia", "proponer_equipo", "archivar_materia", "reactivar_materia")
FOCUS_TOOLS = ("anotar", "guardar_adjunto", "agregar_material")
SUBJECT_WORK = ("cuaderno", "anotar", "resolver", "guardar_adjunto", "class_notes", "bajar_archivo",
                "agregar_material")
MATERIA_ARG = {"type": "string", "description": "la materia (nombre o código); vacía: la de la clase en curso o "
                                                "recién terminada, según su horario"}


def _class_subject(ctx: Ctx) -> materias.Subject | None:
    """The subject in class now, or whose class ended less than RECENT_CLASS ago (horario.toml)."""
    now, tz = ctx.now(), ctx.cfg.core.tz
    try:
        classes = horario.load(ctx.cfg.core)
    except ConfigError:
        return None
    found = None
    for start, clase in horario.occurrences(classes, now - timedelta(hours=8), now + timedelta(seconds=1), tz,
                                            resume=ctx.cfg.classes_resume):
        if start <= now <= clase.ends_on(start.astimezone(tz).date(), tz) + RECENT_CLASS:
            found = clase  # the latest class wins
    return materias.by_code(ctx.subjects(), materias.base_code(found.materia) or found.materia) if found else None


def _work_subject(ctx: Ctx, materia) -> materias.Subject:
    """The subject named; else the one this chat is about (conversation.focus); else the one in class. When the chat
    is about one subject and the class is another, it asks."""
    if materia:
        try:
            return materias.resolve(ctx.subjects(), str(materia))
        except materias.Ambiguous as exc:
            raise ToolError(str(exc)) from None
    current = conversation.focus(ctx.conn, _channel(ctx).get("sesion", ""), ctx.now())
    talked = materias.by_code(ctx.subjects(), current["subject"]) if current else None
    in_class = _class_subject(ctx)
    if talked and in_class and talked.code != in_class.code:
        raise ToolError(f"No sé si es de {talked.name} (de la que venían hablando) o de {in_class.name} (su clase de "
                        "ahora). Pregúntale en una línea cuál y vuelve a llamarme con «materia».")
    subject = talked or in_class
    if subject is None:
        names = ", ".join(s.name for s in ctx.subjects())
        raise ToolError(f"No sé de qué materia es: no nombró una en este chat, no está en clase ni salió de una hace "
                        f"poco. Pregúntale en una línea cuál es ({names}) y vuelve a llamarme con «materia».")
    return subject


def _subject_work_tools(ctx: Ctx) -> list[Tool]:
    """Without Telegram, Vinci does what a subject bot did: each tool runs the subject bot's own over the subject
    that «materia» names, or the one in class."""
    def run(name: str):
        def handler(args):
            subject = _work_subject(ctx, args.get("materia"))
            if args.get("materia") and name in FOCUS_TOOLS:  # what he saves where he said keeps the chat on it
                conversation.set_focus(ctx.conn, _channel(ctx).get("sesion", ""), subject.code, ctx.now(), "tool")
            sub = Ctx(ctx.cfg, ctx.hermes_home, subject.code)
            try:
                tool = next(t for t in subject_tools(sub) if t.name == name)
                result = tool.handler({k: v for k, v in args.items() if k != "materia"})
            finally:
                if sub._aula is not None:
                    sub._aula.close()
            return {"materia": subject.name, **result} if isinstance(result, dict) else result
        return handler

    tools = []
    for tool in subject_tools(ctx):
        if tool.name not in SUBJECT_WORK:
            continue
        what = tool.description.replace("tu cuaderno", "el cuaderno de la materia").replace("tu materia", "la materia")
        tools.append(Tool(tool.name, what, run(tool.name), {"materia": MATERIA_ARG, **tool.properties},
                          list(tool.required), tool.read_only))
    return tools


def friend_tools(ctx: Ctx) -> list[Tool]:
    return [t for t in vinci_tools(ctx) if t.name in FRIEND_TOOLS]


# -- subject bot -----------------------------------------------------------------------------


def subject_tools(ctx: Ctx) -> list[Tool]:
    def course_ids() -> list[int]:
        ids = agenda.course_ids_for(ctx.conn, ctx.subject())
        if not ids:
            raise ToolError(f"No encuentro {ctx.code} entre las materias del aula virtual.")
        return ids

    def own_file(file_id) -> int:
        fid = _int(file_id, "archivo_id", lo=-10**12, hi=10**12)  # below zero: material added by hand
        try:
            info = queries.file_by_id(ctx.conn, fid)
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None
        if info["curso_id"] not in course_ids():
            raise ToolError("Ese archivo es de otra materia; solo puedes usar el material de la tuya.")
        return fid

    def own_link(link_id) -> int:
        lid = _int(link_id, "enlace_id", hi=10**12)
        row = ctx.conn.execute("SELECT course_id FROM links WHERE id = ?", (lid,)).fetchone()
        if row is None:
            raise ToolError(f"No conozco el enlace {lid}; mira «enlaces» en archivos.")
        if row["course_id"] not in course_ids():
            raise ToolError("Ese enlace es de otra materia; solo puedes usar el material de la tuya.")
        return lid

    def book() -> dict:
        return libros.main_book(ctx.conn, ctx.cfg.core, ctx.subject(), course_ids())

    def file_result(fid: int) -> dict:
        info = queries.file_by_id(ctx.conn, fid)
        result = {"archivo_id": fid, "archivo": info["archivo"], "estado": queries.file_state(info, ctx.cfg.core.max_file_mb),
                  "paginas": info["paginas"], "idioma": info["idioma"], "url": info["url"]}
        if info["ocr"] and info["ocr"]["read"]:
            result["ocr"] = {k: v for k, v in info["ocr"].items() if v}
        if info["indexado"] == "escaneado":
            result["aviso"] = _scan_notice(ctx, info["ocr"], can_fetch=True)
        return {k: v for k, v in result.items() if v is not None}

    def resumen(args):
        ctx.refresh()
        s, cids, now = ctx.subject(), course_ids(), ctx.now()
        nb = Notebook(ctx.cfg.core, s.code)
        try:
            notebook = {"resumen": nb.overview(), "ultimas": nb.entries(limit=5)}
        finally:
            nb.close()
        main = book()
        return {"materia": s.name, "codigo": s.code, "bot": s.display, "proximas_clases": _upcoming(ctx, 7, s.code),
                "pendientes": queries.pending(ctx.conn, now, cids, days=14),
                "anuncios": _announcements(ctx.conn, cids, 3, ctx.cfg.core.tz), "cuaderno": notebook,
                "libro_principal": {"titulo": main["titulo"], "archivos": [
                    {k: f[k] for k in ("archivo_id", "archivo", "estado")} for f in main["archivos"]]}}

    def tareas(args):
        ctx.refresh()
        if args.get("buscar"):
            return _find_tasks(ctx, str(args["buscar"]), course_ids())
        pending = queries.pending(ctx.conn, ctx.now(), course_ids(), days=_int(args.get("dias"), "dias"))
        return [_local_dates(ctx, t) for t in pending]

    def ver_tarea(args):
        ctx.refresh()
        try:
            task = queries.assignment(ctx.conn, ctx.now(), _int(args.get("tarea_id"), "tarea_id", hi=10**12),
                                      course_ids())
            return _task(ctx, task)
        except queries.NotFound as exc:
            raise ToolError(str(exc)) from None

    def anuncios(args):
        ctx.refresh()
        return _announcements(ctx.conn, course_ids(), _int(args.get("n"), "n", 5, 1, 30), ctx.cfg.core.tz)

    def notas(args):
        ctx.refresh()
        return queries.grades(ctx.conn, course_ids())

    def people(args):
        ctx.refresh()
        return queries.people(ctx.conn, course_ids())

    def inbox(args):
        ctx.refresh()
        return queries.inbox(ctx.conn, course_ids(), _int(args.get("n"), "n", 5, 1, 30))

    def calendar(args):
        ctx.refresh()
        return queries.calendar(ctx.conn, ctx.now(), course_ids(), _int(args.get("dias"), "dias", 30, 1, 120))

    def discussions(args):
        ctx.refresh()
        return queries.discussions(ctx.conn, course_ids())

    def archivos(args):
        return _material(ctx, course_ids(), args.get("nombre"), book())

    def modulos(args):
        return _modules(ctx, course_ids(), args.get("nombre"))

    def buscar(args):
        return _search(ctx, args, course_ids(), libros.file_ids(book()), can_fetch=True)

    def leer(args):
        if args.get("enlace_id") not in (None, ""):
            fid = _open_link(ctx, own_link(args["enlace_id"]), bool(args.get("reintentar")))
        elif args.get("archivo_id") not in (None, ""):
            fid = own_file(args["archivo_id"])
        else:
            raise ToolError(READ_WHAT)
        return _read(ctx, fid, args.get("paginas"), can_fetch=True)

    def bajar(args):
        if args.get("enlace_id") not in (None, ""):
            return file_result(_open_link(ctx, own_link(args["enlace_id"]), bool(args.get("reintentar"))))
        if args.get("archivo_id") in (None, ""):
            raise ToolError("Dime «archivo_id» (un documento de archivos) o «enlace_id» (uno de sus enlaces).")
        fid = own_file(args["archivo_id"])
        _fetch(ctx, fid)
        return file_result(fid)

    def libro(args):
        s = ctx.subject()
        title = str(args.get("titulo") or "").strip()
        if title or args.get("archivo_id") not in (None, ""):
            fid = own_file(args["archivo_id"]) if args.get("archivo_id") not in (None, "") else None
            libros.set_main(ctx.conn, s.code, ctx.now(), title=title or None, file_id=fid)
        return _book_json(ctx, s, book(), own_bot=True)

    def agregar(args):
        source = _document(ctx, str(args["ruta"]))
        if source.suffix.lower() not in libros.BOOK_TYPES:
            raise ToolError("Solo agrego al material documentos PDF, DOCX o PPTX; una foto o un audio va al cuaderno "
                            "con guardar_adjunto.")
        fid = libros.add_sent(ctx.conn, ctx.cfg.core, ctx.subject(), course_ids(), source, ctx.now(),
                              main=bool(args.get("libro_principal")))
        _read_now(ctx, fid)
        return {**file_result(fid), "libro_principal": bool(args.get("libro_principal"))}

    def find_exams(args):
        return _find_exams(ctx, args)

    def open_exam(args):
        ids = course_ids()
        return _open_exam(ctx, args, ids[0], ids)

    def horario_(args):
        return _schedule_json(ctx, ctx.code)

    def grade_status(args):
        ctx.refresh()
        return _grade_status(ctx, ctx.subject(), args)

    def propose_scheme(args):
        return _propose_scheme(ctx, ctx.subject(), args, ctx.subject().code)

    def record_grade(args):
        return _record_grade(ctx, ctx.subject(), args)

    def notebook() -> Notebook:
        return Notebook(ctx.cfg.core, ctx.subject().code)

    def class_notes(args):
        from espol_bot import notes
        return notes.for_subject(ctx.conn, ctx.cfg, ctx.subject().code, ctx.now(), _int(args.get("n"), "n", 3, 1, 5))

    def cuaderno(args):
        nb = notebook()
        try:
            return _notebook_json(nb, args.get("tipo"), _int(args.get("n"), "n", 20, 1, 100), bool(args.get("abiertas")))
        finally:
            nb.close()

    def anotar(args):
        kind = str(args["tipo"])
        if kind not in NOTE_KINDS:
            raise ToolError(f"«tipo» debe ser uno de: {', '.join(NOTE_KINDS)} (para archivos usa guardar_adjunto).")
        nb = notebook()
        try:
            return nb.add(kind, str(args["texto"]), ctx.now(), class_date=args.get("fecha_clase") or None)
        except NotebookError as exc:
            raise ToolError(str(exc)) from None
        finally:
            nb.close()

    def resolver(args):
        nb = notebook()
        try:
            return nb.resolve(_int(args["entrada_id"], "entrada_id", hi=10**9), ctx.now())
        except NotebookError as exc:
            raise ToolError(str(exc)) from None
        finally:
            nb.close()

    def guardar_adjunto(args):
        kind = str(args["tipo"])
        if kind not in FILE_KINDS:
            raise ToolError(f"«tipo» debe ser uno de: {', '.join(FILE_KINDS)}.")
        if args.get("ruta"):
            source = _media_file(ctx, str(args["ruta"]))
        elif kind == "audio":
            source = _newest_audio(ctx)
        else:
            raise ToolError("Dime la ruta del archivo (aparece como «Image attached at: …» o «saved at: …»).")
        nb = notebook()
        try:
            entry = nb.add(kind, str(args["resumen"]), ctx.now(), class_date=args.get("fecha_clase") or None,
                           transcript=args.get("transcripcion"), source_file=source)
        except NotebookError as exc:
            raise ToolError(str(exc)) from None
        finally:
            nb.close()
        if source is None:
            entry["aviso"] = "No encontré el audio en tu caché; guardé solo la transcripción y el resumen."
        return entry

    def send_quiz(args):
        items = args.get("questions")
        if not isinstance(items, list) or not items or not all(isinstance(q, dict) for q in items):
            raise ToolError("«questions» debe ser una lista de preguntas (question, options, answer, explanation y "
                            "su fuente: file_id y page, o entry_id).")
        nb = notebook()
        try:
            questions = []
            for position, item in enumerate(items, 1):
                if item.get("file_id") not in (None, ""):
                    source = quiz.file_source(ctx.conn, own_file(item["file_id"]), item.get("page"))
                elif item.get("entry_id") not in (None, ""):
                    source = quiz.entry_source(nb, item["entry_id"])
                else:
                    raise ToolError(f"La pregunta {position} no dice de dónde sale: «file_id» y «page» (tu material) "
                                    "o «entry_id» (lo que te mandó, guardado en tu cuaderno).")
                questions.append(quiz.question(item, position, source))
            try:
                telegram = Telegram(load_telegram_secrets(ctx.code), api=ctx.cfg.telegram_api)
            except ConfigError as exc:
                raise ToolError(f"No puedo mandar el quiz por Telegram: {exc}") from None
            return quiz.send(telegram, nb, str(args["topic"]), questions, ctx.now())
        except quiz.QuizError as exc:
            raise ToolError(str(exc)) from None
        finally:
            nb.close()

    def prepare_submission(args):
        assignment_id = _int(args["assignment_id"], "assignment_id", hi=10**12)
        row = ctx.conn.execute(f"SELECT a.*, c.name AS course_name, {queries.DONE_SQL} AS done FROM assignments a "
                               "JOIN courses c ON c.id = a.course_id WHERE a.id = ?", (assignment_id,)).fetchone()
        if row is None or row["course_id"] not in course_ids():
            raise ToolError("Esa tarea no es de tu materia: busca su «id» con tareas.")
        subject = ctx.subject()
        name, proposal_id, dest, files, pages, thumb, card = _submission(ctx, row, subject.code, args.get("files"))
        try:
            telegram = Telegram(load_telegram_secrets(subject.code), api=ctx.cfg.telegram_api)
            for f in files[:-1]:
                telegram.send_document(f, f.name, "")
            telegram.send_document(files[-1], files[-1].name, card,
                                   [(messages.submit_button(name), f"v1:u:{proposal_id}:ok"),
                                    (messages.SUBMIT_CANCEL_BUTTON, f"v1:u:{proposal_id}:no")], thumbnail=thumb)
        except (TelegramError, ConfigError) as exc:
            store.set_submission_state(ctx.conn, proposal_id, "cancelled", ctx.now())
            raise ToolError(f"No pude mandarle la entrega por Telegram: {exc}") from None
        return {"proposal": proposal_id, "assignment": name, "files": [f.name for f in files], "pages": pages,
                "message": f"Le mandé lo que se va a entregar con «{messages.submit_button(name)}» y "
                           f"«{messages.SUBMIT_CANCEL_BUTTON}». Se entrega solo cuando pulse Entregar; tú no puedes "
                           "entregarlo. Dile en una línea que lo revise y lo entregue con el botón."}

    return _noting_stale(ctx, [
        Tool("resumen", "Tu materia de un vistazo: próximas clases, pendientes, anuncios y tu cuaderno.", resumen),
        Tool("tareas", "Entregas pendientes de tu materia. Con «buscar», encuentra la tarea que nombra entre todas "
             "las del semestre.", tareas,
             {"dias": {"type": "integer", "description": "solo las que vencen en N días"}, "buscar": {"type": "string", "description": "palabras de la tarea que nombra (título, número, tema): la busco entre todas las del semestre, no solo las pendientes"}}),
        Tool("ver_tarea", TASK, ver_tarea, TASK_PROPERTIES, ["tarea_id"]),
        Tool("anuncios", "Anuncios recientes de tu materia, con los archivos y enlaces que traen (un Google Doc, un "
             "SharePoint): léelos con leer_archivo. «fechas_del_texto» da el día de la semana de "
             "cada fecha que nombra: usa ese día, nunca lo calcules tú.", anuncios, {"n": {"type": "integer"}}),
        Tool("notas", "Notas publicadas de tu materia. " + GRADES_FEEDBACK, notas),
        Tool("people", PEOPLE, people),
        Tool("inbox", INBOX, inbox, {"n": {"type": "integer", "description": "cuántos (por defecto 5)"}}),
        Tool("calendar", CALENDAR, calendar, {"dias": {"type": "integer", "description": "los próximos N días"}}),
        Tool("discussions", DISCUSSIONS, discussions),
        Tool("grade_status", "La calculadora de notas de tu materia: aplica su esquema de evaluación guardado (los "
             "pesos de este semestre) a sus notas del aula y a las que te dijo, y dice cómo va y qué promedio necesita "
             "en lo que falta para aprobar. Las cuentas vienen hechas en «summary».", grade_status, STATUS_PROPERTIES),
        Tool("propose_grading_scheme", "Le muestra en una tarjeta cómo se evalúa tu materia este semestre (del sílabo, "
             "las políticas del curso, un anuncio o lo que te dijo), con «✅ Guardar esquema» y «✏️ Corregir». Solo se "
             "guarda si pulsa Guardar. Úsala también para corregirlo: manda el esquema completo otra vez.",
             propose_scheme, SCHEME_PROPERTIES, ["periods", "sources"], read_only=False),
        Tool("record_grade", "Anota una nota que te dijo y que no está en el aula (una lección en papel), en su parte "
             "del esquema; devuelve cómo va con ella.", record_grade, GRADE_PROPERTIES,
             ["period", "component", "label"], read_only=False),
        Tool("archivos", "Catálogo del material de tu materia: cada documento (PDF, PPTX, DOCX, páginas) con su ID, "
             "módulo, sección, carpeta, de dónde salió y su estado (leído, sin bajar, escaneado, muy grande…), tu "
             "libro principal primero; y los enlaces de fuera (Google Docs, Drive, SharePoint, Dropbox, videos) con su "
             "«enlace_id».",
             archivos, {"nombre": {"type": "string", "description": "parte del nombre, módulo, sección o carpeta"}}),
        Tool("modulos", MODULES, modulos, {"nombre": MODULE_NAME}),
        Tool("buscar_material", "Busca en el texto del material ya leído de tu materia (archivo, página, fragmento y "
             "la «cita» lista para copiar), con tu libro principal primero. Mucho material está en inglés: pasa "
             "también «traduccion». Si la pregunta es sobre una tarea, pasa «tarea_id»: sus anexos van primero, "
             "marcados.",
             buscar, {"pregunta": {"type": "string"},
                      "traduccion": {"type": "string", "description": "la misma pregunta en inglés"},
                      "n": {"type": "integer"}, "tarea_id": {"type": "integer", "description": "si la pregunta es sobre una tarea: su «id»; busco primero en sus anexos"}}, ["pregunta"]),
        Tool("leer_archivo", "Lee un archivo del material de tu materia, por páginas, cada una con su «cita»; con "
             "«enlace_id», el de un enlace de fuera (un Google Doc, un Drive, un SharePoint): lo abre sin la cuenta "
             "del estudiante y lo lee como un PDF del aula, o dice por qué no se abre.", leer, READ_PROPERTIES),
        Tool("bajar_archivo", "Baja e indexa un documento de tu materia que está «sin bajar» (solo lectura del aula), "
             "o abre un enlace de fuera sin la cuenta del estudiante (un Google Doc, un Dropbox, una página pública). "
             "Baja solo lo que necesitas ahora.", bajar,
             {"archivo_id": {"type": "integer"}, "enlace_id": {"type": "integer"},
              "reintentar": READ_PROPERTIES["reintentar"]}, read_only=False),
        Tool("libro_principal", "Tu libro principal (la bibliografía BÁSICA del sílabo): cuál es, sus archivos y "
             "cómo pasarte el PDF. Si el estudiante te dice cuál es, guárdalo con «titulo»; si un archivo del "
             "catálogo es ese libro, con «archivo_id».", libro,
             {"titulo": {"type": "string"}, "archivo_id": {"type": "integer"}}, read_only=False),
        Tool("agregar_material", "Agrega al material de tu materia un PDF, DOCX o PPTX que el estudiante te mandó por "
             "Telegram o por Vinci (queda leído y se puede buscar); con «libro_principal» es el PDF de tu libro "
             "principal.", agregar,
             {"ruta": {"type": "string", "description": "ruta del documento que te llegó («saved at: …», o la del "
                                                         "adjunto en tu cuaderno)"},
                       "libro_principal": {"type": "boolean"}}, ["ruta"], read_only=False),
        Tool("find_past_exams", EXAM_SEARCH, find_exams, EXAM_SEARCH_PROPERTIES, ["names"]),
        Tool("open_past_exam", EXAM_OPEN, open_exam, EXAM_OPEN_PROPERTIES, ["exam_id"], read_only=False),
        Tool("horario", "Las clases de tu materia según el horario.", horario_),
        Tool("class_notes", "Lee los apuntes que el estudiante escribe en su computadora (su carpeta de notas) de "
             "tu materia, tal como están ahora, aunque la clase no haya terminado y no estén en tu cuaderno.",
             class_notes, {"n": {"type": "integer", "description": "cuántas notas, las más recientes (1-5)"}}),
        Tool("cuaderno", "Lee tu cuaderno: lo visto en cada clase, apuntes, dudas, temas débiles y adjuntos.",
             cuaderno, {"tipo": {"type": "string", "enum": list(KINDS)}, "n": {"type": "integer"},
                        "abiertas": {"type": "boolean", "description": "solo dudas/temas sin resolver"}}),
        Tool("anotar", "Escribe en tu cuaderno: «clase» (lo que se vio en una clase), «apunte», «duda» o "
             "«tema_debil» (algo que le cuesta).", anotar,
             {"tipo": {"type": "string", "enum": list(NOTE_KINDS)}, "texto": {"type": "string"},
              "fecha_clase": {"type": "string", "description": "AAAA-MM-DD de la clase, si aplica"}},
             ["tipo", "texto"], read_only=False),
        Tool("resolver", "Marca como resuelta una duda o un tema débil de tu cuaderno.", resolver,
             {"entrada_id": {"type": "integer"}}, ["entrada_id"], read_only=False),
        Tool("guardar_adjunto", "Guarda en tu cuaderno una foto (ej. de la pizarra), una nota de voz o un documento "
             "que el estudiante te mandó, con tu resumen (y la transcripción, si es audio).", guardar_adjunto,
             {"tipo": {"type": "string", "enum": list(FILE_KINDS)},
              "resumen": {"type": "string", "description": "qué contiene, en 1-5 líneas"},
              "ruta": {"type": "string", "description": "ruta del archivo que te llegó (para audio puede ir vacía)"},
              "transcripcion": {"type": "string", "description": "texto de la nota de voz, si lo tienes"},
              "fecha_clase": {"type": "string", "description": "AAAA-MM-DD de la clase, si aplica"}},
             ["tipo", "resumen"], read_only=False),
        Tool("prepare_submission", "Prepara una entrega en el aula: arma un PDF con las fotos de una actividad hecha a "
             "mano (una página por foto, en el orden en que llegaron) o toma tal cual los archivos que te mandó (PDF, "
             "Word, Excel, ZIP, código…), y se lo muestra en su chat con «📤 Entregar en <tarea>» y «✖️ Cancelar». "
             "Solo se entrega en el aula cuando pulsa Entregar. La tarea tiene que recibir archivos («online_upload») "
             "de ese tipo.", prepare_submission,
             {"assignment_id": {"type": "integer", "description": "el «id» de la tarea (de tareas)"},
              "files": {"type": "array", "items": {"type": "string"},
                        "description": "las rutas de las fotos (Image attached at: …) en el orden de las páginas, o "
                                       "las de sus archivos (saved at: …)"}},
             ["assignment_id", "files"], read_only=False),
        Tool("send_quiz", "Manda un quiz corto (/quiz) al chat del estudiante: una encuesta tipo quiz de Telegram por "
             "pregunta, que le muestra la respuesta correcta y tu explicación recién al responder; al terminar le llega "
             "su puntaje con la fuente de cada pregunta. Cada pregunta sale del material que leíste (file_id y page) o "
             "de lo que te mandó (entry_id de tu cuaderno); la cita la pongo yo.", send_quiz,
             {"topic": {"type": "string", "description": "el tema, corto (ej. «regla de la cadena»)"},
              "questions": QUIZ_QUESTIONS},
             ["topic", "questions"], read_only=False),
        _slides_tool(ctx),
        _summary_tool(ctx),
    ])


def page_image(cfg: BotConfig, code: str | None, file_id: int, page: int, session: str = "") -> dict:
    """A page of a downloaded PDF of the subject `code` (None: Vinci's, any subject), as a JPEG: what the plugin's
    ver_pagina shows the model in the chat `session`."""
    ctx = Ctx(cfg, code=code.upper() if code else None, channel={"sesion": session})
    try:
        info = queries.file_by_id(ctx.conn, file_id)
        if code and info["curso_id"] not in agenda.course_ids_for(ctx.conn, ctx.subject()):
            raise ToolError("Ese archivo es de otra materia; solo puedes usar el material de la tuya.")
        if info["extension"] != "pdf":
            raise ToolError("Solo puedo mostrarte páginas de un PDF; lee este con leer_archivo.")
        if not info["descargado"]:
            raise ToolError("Todavía no lo bajé del aula: usa bajar_archivo primero.")
        try:
            jpeg = extract.render_page(Path(info["descargado"]), page)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        citations.record(ctx.conn, ctx.bot, ctx.session, file_id, [page], ctx.now())
        return {"archivo_id": file_id, "archivo": info["archivo"], "pagina": page, "paginas": info["paginas"],
                "cita": citations.cite(info["archivo"], "página", page, url=info["url"]),
                "tipo": "image/jpeg", "imagen": base64.b64encode(jpeg).decode()}
    except queries.NotFound as exc:
        raise ToolError(str(exc)) from None
    finally:
        ctx.aula.close()


def subject_code(cfg: BotConfig, materia: str) -> str:
    """The code of the subject that `materia` names, among Vinci's (ver_foto from Vinci's chat)."""
    return _work_subject(Ctx(cfg), materia).code


def entry_image(cfg: BotConfig, code: str, entry_id: int) -> dict:
    """A photo of the subject's notebook (a board photo, a capture from the captain's notes), as a JPEG: what the
    plugin's ver_foto shows the model."""
    from PIL import Image

    notebook = Notebook(cfg.core, code.upper(), read_only=True)
    try:
        entry = notebook.entry(entry_id)
    except NotebookError as exc:
        raise ToolError(str(exc)) from None
    finally:
        notebook.close()
    if entry["tipo"] != "foto" or not entry["archivo"] or not Path(entry["archivo"]).is_file():
        raise ToolError(f"La entrada {entry_id} no es una foto de tu cuaderno.")
    try:
        with Image.open(entry["archivo"]) as image:
            image = image.convert("RGB")
            image.thumbnail((extract.PAGE_IMAGE_EDGE, extract.PAGE_IMAGE_EDGE))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=80)
    except OSError as exc:
        raise ToolError(f"No pude abrir la foto #{entry_id}: {exc}") from None
    return {"entrada": entry_id, "texto": entry["texto"], "fecha_clase": entry["fecha_clase"],
            "tipo": "image/jpeg", "imagen": base64.b64encode(out.getvalue()).decode()}


def check_citations(cfg: BotConfig, code: str | None, text: str, session: str = "") -> dict:
    """An answer of Vinci (no `code`) or of a subject bot in the chat `session` with its citations checked
    (citations.py): what the plugin sends instead, when something changed."""
    ctx = Ctx(cfg, code=code.upper() if code else None, channel={"sesion": session})
    try:
        course_ids = agenda.course_ids_for(ctx.conn, ctx.subject()) if code else None
        checked, changes = citations.check(ctx.conn, ctx.bot, ctx.session, course_ids, text, ctx.now())
    finally:
        ctx.aula.close()
    for change in changes:
        log.info("citas %s: %s «%s»", ctx.bot, change["cambio"], change["cita"])
        quality.record(cfg.core.data_dir, "citation", change=change["cambio"], cited=change["cita"])
    return {"respuesta": checked, "cambios": changes} if changes else {}
