"""Vinci as one more member of any WhatsApp group: one number, any group, configured from the group itself.

Anyone adds Vinci's number to a group. From then on the bridge hands every message of that group to the plugin
vinci-whatsapp, which writes it to the group's journal (INBOX, moved here by `ingest`) and lets only what calls Vinci
(a mention, «vinci», a reply to it) reach the `groups` Hermes profile, one conversation per group.

Vinci does not interview the group. It reads the history it gets (the exported chat, or the recent messages WhatsApp
shares with a new member), writes down what it understood (the group's `brain`), proposes its roles, and the group's
admins correct it from a page or in the chat. Everything it knows about one group lives in that group's row and
journal: tools only ever see the group the call comes from (`_canal`), so nothing leaks from one group to another.
What it learns to do (Hermes skills) is shared by every group; what it learns about people is not.

Who decides: WhatsApp's own group admins, plus whoever added Vinci. A change asked by anyone else becomes a poll in
the group where only an admin's vote counts. By default Vinci proposes and waits for a yes (a poll); in yolo mode it
acts and tells after.

Data: <captain's data>/groups/groups.db (one SQLite file for every group, with full-text search) and inbox.jsonl.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import sqlite3
import unicodedata
import zipfile
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests

from aula_core import timefmt
from aula_core.store import file_lock
from espol_bot.config import BotConfig
from espol_bot.mcp_server import Tool, ToolError

log = logging.getLogger(__name__)

PROFILE = "groups"  # the Hermes profile that is Vinci in every group
DB = "groups.db"
INBOX = "inbox.jsonl"
MODES = ("normal", "yolo")
ROLE_STATES = ("propuesto", "activo", "apagado")
DEFAULT_COLOR = "#7AF3C2"  # vinci.css --accent
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
ROUND_QUIET = timedelta(minutes=10)  # a round starts once the group has been quiet this long
ROUND_EVERY = timedelta(hours=1)
TURN_TTL = timedelta(minutes=30)
PAGE_TTL = timedelta(days=2)
ADMINS_FRESH = timedelta(minutes=10)
MAX_OPTIONS = 12
TIMEOUT = (5, 20)

# A WhatsApp export line. iPhone: «[9/12/26, 18:05:11] Mateo: …»; Android: «9/12/26 18:05 - Mateo: …» (with «, » or
# «a. m.» in some locales). Lines without «Name:» are WhatsApp's own notices.
_TIME = r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([ap])?\.?\s*(?:m\.?)?"
IOS_LINE = re.compile(rf"^\[(\d{{1,2}})[/.-](\d{{1,2}})[/.-](\d{{2,4}}),?\s+{_TIME}\]\s+([^:]{{1,80}}?):\s(.*)$", re.I)
ANDROID_LINE = re.compile(rf"^(\d{{1,2}})[/.-](\d{{1,2}})[/.-](\d{{2,4}}),?\s+{_TIME}\s+[-–]\s+([^:]{{1,80}}?):\s(.*)$",
                          re.I)
ANY_START = re.compile(r"^\[?\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4},?\s+\d{1,2}:\d{2}")
MEDIA_OMITTED = re.compile(r"^<?(?:multimedia omitido|media omitted|imagen omitida|image omitted|video omitido|"
                           r"video omitted|audio omitido|audio omitted|sticker omitido|sticker omitted|"
                           r"documento omitido|document omitted|gif omitido|gif omitted|adjunto:.*|attached:.*)>?$", re.I)
EXPORT_NAME = re.compile(r"(?i)(whatsapp|chat|_chat).*\.(zip|txt)$")


class GroupError(ToolError):
    pass


# -- storage --------------------------------------------------------------------------------------------------


def captain_data(cfg: BotConfig) -> Path:
    """The captain's data folder, also from a friend's cfg (theirs is <captain's data>/amigos/<slug>)."""
    return cfg.core.data_dir.parent.parent if cfg.friend else cfg.core.data_dir


def root(cfg: BotConfig) -> Path:
    return captain_data(cfg) / "groups"


def inbox_path(cfg: BotConfig) -> Path:
    return root(cfg) / INBOX


SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (chat TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, chat TEXT NOT NULL, at TEXT NOT NULL, sender TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'text', key TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'live', UNIQUE(chat, key));
CREATE INDEX IF NOT EXISTS messages_chat_at ON messages(chat, at);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(text, name, content='messages', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
  INSERT INTO messages_fts(rowid, text, name) VALUES (new.id, new.text, new.name); END;
CREATE TABLE IF NOT EXISTS people (chat TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  last_at TEXT NOT NULL, PRIMARY KEY(chat, id));
CREATE TABLE IF NOT EXISTS decisions (poll TEXT PRIMARY KEY, chat TEXT NOT NULL, data TEXT NOT NULL, at TEXT NOT NULL);
"""


@contextmanager
def connect(cfg: BotConfig):
    folder = root(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / DB, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _key(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()[:20]


def bare(user_id: str | None) -> str:
    """«593…@s.whatsapp.net», «593…:12@…» or «1234…@lid» → its digits."""
    return re.sub(r"[:@].*$", "", str(user_id or "").strip()).lstrip("+")


def load(conn: sqlite3.Connection, chat: str) -> dict:
    row = conn.execute("SELECT data FROM groups WHERE chat = ?", (chat,)).fetchone()
    data = json.loads(row["data"]) if row else {}
    data.setdefault("mode", "normal")
    data.setdefault("roles", [])
    data.setdefault("goals", [])
    data.setdefault("corrections", [])
    data.setdefault("brain", "")
    data.setdefault("color", DEFAULT_COLOR)
    return data


def save(conn: sqlite3.Connection, chat: str, data: dict) -> None:
    conn.execute("INSERT INTO groups(chat, data) VALUES (?, ?) ON CONFLICT(chat) DO UPDATE SET data = excluded.data",
                 (chat, json.dumps(data, ensure_ascii=False)))


def known(conn: sqlite3.Connection, chat: str) -> bool:
    return conn.execute("SELECT 1 FROM groups WHERE chat = ?", (chat,)).fetchone() is not None


def add_message(conn: sqlite3.Connection, chat: str, at: datetime, text: str, *, sender: str = "", name: str = "",
                kind: str = "text", key: str | None = None, source: str = "live") -> bool:
    text = str(text or "").strip()
    if not text:
        return False
    key = key or _key(timefmt.iso(at), sender or name, text)
    cur = conn.execute("INSERT OR IGNORE INTO messages(chat, at, sender, name, text, kind, key, source) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (chat, timefmt.iso(at), sender, name, text, kind, key, source))
    if cur.rowcount and sender and source == "live":
        conn.execute("INSERT INTO people(chat, id, name, last_at) VALUES (?, ?, ?, ?) ON CONFLICT(chat, id) DO UPDATE "
                     "SET name = CASE WHEN excluded.name <> '' THEN excluded.name ELSE people.name END, "
                     "last_at = excluded.last_at", (chat, sender, name, timefmt.iso(at)))
    return bool(cur.rowcount)


def ingest(cfg: BotConfig) -> int:
    """Moves what the plugin wrote to the inbox into the database: one JSON line per group message it saw."""
    path = inbox_path(cfg)
    with file_lock(root(cfg), "inbox.lock"):
        if not path.exists():
            return 0
        work = path.with_suffix(".work")
        if not work.exists():
            os.replace(path, work)
        added = 0
        with connect(cfg) as conn:
            for line in work.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                    at = timefmt.parse(r.get("at")) or datetime.fromtimestamp(0).astimezone()
                    added += add_message(conn, str(r["chat"]), at, str(r.get("text") or ""), sender=bare(r.get("sender")),
                                         name=str(r.get("name") or ""), kind=str(r.get("kind") or "text"),
                                         key=str(r.get("id") or "") or None, source=str(r.get("source") or "live"))
                except (ValueError, KeyError, TypeError):
                    log.warning("groups: una línea del inbox no se pudo leer")
        work.unlink()
    return added


def note_sent(cfg: BotConfig, chat: str, text: str, now: datetime) -> None:
    """What Vinci says in a group (or to a person) goes in that chat's journal too."""
    with connect(cfg) as conn:
        add_message(conn, chat, now, text, sender="vinci", name="Vinci", source="vinci")


# -- the history: exported chats and what WhatsApp shares -----------------------------------------------------


def export_text(path: Path) -> str:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".txt")]
            if not names:
                raise GroupError("ese .zip no trae el chat (.txt) adentro.")
            name = next((n for n in names if "chat" in n.lower()), names[0])
            raw = zf.read(name)
    else:
        raw = path.read_bytes()
    return raw.decode("utf-8-sig", errors="replace")


def parse_export(text: str, tz: ZoneInfo) -> list[dict]:
    lines = [unicodedata.normalize("NFC", ln.replace(" ", " ").replace(" ", " ").lstrip("‎﻿"))
             for ln in text.splitlines()]
    raw: list[list] = []
    for ln in lines:
        m = IOS_LINE.match(ln) or ANDROID_LINE.match(ln)
        if m:
            raw.append([*m.groups()[:7], m[8].strip(), m[9]])
        elif raw and ln.strip() and not ANY_START.match(ln):
            raw[-1][8] += "\n" + ln
    day_first = not any(int(r[1]) > 12 for r in raw) or any(int(r[0]) > 12 for r in raw)
    out = []
    for d1, d2, y, hh, mm, ss, ampm, name, body in raw:
        day, month = (int(d1), int(d2)) if day_first else (int(d2), int(d1))
        year = int(y) + (2000 if len(y) == 2 else 0)
        hour = int(hh) % 12 + (12 if (ampm or "").lower() == "p" else 0) if ampm else int(hh)
        try:
            at = datetime(year, month, day, hour, int(mm), int(ss or 0), tzinfo=tz)
        except ValueError:
            continue
        body = body.strip().lstrip("‎")
        kind = "text"
        if MEDIA_OMITTED.match(body):
            body, kind = "[archivo]", "media"
        out.append({"at": at, "name": name.lstrip("~ ").strip(), "text": body, "kind": kind})
    return out


def import_rows(cfg: BotConfig, chat: str, rows: list[dict], source: str) -> dict:
    with connect(cfg) as conn:
        added = sum(add_message(conn, chat, r["at"], r["text"], sender=r.get("sender", ""), name=r.get("name", ""),
                                kind=r.get("kind", "text"), source=source) for r in rows)
        data = load(conn, chat)
        stats = conn.execute("SELECT COUNT(*) n, MIN(at) a, MAX(at) b, COUNT(DISTINCT name) p FROM messages "
                             "WHERE chat = ? AND source <> 'vinci'", (chat,)).fetchone()
        data["history"] = {"messages": stats["n"], "from": stats["a"], "to": stats["b"], "people": stats["p"],
                           "imported_at": timefmt.iso(datetime.now().astimezone())}
        save(conn, chat, data)
    return {"added": added, **data["history"]}


def import_export(cfg: BotConfig, chat: str, path: Path) -> dict:
    rows = parse_export(export_text(path), cfg.core.tz)
    if not rows:
        raise GroupError("no encontré mensajes en ese archivo: ¿es el chat exportado desde WhatsApp?")
    return import_rows(cfg, chat, rows, "export")


def import_bundle(cfg: BotConfig, chat: str, path: Path) -> dict:
    """The recent messages WhatsApp shares with a new member, as the bridge decoded them: [{at, sender, name, text}]."""
    items = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for item in items if isinstance(items, list) else []:
        at = timefmt.parse(item.get("at")) if isinstance(item.get("at"), str) else None
        if at is None and item.get("ts"):
            at = datetime.fromtimestamp(int(item["ts"])).astimezone()
        if at and str(item.get("text") or "").strip():
            rows.append({"at": at, "sender": bare(item.get("sender")), "name": str(item.get("name") or ""),
                         "text": str(item["text"])})
    if not rows:
        raise GroupError("el historial compartido llegó vacío.")
    return import_rows(cfg, chat, rows, "shared")


# -- who is who: admins from WhatsApp -------------------------------------------------------------------------


def metadata(cfg: BotConfig, chat: str) -> dict:
    """The group's subject and participants from the bridge (vinci_groups.js), each with its ids and admin flag."""
    try:
        resp = requests.get(f"{cfg.whatsapp_bridge.rstrip('/')}/vinci/group/{chat}", timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("groups: no supe quién está en %s: %s", chat, exc)
        return {}


def admins(cfg: BotConfig, conn: sqlite3.Connection, chat: str, now: datetime) -> set[str]:
    """Every id (number and LID) of the group's WhatsApp admins and of whoever added Vinci; cached a few minutes."""
    data = load(conn, chat)
    cached = data.get("admins") or {}
    if (timefmt.parse(cached.get("at")) or datetime.min.replace(tzinfo=now.tzinfo)) < now - ADMINS_FRESH:
        meta = metadata(cfg, chat)
        if meta.get("participants"):
            ids = sorted({bare(i) for p in meta["participants"] if p.get("admin")
                          for i in (p.get("id"), p.get("phone"), p.get("lid")) if i})
            names = {bare(p.get("id")): p.get("name") or "" for p in meta["participants"]}
            data["admins"] = {"ids": ids, "at": timefmt.iso(now)}
            data["participants"] = [{"ids": sorted({bare(i) for i in (p.get("id"), p.get("phone"), p.get("lid")) if i}),
                                     "admin": bool(p.get("admin")), "name": names.get(bare(p.get("id")), "")}
                                    for p in meta["participants"]]
            if meta.get("subject"):
                data["name"] = meta["subject"]
            save(conn, chat, data)
            cached = data["admins"]
    return set(cached.get("ids") or []) | set(data.get("added_by") or [])


def is_admin(cfg: BotConfig, conn: sqlite3.Connection, chat: str, sender_ids: list[str], now: datetime) -> bool:
    found = admins(cfg, conn, chat, now)
    return not found or bool(found & {bare(s) for s in sender_ids if s})  # nobody known to ask: nobody is locked out


def name_of(conn: sqlite3.Connection, chat: str, ids: list[str]) -> str:
    for i in aliases(ids):
        row = conn.execute("SELECT name FROM people WHERE chat = ? AND id = ? AND name <> ''", (chat, bare(i))).fetchone()
        if row:
            return row["name"]
    return ""


# -- events from the plugin -----------------------------------------------------------------------------------

INTRO = ("Hola 👋 Soy Vinci, un bot. Desde hoy soy un miembro más de «{name}».\n\n"
         "No les voy a hacer preguntas: si alguien me pasa el historial del grupo (en la info del grupo → Exportar "
         "chat → Sin archivos, y me lo envían aquí), lo leo, les cuento qué entendí y llego con algo ya hecho.\n\n"
         "Me hablan con @Vinci o respondiendo a uno de mis mensajes.")
INTRO_SHARED = ("Hola 👋 Soy Vinci, un bot. Gracias por compartirme los mensajes recientes: los estoy leyendo y en un "
                "minuto les cuento qué entendí.")


def added(cfg: BotConfig, chat: str, by: list[str], now: datetime) -> dict:
    """Vinci was just added to a group: its greeting, once per group (a re-add after a removal greets again)."""
    with connect(cfg) as conn:
        data = load(conn, chat)
        greeted = bool(data.get("joined_at")) and not data.get("left_at")
        data.update(joined_at=timefmt.iso(now), added_by=sorted({bare(b) for b in by if b}), left_at=None,
                    admins={})
        save(conn, chat, data)
        admins(cfg, conn, chat, now)
        data = load(conn, chat)
        data["name"] = data.get("name") or "este grupo"
    if greeted or data.get("history"):  # a history shared on adding Vinci: its reading is the greeting
        return {}
    text = INTRO.format(name=data["name"])
    note_sent(cfg, chat, text, now)
    return {"respuesta": text}


def removed(cfg: BotConfig, chat: str, now: datetime) -> None:
    with connect(cfg) as conn:
        if known(conn, chat):
            data = load(conn, chat)
            data["left_at"] = timefmt.iso(now)
            save(conn, chat, data)


HISTORY_TURN = ("[Sistema: {who} te pasó el historial del grupo. Ya quedó guardado: {messages} mensajes de "
                "{people} personas, del {start} al {end}. Léelo con group_history (empieza por las estadísticas y "
                "luego busca lo que se repite), guarda lo que entendiste con group_update «brain», propone tus cargos "
                "con group_update role_propose y mándale a la admin la página para elegirlos (group_page con "
                "kind=config). Después escribe en el grupo, en un solo mensaje: qué es el grupo, quién es quién, qué "
                "se repite, qué quedó sin resolver y quién nunca escribe. Si con lo que leíste puedes dejar algo hecho "
                "(un calendario, una lista), hazlo con group_page y entrégalo en ese mismo turno.]")


def history_turn(result: dict, who: str, tz: ZoneInfo) -> str:
    def day(value):
        at = timefmt.parse(value)
        return at.astimezone(tz).strftime("%d/%m/%Y") if at else "?"
    return HISTORY_TURN.format(who=who or "Alguien", messages=result.get("messages", 0), people=result.get("people", 0),
                               start=day(result.get("from")), end=day(result.get("to")))


def session_key(chat: str) -> str:
    """The Hermes session of one group in the groups profile (one conversation per group: group_sessions_per_user off)."""
    kind = "group" if chat.endswith("@g.us") else "dm"
    return f"agent:{PROFILE}:whatsapp:{kind}:{chat if kind == 'group' else bare(chat)}"


def queue_turn(cfg: BotConfig, chat: str, text: str) -> None:
    from espol_bot import relay
    relay.queue_turn(cfg, session_key(chat), text, TURN_TTL)


# -- decisions: polls --------------------------------------------------------------------------------------------


def _bridge_post(cfg: BotConfig, path: str, payload: dict) -> dict:
    try:
        resp = requests.post(f"{cfg.whatsapp_bridge.rstrip('/')}/{path}", json=payload, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise GroupError(f"WhatsApp no responde ({exc.__class__.__name__}); inténtalo en un rato.") from None
    if resp.status_code == 404 and path == "send-url-button":
        return {}
    if resp.status_code != 200:
        raise GroupError(f"WhatsApp no aceptó el mensaje ({resp.status_code}).")
    return resp.json() if resp.content else {}


def send(cfg: BotConfig, chat: str, text: str, now: datetime, mentions: list[str] | None = None) -> None:
    _bridge_post(cfg, "send", {"chatId": chat, "message": text, **({"mentions": mentions} if mentions else {})})
    note_sent(cfg, chat, text, now)


def send_poll(cfg: BotConfig, chat: str, question: str, options: list[str], decision: dict, now: datetime) -> str:
    sent = _bridge_post(cfg, "send-poll", {"chatId": chat, "question": question[:255], "options": options})
    poll = str(sent.get("messageId") or "")
    if not poll:
        raise GroupError("WhatsApp no devolvió la encuesta.")
    with connect(cfg) as conn:
        conn.execute("INSERT OR REPLACE INTO decisions(poll, chat, data, at) VALUES (?, ?, ?, ?)",
                     (poll, chat, json.dumps({**decision, "question": question, "options": options, "votes": {}},
                                             ensure_ascii=False), timefmt.iso(now)))
        add_message(conn, chat, now, f"[encuesta] {question} · " + " / ".join(options), sender="vinci", name="Vinci",
                    source="vinci")
    return poll


def vote(cfg: BotConfig, chat: str, poll: str, option: str, voters: list[str], now: datetime) -> dict:
    """A vote on one of Vinci's polls in a group. A «decide» poll is settled by the first vote that counts (only an
    admin's when `who` is admins); a «tally» poll only keeps the count. What was decided goes back to the group's
    conversation as a turn, so Vinci carries on with it."""
    with connect(cfg) as conn:
        row = conn.execute("SELECT data FROM decisions WHERE poll = ?", (poll,)).fetchone()
        if row is None:
            return {}
        d = json.loads(row["data"])
        option = option if option in d.get("options", []) else ""
        voter = bare(voters[0]) if voters else ""
        name = name_of(conn, chat, voters) or ("un admin" if d.get("who") == "admins" else "alguien")
        if d.get("kind") == "tally":
            if option:
                d["votes"][voter] = option
            else:
                d["votes"].pop(voter, None)
            conn.execute("UPDATE decisions SET data = ? WHERE poll = ?", (json.dumps(d, ensure_ascii=False), poll))
            return {}
        if d.get("decided") or not option:
            return {}
        if d.get("who") == "admins" and not is_admin(cfg, conn, chat, voters, now):
            if d.get("warned"):
                return {}
            d["warned"] = True
            _store(conn, poll, d)
            return {"respuesta": f"{name}, en esa encuesta solo cuenta el voto de un admin del grupo."}
        d.update(decided=option, by=name, by_id=voter, at=timefmt.iso(now))
        applied = ""
        if d.get("changes") and option == d["options"][0]:
            data = load(conn, chat)
            applied = "; ".join(_apply(data, c, d.get("proposer_name") or name, now) for c in d["changes"])
            save(conn, chat, data)
        _store(conn, poll, d)
    text = f"[Sistema: en la encuesta «{d['question']}», {name} votó «{option}»."
    if applied:
        text += f" Ya quedó aplicado: {applied}. Anúncialo en una línea."
    elif d.get("changes"):
        text += " El cambio no se aplica. Dilo en una línea, sin insistir."
    elif d.get("action"):
        text += f" Lo que propusiste hacer si decían que sí: {d['action']}. Si eligieron eso, hazlo ahora y cuenta qué hiciste; si no, dilo en una línea."
    queue_turn(cfg, chat, text + "]")
    return {}


def _store(conn: sqlite3.Connection, poll: str, d: dict) -> None:
    conn.execute("UPDATE decisions SET data = ? WHERE poll = ?", (json.dumps(d, ensure_ascii=False), poll))


# -- changes to what Vinci is in a group ----------------------------------------------------------------------

CHANGE_KINDS = ("role_propose", "role_on", "role_off", "role_add", "goal_add", "goal_done", "correction", "mode",
                "color", "brain")
FREE_KINDS = ("role_propose", "brain")  # Vinci's own notes and proposals: they change nothing until an admin says so


def _role(data: dict, title: str) -> dict | None:
    want = _plain(title)
    return next((r for r in data["roles"] if _plain(r["title"]) == want), None)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def _apply(data: dict, change: dict, who: str, now: datetime) -> str:
    kind, value = change.get("kind"), str(change.get("value") or "").strip()
    note = str(change.get("note") or "").strip()
    stamp = {"by": who, "at": timefmt.iso(now)}
    if kind == "brain":
        data["brain"] = value[:6000]
        return "guardé lo que entendí del grupo"
    if kind in ("role_propose", "role_add", "role_on"):
        role = _role(data, value)
        state = "propuesto" if kind == "role_propose" else "activo"
        if role is None:
            data["roles"].append({"title": value[:120], "state": state, "note": note[:300], **stamp})
        elif kind != "role_propose" or role["state"] != "activo":
            role.update(state=state, **({"note": note[:300]} if note else {}), **stamp)
        return f"cargo «{value}» {'propuesto' if state == 'propuesto' else 'activo'}"
    if kind == "role_off":
        role = _role(data, value)
        if role is None:
            raise GroupError(f"no tengo un cargo «{value}».")
        role.update(state="apagado", **stamp)
        return f"cargo «{role['title']}» apagado"
    if kind == "goal_add":
        data["goals"].append({"text": value[:300], "state": "activa", **stamp})
        return f"meta «{value}»"
    if kind == "goal_done":
        goal = next((g for g in data["goals"] if _plain(g["text"]) == _plain(value)), None)
        if goal is None:
            raise GroupError(f"no tengo la meta «{value}».")
        goal.update(state="cerrada", **stamp)
        return f"meta «{goal['text']}» cerrada"
    if kind == "correction":
        data["corrections"].append({"text": value[:500], **stamp})
        return f"corrección anotada: «{value}»"
    if kind == "mode":
        mode = "yolo" if "yolo" in _plain(value) else "normal"
        data["mode"] = mode
        return "modo yolo: actúo solo y aviso después" if mode == "yolo" else "modo normal: propongo y espero un sí"
    if kind == "color":
        if not COLOR_RE.match(value):
            raise GroupError("el color va como #RRGGBB.")
        data["color"] = value.upper()
        return f"color de mis páginas: {value.upper()}"
    raise GroupError(f"no conozco el cambio «{kind}».")


def describe(change: dict) -> str:
    kind, value = change.get("kind"), change.get("value")
    return {"role_add": f"agregar el cargo «{value}»", "role_on": f"activar el cargo «{value}»",
            "role_off": f"apagar el cargo «{value}»", "goal_add": f"la meta «{value}»",
            "goal_done": f"cerrar la meta «{value}»", "correction": f"anotar la corrección «{value}»",
            "mode": "el modo yolo" if "yolo" in _plain(value) else "volver al modo normal",
            "color": f"el color {value} en mis páginas"}.get(kind, str(value))


# -- pages ----------------------------------------------------------------------------------------------------


def encode(data: dict) -> str:
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)  # the page reads it with DecompressionStream("deflate-raw")
    raw = packer.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()) + packer.flush()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def page_base(cfg: BotConfig) -> str:
    return urljoin(cfg.study_page or "https://sebasb76.github.io/vinci/repaso/", "../grupo/")


def config_page(cfg: BotConfig, data: dict, mailbox: dict | None) -> dict:
    return {"k": "config", "g": data.get("name") or "", "c": data.get("color") or DEFAULT_COLOR,
            "t": "Mis cargos", "brain": data.get("brain") or "", "mode": data.get("mode"),
            "roles": [{"t": r["title"], "on": r["state"] != "apagado", "n": r.get("note") or ""}
                      for r in data["roles"]],
            **({"relay": mailbox["relay"], "box": mailbox["mailbox"]} if mailbox else {})}


SECTION_TYPES = ("list", "calendar", "checklist", "quiz", "table", "text", "people")


def clean_sections(sections) -> list[dict]:
    if not isinstance(sections, list) or not sections:
        raise GroupError("la página necesita al menos una sección.")
    out = []
    for s in sections[:20]:
        if not isinstance(s, dict) or s.get("type") not in SECTION_TYPES:
            raise GroupError(f"cada sección lleva «type»: {', '.join(SECTION_TYPES)}.")
        if s["type"] == "quiz":
            for q in s.get("items") or []:
                options = q.get("options") or []
                if not (2 <= len(options) <= 6) or not isinstance(q.get("answer"), int) \
                        or not 0 <= q["answer"] < len(options):
                    raise GroupError("cada pregunta del quiz lleva 2 a 6 «options» y «answer», el índice de la correcta.")
        out.append(s)
    return out


def apply_page(cfg: BotConfig, box: dict, body: dict, now: datetime) -> dict:
    """What an admin saved on the config page, back through the relay: {chat, respuesta} for the group."""
    chat = str(box.get("chat") or "")
    who = str(box.get("name") or "La admin")
    with connect(cfg) as conn:
        if not known(conn, chat):
            return {}
        data = load(conn, chat)
        wanted = {_plain(str(r.get("t") or "")): bool(r.get("on")) for r in body.get("roles") or [] if isinstance(r, dict)}
        for role in data["roles"]:
            if _plain(role["title"]) in wanted:
                role.update(state="activo" if wanted[_plain(role["title"])] else "apagado", by=who, at=timefmt.iso(now))
        for title in [str(t).strip() for t in body.get("add") or []][:10]:
            if title:
                _apply(data, {"kind": "role_add", "value": title}, who, now)
        fix = str(body.get("fix") or "").strip()
        if fix:
            _apply(data, {"kind": "correction", "value": fix}, who, now)
        if body.get("mode") in MODES:
            data["mode"] = body["mode"]
        if COLOR_RE.match(str(body.get("color") or "")):
            data["color"] = str(body["color"]).upper()
        save(conn, chat, data)
    on = [r["title"] for r in data["roles"] if r["state"] == "activo"]
    text = ("Hecho ✅ Desde hoy me encargo de:\n" + "\n".join(f"• {t}" for t in on)) if on else \
        "Entendido. Me quedo sin cargos por ahora. Cuando quieran, me nombran."
    if fix:
        text += f"\n\nY anoté su corrección: «{fix}»"
    if data["mode"] == "yolo":
        text += "\n\nQuedé en modo yolo: hago las cosas y les cuento después."
    note_sent(cfg, chat, text, now)
    return {"chat": chat, "respuesta": text}


# -- what a turn needs to know --------------------------------------------------------------------------------


def _line(row, tz: ZoneInfo) -> str:
    at = timefmt.parse(row["at"])
    when = at.astimezone(tz).strftime("%d/%m %H:%M") if at else "?"
    return f"[{when}] {row['name'] or row['sender'] or '?'}: {row['text'][:500]}"


def context(cfg: BotConfig, chat: str, sender_ids: list[str], sender_name: str, now: datetime) -> str:
    """The end of each turn's prompt in the groups profile: the clock, the group as Vinci understands it, who writes
    and whether they are an admin, and what was said since Vinci last spoke (it hears the whole group)."""
    ingest(cfg)
    tz = cfg.core.tz
    clock = f"Ahora: {timefmt.human(now, tz)} de {now.astimezone(tz).year}."
    if not chat.endswith("@g.us"):
        return clock + "\n" + private_context(cfg, sender_ids, now)
    with connect(cfg) as conn:
        data = load(conn, chat)
        admin = is_admin(cfg, conn, chat, sender_ids, now)
        data = load(conn, chat)
        last_vinci = conn.execute("SELECT MAX(id) m FROM messages WHERE chat = ? AND source = 'vinci'", (chat,)).fetchone()["m"]
        rows = conn.execute("SELECT * FROM messages WHERE chat = ? AND id > ? AND source <> 'vinci' "
                            "ORDER BY id DESC LIMIT 40", (chat, last_vinci or 0)).fetchall()
        polls = [json.loads(r["data"]) for r in conn.execute(
            "SELECT data FROM decisions WHERE chat = ? ORDER BY at DESC LIMIT 5", (chat,))]
    roles = [f"- {r['title']} ({r['state']})" + (f": {r['note']}" if r.get("note") else "") for r in data["roles"]]
    goals = [f"- {g['text']} (puesta por {g.get('by', '?')})" for g in data["goals"] if g.get("state") == "activa"]
    fixes = [f"- «{c['text']}» ({c.get('by', '?')})" for c in data["corrections"][-10:]]
    with connect(cfg) as conn:
        admin_names = [name_of(conn, chat, p["ids"]) or "+" + next((i for i in p["ids"] if len(i) < 15), p["ids"][0])
                       for p in data.get("participants") or [] if p.get("admin")]
    history = data.get("history")
    parts = [clock, f"Grupo: «{data.get('name') or 'sin nombre'}». Modo: {data['mode']} "
                    f"({'actúas solo y avisas después' if data['mode'] == 'yolo' else 'propones y esperas un sí'}).",
             f"Te escribe: {sender_name or 'alguien'} ({'admin' if admin else 'no es admin'}). "
             f"Admins: {', '.join(admin_names) or 'no sé'}."]
    parts.append("Lo que entendiste del grupo:\n" + (data["brain"] or
                 ("(todavía nada guardado: lee el historial con group_history antes de opinar)" if history else
                  "(todavía nada: nadie te pasó el historial. Pídelo una vez, sin insistir.)")))
    if history:
        parts.append(f"Historial guardado: {history.get('messages')} mensajes ({history.get('from', '')[:10]} a "
                     f"{history.get('to', '')[:10]}).")
    parts.append("Tus cargos:\n" + ("\n".join(roles) or "(ninguno todavía)"))
    if goals:
        parts.append("Metas del grupo:\n" + "\n".join(goals))
    if fixes:
        parts.append("Correcciones que te hicieron (tienen prioridad sobre lo que creías):\n" + "\n".join(fixes))
    open_polls = [p for p in polls if not p.get("decided")]
    if open_polls:
        parts.append("Encuestas tuyas abiertas:\n" + "\n".join(
            f"- «{p['question']}»" + (f" votos: {_tally(p)}" if p.get("kind") == "tally" else " (esperando)")
            for p in open_polls))
    if rows:
        parts.append("Lo que se dijo en el grupo desde tu último mensaje (lo oíste aunque no te llamaran):\n"
                     + "\n".join(_line(r, tz) for r in reversed(rows)))
    return "\n\n".join(parts)


def _tally(poll: dict) -> str:
    counts: dict[str, int] = {}
    for option in poll.get("votes", {}).values():
        counts[option] = counts.get(option, 0) + 1
    return ", ".join(f"{o}: {counts.get(o, 0)}" for o in poll.get("options", []))


def aliases(ids: list[str]) -> list[str]:
    """Each id with its other form (phone number ↔ LID), from the bridge's lid-mapping files."""
    from espol_bot import whatsapp
    folder = whatsapp.session_dir()
    found, queue = set(), [bare(i) for i in ids if i]
    while queue:
        current = queue.pop()
        if not current.isdigit() or current in found:
            continue
        found.add(current)
        for suffix in ("", "_reverse"):
            try:
                queue.append(bare(json.loads((folder / f"lid-mapping-{current}{suffix}.json").read_text("utf-8-sig"))))
            except (OSError, ValueError):
                pass
    return sorted(found)


def groups_of(conn: sqlite3.Connection, ids: list[str]) -> list[str]:
    ids = aliases(ids)
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    chats = {r["chat"] for r in conn.execute(f"SELECT DISTINCT chat FROM people WHERE id IN ({marks})", ids)}
    for row in conn.execute("SELECT chat, data FROM groups"):
        data = json.loads(row["data"])
        if set(ids) & {i for p in data.get("participants") or [] for i in p.get("ids", [])} | set(data.get("added_by") or []):
            chats.add(row["chat"])
    return sorted(c for c in chats if c.endswith("@g.us"))


def private_context(cfg: BotConfig, ids: list[str], now: datetime) -> str:
    return "Estás en el chat privado de esta persona. " + json.dumps(mine(cfg, ids, now), ensure_ascii=False)


def mine(cfg: BotConfig, ids: list[str], now: datetime) -> dict:
    """One person's side of every group Vinci shares with them: what each group is, Vinci's roles there, open polls,
    the group's coming reminders, and what Vinci told them privately."""
    ingest(cfg)
    tz = cfg.core.tz
    out = []
    with connect(cfg) as conn:
        for chat in groups_of(conn, ids):
            data = load(conn, chat)
            if data.get("left_at"):
                continue
            polls = [json.loads(r["data"]) for r in conn.execute(
                "SELECT data FROM decisions WHERE chat = ? ORDER BY at DESC LIMIT 5", (chat,))]
            recent = conn.execute("SELECT * FROM messages WHERE chat = ? AND at >= ? ORDER BY id DESC LIMIT 15",
                                  (chat, timefmt.iso(now - timedelta(days=7)))).fetchall()
            out.append({"grupo": data.get("name"), "lo_que_es": (data.get("brain") or "")[:600],
                        "cargos_de_vinci": [r["title"] for r in data["roles"] if r["state"] == "activo"],
                        "metas": [g["text"] for g in data["goals"] if g.get("state") == "activa"],
                        "encuestas_abiertas": [p["question"] for p in polls if not p.get("decided")],
                        "ultimos_mensajes": [_line(r, tz) for r in reversed(recent)]})
        private = []
        for i in aliases(ids):
            private += [_line(r, tz) for r in conn.execute(
                "SELECT * FROM messages WHERE chat = ? ORDER BY id DESC LIMIT 10", (f"{i}@s.whatsapp.net",))]
    return {"grupos": out, "lo_que_vinci_te_escribio_por_privado": private[:10]}


# -- rounds: Vinci looks at the group on its own ----------------------------------------------------------------

ROUND_TURN = ("[Sistema: ronda. Nadie te llamó: es tu momento de mirar el grupo como un miembro más. Lo que se dijo "
              "desde tu último mensaje está al final de este turno. Revisa tus cargos activos y tus metas: si algo te "
              "toca (una pregunta que quedó sin respuesta y sabes contestar, algo que tus cargos piden, un paso hacia "
              "una meta), {mode} Si nada te toca, responde exactamente [SILENT] y nada más.]")


def rounds(cfg: BotConfig, now: datetime) -> list[str]:
    """Each group with an active role that has been quiet ROUND_QUIET after new messages gets a round, at most once
    per ROUND_EVERY: a turn where Vinci reads what was said and acts on its roles, or stays silent."""
    ingest(cfg)
    started = []
    with connect(cfg) as conn:
        for row in conn.execute("SELECT chat, data FROM groups").fetchall():
            chat, data = row["chat"], json.loads(row["data"])
            if data.get("left_at") or not any(r.get("state") == "activo" for r in data.get("roles") or []):
                continue
            last = conn.execute("SELECT MAX(id) i, MAX(at) a FROM messages WHERE chat = ? AND source = 'live'",
                                (chat,)).fetchone()
            vinci = conn.execute("SELECT MAX(id) i FROM messages WHERE chat = ? AND source = 'vinci'", (chat,)).fetchone()
            last_at = timefmt.parse(last["a"])
            if not last["i"] or (vinci["i"] or 0) > last["i"] or last_at is None or now - last_at < ROUND_QUIET:
                continue
            if last["i"] <= int(data.get("round_seen") or 0):
                continue
            if (timefmt.parse(data.get("round_at")) or datetime.min.replace(tzinfo=now.tzinfo)) > now - ROUND_EVERY:
                continue
            data.update(round_at=timefmt.iso(now), round_seen=last["i"])
            save(conn, chat, data)
            mode = ("hazlo ya con tus herramientas y cuenta después en una línea qué hiciste." if data.get("mode") == "yolo"
                    else "propónlo en una línea y, si hace falta un sí, pregunta con group_ask.")
            queue_turn(cfg, chat, ROUND_TURN.format(mode=mode))
            started.append(chat)
    return started


# -- the tools of the groups profile ------------------------------------------------------------------------------


class Ctx:
    def __init__(self, cfg: BotConfig):
        self.cfg = cfg
        self.channel: dict = {}

    def set_channel(self, note: dict) -> None:
        self.channel = note

    def now(self) -> datetime:
        from aula_core.config import now_utc
        return now_utc()

    @property
    def chat(self) -> str:
        return str(self.channel.get("chat") or "").removeprefix("whatsapp:")

    @property
    def sender(self) -> list[str]:
        return [bare(s) for s in self.channel.get("sender") or [] if s]

    @property
    def sender_name(self) -> str:
        return str(self.channel.get("name") or "")

    def group(self) -> str:
        if not self.chat.endswith("@g.us"):
            raise GroupError("esto se usa desde un grupo.")
        return self.chat


HISTORY = ("Lee el historial de este grupo (el chat exportado o compartido, y todo lo que se dijo desde que estás "
           "aquí, aunque no te hablaran). Sin «query»: estadísticas (cuántos mensajes, quién escribe cuánto, quién "
           "nunca escribe, de qué fecha a qué fecha) y los últimos mensajes. Con «query»: los mensajes que lo "
           "mencionan, con su fecha y quién lo dijo. «person» filtra por quien escribió; «days» mira solo los "
           "últimos días.")
UPDATE = ("Cambia lo que eres en este grupo. «changes» es una lista de {kind, value, note?}: brain (lo que entendiste "
          "del grupo, en texto: qué es, quién es quién, qué se repite, qué falta; lo reemplaza entero), role_propose "
          "(un cargo que propones; no se activa solo), role_on / role_off / role_add (activar, apagar o agregar un "
          "cargo), goal_add / goal_done (una meta del grupo), correction (algo que entendiste mal), mode (yolo o "
          "normal), color (#RRGGBB de tus páginas). brain y role_propose los guardas tú cuando quieras; lo demás lo "
          "aplica un admin del grupo: si lo pide alguien que no es admin, sale una encuesta donde solo cuenta el voto "
          "de un admin, y tú solo dices que la mandaste.")
ASK = ("Pregunta algo al grupo con una encuesta de WhatsApp (no hay botones: votar es responder). kind «decide»: "
       "el primer voto que cuenta lo decide y te llega como un turno nuevo para que sigas; pon en «action» qué harás "
       "si dicen que sí. kind «tally»: una votación abierta (una fecha, un lugar) que solo cuenta votos; ves el conteo "
       "en tu contexto. «who»: anyone (cualquiera) o admins (solo cuenta el voto de un admin).")
PAGE = ("Manda una página que se abre dentro de WhatsApp, con el diseño de Vinci y el color del grupo. kind «config»: "
        "la página donde un admin prende o apaga tus cargos, agrega otros, corrige lo que entendiste y elige el modo; "
        "le llega por privado a cada admin. kind «page»: una página que armas tú para el grupo (un calendario, una "
        "lista, un simulacro, una tabla, quién hace qué) con «title», «intro» y «sections»: cada una {type, title, "
        "items}. type list: items [{text, detail?}]; calendar: [{date YYYY-MM-DD, time?, text, detail?}]; checklist: "
        "[{text, who?, done?}]; quiz: [{question, options[2-6], answer (índice), why?}]; table: {columns[], rows[[]]}; "
        "text: {text}; people: [{name, note}]. «to»: el nombre de alguien del grupo para mandársela por privado.")
DM = ("Escríbele por privado a alguien del grupo (lo delicado nunca va al grupo: notas, deudas, salud, algo "
      "personal). «person»: su nombre como aparece en el grupo, o su número.")
RELAY = ("Pasa un aviso a otro grupo donde también estás y donde también está quien te lo pide. «target»: el nombre "
         "de ese grupo.")
REMIND = ("Un aviso a una hora exacta en este grupo, sin el modelo: «at» es una lista de fechas y horas locales "
          "YYYY-MM-DD HH:MM; action remove con «reminder_id» lo borra.")
MINE = ("Lo de esta persona en todos los grupos donde está con Vinci: qué es cada grupo, tus cargos, metas, encuestas "
        "abiertas, lo último que se dijo y lo que le escribiste por privado. Úsalo en su chat privado cuando pregunte "
        "por sus grupos o «qué tengo».")


def tools(ctx: Ctx) -> list[Tool]:
    cfg = ctx.cfg

    def group_history(args):
        chat = ctx.group()
        ingest(cfg)
        tz = cfg.core.tz
        limit = max(1, min(int(args.get("limit") or 60), 300))
        where, params = ["m.chat = ?"], [chat]
        if args.get("days"):
            where.append("m.at >= ?")
            params.append(timefmt.iso(ctx.now() - timedelta(days=float(args["days"]))))
        if args.get("person"):
            where.append("(m.name LIKE ? OR m.sender = ?)")
            params += [f"%{args['person']}%", bare(args["person"])]
        with connect(cfg) as conn:
            if args.get("query"):
                words = [w for w in re.findall(r"\w+", _plain(args["query"])) if len(w) > 1]
                if not words:
                    raise GroupError("«query» necesita al menos una palabra.")
                match = " OR ".join(f'"{w}"*' for w in words)
                rows = conn.execute(f"SELECT m.* FROM messages_fts f JOIN messages m ON m.id = f.rowid "
                                    f"WHERE messages_fts MATCH ? AND {' AND '.join(where)} ORDER BY m.at DESC LIMIT ?",
                                    [match, *params, limit]).fetchall()
                return {"encontrados": len(rows), "mensajes": [_line(r, tz) for r in reversed(rows)]}
            cond = " AND ".join(where)
            total = conn.execute(f"SELECT COUNT(*) n, MIN(m.at) a, MAX(m.at) b FROM messages m WHERE {cond}",
                                 params).fetchone()
            people = conn.execute(f"SELECT COALESCE(NULLIF(m.name, ''), m.sender) who, COUNT(*) n, MAX(m.at) last "
                                  f"FROM messages m WHERE {cond} AND m.source <> 'vinci' GROUP BY who ORDER BY n DESC "
                                  f"LIMIT 60", params).fetchall()
            rows = conn.execute(f"SELECT m.* FROM messages m WHERE {cond} ORDER BY m.at DESC LIMIT ?",
                                [*params, limit]).fetchall()
            admins(cfg, conn, chat, ctx.now())
            data = load(conn, chat)
        wrote = {_plain(p["who"]) for p in people}
        silent = [p["name"] or p["ids"][0] for p in data.get("participants") or []
                  if p.get("name") and _plain(p["name"]) not in wrote and "vinci" not in _plain(p["name"])]
        return {"mensajes_total": total["n"], "desde": total["a"], "hasta": total["b"],
                "personas_en_el_grupo": len(data.get("participants") or []) or None,
                "quien_escribe": [{"persona": p["who"], "mensajes": p["n"], "ultimo": (p["last"] or "")[:10]} for p in people],
                "nunca_escribieron_por_nombre": silent[:40],
                "ultimos": [_line(r, tz) for r in reversed(rows)]}

    def group_update(args):
        chat = ctx.group()
        changes = args.get("changes") or []
        if not isinstance(changes, list) or not changes:
            raise GroupError("«changes» es una lista de {kind, value}.")
        for c in changes:
            if not isinstance(c, dict) or c.get("kind") not in CHANGE_KINDS or not str(c.get("value") or "").strip():
                raise GroupError(f"cada cambio lleva «kind» ({', '.join(CHANGE_KINDS)}) y «value».")
        now = ctx.now()
        with connect(cfg) as conn:
            data = load(conn, chat)
            free = [c for c in changes if c["kind"] in FREE_KINDS]
            gated = [c for c in changes if c["kind"] not in FREE_KINDS]
            done = [_apply(data, c, "Vinci", now) for c in free]
            admin = is_admin(cfg, conn, chat, ctx.sender, now)
            if gated and admin:
                done += [_apply(data, c, ctx.sender_name or "un admin", now) for c in gated]
            save(conn, chat, data)
        if gated and not admin:
            who = ctx.sender_name or "Alguien"
            question = f"{who} propone: " + "; ".join(describe(c) for c in gated)
            send_poll(cfg, chat, f"¿Aplico esto? {question}"[:255], ["✅ Sí, aplícalo", "❌ No"],
                      {"kind": "decide", "who": "admins", "changes": gated, "proposer_name": who}, now)
            return {"hecho": done, "propuesta": question,
                    "message": "No es admin: mandé una encuesta al grupo donde solo cuenta el voto de un admin. Dilo "
                               "en una línea, nombrando a los admins si los sabes."}
        return {"hecho": done, "message": "Guardado. Dilo en una línea."}

    def group_ask(args):
        chat = ctx.group()
        options = [str(o).strip()[:100] for o in args.get("options") or [] if str(o).strip()]
        if not 2 <= len(options) <= MAX_OPTIONS or len(set(options)) != len(options):
            raise GroupError(f"una encuesta lleva de 2 a {MAX_OPTIONS} opciones distintas.")
        question = str(args.get("question") or "").strip()
        if not question:
            raise GroupError("falta «question».")
        kind = "tally" if args.get("kind") == "tally" else "decide"
        send_poll(cfg, chat, question, options, {"kind": kind, "who": "admins" if args.get("who") == "admins" else "anyone",
                                                 "action": str(args.get("action") or "")[:500]}, ctx.now())
        return {"message": "Encuesta enviada. No repitas las opciones en tu mensaje."
                           + (" Cuando alguien decida, te llega como un turno nuevo." if kind == "decide" else "")}

    def _person(conn, chat: str, who: str) -> tuple[str, str]:
        number = re.sub(r"\D", "", who)
        if len(number) >= 8:
            return number, who
        want = _plain(who)
        rows = conn.execute("SELECT id, name FROM people WHERE chat = ? ORDER BY last_at DESC", (chat,)).fetchall()
        hit = [r for r in rows if want and want in _plain(r["name"])]
        if not hit:
            data = load(conn, chat)
            parts = [p for p in data.get("participants") or [] if want and want in _plain(p.get("name") or "")]
            if parts:
                return parts[0]["ids"][0], parts[0]["name"]
            raise GroupError(f"no sé quién es «{who}» en este grupo: todavía no le he visto escribir.")
        if len({r["id"] for r in hit}) > 1:
            raise GroupError(f"hay varios «{who}»: " + ", ".join(sorted({r['name'] for r in hit})) + ". ¿Cuál?")
        return hit[0]["id"], hit[0]["name"]

    def _jid(person_id: str) -> str:
        return f"{person_id}@lid" if len(person_id) >= 15 and not person_id.startswith("593") else f"{person_id}@s.whatsapp.net"

    def group_page(args):
        chat = ctx.group()
        now = ctx.now()
        with connect(cfg) as conn:
            data = load(conn, chat)
            if args.get("kind") == "config":
                if not data["roles"]:
                    raise GroupError("primero propone tus cargos con group_update role_propose.")
                admins(cfg, conn, chat, now)
                data = load(conn, chat)
                targets = [p for p in data.get("participants") or [] if p.get("admin")] or \
                    [{"ids": data.get("added_by") or [], "name": ""}]
                targets = [t for t in targets if t["ids"]]
                if not targets:
                    raise GroupError("no sé quién es admin de este grupo.")
                from espol_bot import relay
                sent = []
                for t in targets[:5]:
                    pid = next((i for i in t["ids"] if not (len(i) >= 15 and not i.startswith("593"))), t["ids"][0])
                    box = relay.issue(cfg, "group", pid, PAGE_TTL, now, {"chat": chat, "name": t.get("name") or ""})
                    url = f"{page_base(cfg)}#d={encode(config_page(cfg, data, box))}"
                    text = (f"Para «{data.get('name') or 'tu grupo'}»: aquí prendes o apagas mis cargos, me agregas "
                            "otros y me corriges lo que entendí mal.")
                    _bridge_post(cfg, "send-url-button", {"chatId": _jid(pid), "text": text,
                                                          "buttonText": "⚙️ Elegir mis cargos", "url": url}) or \
                        _bridge_post(cfg, "send", {"chatId": _jid(pid), "message": f"{text}\n\n{url}"})
                    note_sent(cfg, _jid(pid), text, now)
                    sent.append(t.get("name") or pid)
                return {"enviada_a": sent, "message": "La página de cargos le llegó por privado a "
                        + ", ".join(sent) + ". Dilo en el grupo en una línea."}
            title = str(args.get("title") or "").strip()
            if not title:
                raise GroupError("falta «title».")
            page = {"k": "page", "g": data.get("name") or "", "c": data.get("color") or DEFAULT_COLOR, "t": title[:120],
                    "i": str(args.get("intro") or "")[:1000], "s": clean_sections(args.get("sections"))}
            url = f"{page_base(cfg)}#d={encode(page)}"
            target, label = chat, None
            if args.get("to"):
                pid, label = _person(conn, chat, str(args["to"]))
                target = _jid(pid)
        button = str(args.get("button") or f"📄 {title}")[:20]
        text = str(args.get("text") or title)[:1000]
        if not _bridge_post(cfg, "send-url-button", {"chatId": target, "text": text, "buttonText": button, "url": url}):
            _bridge_post(cfg, "send", {"chatId": target, "message": f"{text}\n\n{url}"})
        note_sent(cfg, target, f"{text} [página: {title}]", now)
        return {"message": (f"La página le llegó por privado a {label}. Dilo en una línea." if label else
                            "La página ya está en el grupo como un botón. No repitas su contenido; di en una línea qué "
                            "trae.")}

    def group_dm(args):
        chat = ctx.group()
        text = str(args.get("text") or "").strip()
        if not text:
            raise GroupError("falta «text».")
        with connect(cfg) as conn:
            pid, name = _person(conn, chat, str(args.get("person") or ""))
            data = load(conn, chat)
        jid = _jid(pid)
        send(cfg, jid, f"(Desde «{data.get('name') or 'el grupo'}») {text}", ctx.now())
        return {"message": f"Le escribí por privado a {name}. En el grupo di solo que le escribiste, sin el contenido."}

    def group_relay(args):
        chat = ctx.group()
        target, text = _plain(args.get("target") or ""), str(args.get("text") or "").strip()
        if not target or not text:
            raise GroupError("faltan «target» y «text».")
        with connect(cfg) as conn:
            mine_chats = set(groups_of(conn, ctx.sender)) - {chat}
            options = {c: load(conn, c) for c in mine_chats}
            source = load(conn, chat)
        hits = [c for c, d in options.items() if target in _plain(d.get("name") or "") and not d.get("left_at")]
        if not hits:
            names = [d.get("name") for d in options.values() if d.get("name")]
            raise GroupError("no estoy en un grupo con ese nombre donde también estés tú"
                             + (f". Los tuyos: {', '.join(names)}." if names else "."))
        if len(hits) > 1:
            raise GroupError("varios grupos se llaman así: " + ", ".join(options[c].get("name") for c in hits))
        send(cfg, hits[0], f"📣 Aviso desde «{source.get('name') or 'otro grupo'}», de {ctx.sender_name or 'alguien'}:\n{text}",
             ctx.now())
        return {"message": f"Aviso enviado a «{options[hits[0]].get('name')}». Confírmalo en una línea."}

    def group_remind(args):
        chat = ctx.group()
        from aula_core import Aula
        from espol_bot import conversation, store
        aula = Aula(cfg.core)
        try:
            conn = store.ensure(aula.conn)
            key = f"whatsapp:{chat}"
            if args.get("action") == "remove":
                if not conversation.remove_reminder(conn, key, int(args.get("reminder_id") or 0)):
                    raise GroupError("no hay un recordatorio pendiente con ese id.")
                done = "Borrado."
            else:
                moments = []
                for v in args.get("at") or []:
                    try:
                        at = datetime.fromisoformat(str(v).strip().replace(" ", "T"))
                    except ValueError:
                        raise GroupError(f"«{v}» no es una fecha YYYY-MM-DD HH:MM.") from None
                    moments.append(at if at.tzinfo else at.replace(tzinfo=cfg.core.tz))
                try:
                    added = conversation.add_reminders(conn, key, str(args.get("text") or ""), moments, ctx.now())
                except conversation.NoteError as exc:
                    raise GroupError(str(exc)) from None
                done = "Programado para el " + " y el ".join(timefmt.human(r["remind_at"], cfg.core.tz) for r in added)
            pending = conversation.reminders(conn, key)
            conn.commit()
        finally:
            aula.close()
        return {"pendientes": [{**r, "remind_at": timefmt.human(r["remind_at"], cfg.core.tz)} for r in pending],
                "message": done + ". Dilo así."}

    def my_groups(args):
        return mine(cfg, ctx.sender, ctx.now())

    text = {"type": "string"}
    return [
        Tool("group_history", HISTORY, group_history,
             {"query": text, "person": text, "days": {"type": "number"}, "limit": {"type": "integer"}}),
        Tool("group_update", UPDATE, group_update,
             {"changes": {"type": "array", "items": {"type": "object", "properties": {
                 "kind": {"type": "string", "enum": list(CHANGE_KINDS)}, "value": text, "note": text},
                 "required": ["kind", "value"]}}}, ["changes"], read_only=False),
        Tool("group_ask", ASK, group_ask,
             {"question": text, "options": {"type": "array", "items": text},
              "kind": {"type": "string", "enum": ["decide", "tally"]}, "who": {"type": "string", "enum": ["anyone", "admins"]},
              "action": text}, ["question", "options"], read_only=False),
        Tool("group_page", PAGE, group_page,
             {"kind": {"type": "string", "enum": ["config", "page"]}, "title": text, "intro": text, "text": text,
              "button": text, "to": text, "sections": {"type": "array", "items": {"type": "object"}}},
             ["kind"], read_only=False),
        Tool("group_dm", DM, group_dm, {"person": text, "text": text}, ["person", "text"], read_only=False),
        Tool("group_relay", RELAY, group_relay, {"target": text, "text": text}, ["target", "text"], read_only=False),
        Tool("group_remind", REMIND, group_remind,
             {"action": {"type": "string", "enum": ["add", "remove"]}, "text": text,
              "at": {"type": "array", "items": text}, "reminder_id": {"type": "integer"}}, read_only=False),
        Tool("my_groups", MINE, my_groups, {}),
    ]


def mine_tool(cfg: BotConfig, ids_of, now_of) -> Tool:
    """my_groups for a student's own Vinci: their private chat gathers their groups too."""
    return Tool("my_groups", MINE, lambda args: mine(cfg, ids_of(), now_of()), {})


def is_export(file_name: str) -> bool:
    return bool(EXPORT_NAME.search(file_name or ""))

