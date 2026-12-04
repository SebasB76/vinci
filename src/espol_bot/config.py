"""Bot-specific settings: [notificaciones], [clases], [notes] and [hermes] from config.toml, plus
the Telegram secrets. The core settings come from aula_core.config."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path

from aula_core.config import ConfigError, CoreConfig, load_config, load_secret_values, section

PROFILE_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
DEFAULT_TELEGRAM_API = "https://api.telegram.org"
DEFAULT_WHATSAPP_BRIDGE = "http://127.0.0.1:3000"  # Hermes' bridge.js listens there unless whatsapp.bridge_port says
# The /token Mini App (docs/token/ on GitHub Pages). It holds no secret: any install can use this copy.
DEFAULT_TOKEN_FORM_URL = "https://sebasb76.github.io/vinci/token/"
# The dashboard behind Vinci's menu button (docs/dashboard/). It holds no data: the snapshot rides in its URL.
DEFAULT_DASHBOARD_URL = "https://sebasb76.github.io/vinci/dashboard/"
# The grades page Vinci links to on WhatsApp (docs/notas/). Like the dashboard, its data rides in its URL.
DEFAULT_GRADES_URL = "https://sebasb76.github.io/vinci/notas/"
DEFAULT_ALBUM_URL = "https://sebasb76.github.io/vinci/album/"
# The study pages Vinci builds for a review or a long explanation (docs/repaso/); their content rides in the URL too.
DEFAULT_STUDY_URL = "https://sebasb76.github.io/vinci/repaso/"
# «Todo lo que hace Vinci» (docs/funciones/): every feature with an example; the news message and «¿qué puedes hacer?».
DEFAULT_FEATURES_URL = "https://sebasb76.github.io/vinci/funciones/"
# A friend's Vinci reads its own secrets.env; this points it at the captain's, which holds the album's ALBUM_ART_KEY.
CAPTAIN_SECRETS = "VINCI_CAPTAIN_SECRETS"
DEFAULT_PORTAL_URL = "https://www.academico.espol.edu.ec"
# The page where the student signs in to the Académico (docs/academico/). It keeps nothing: credentials leave it sealed.
DEFAULT_PORTAL_FORM_URL = "https://sebasb76.github.io/vinci/academico/"
# Removed everywhere, whatever a platform list says (Hermes applies this last).
BLOCKED_TOOLSETS = [
    "terminal", "file", "code_execution", "browser", "computer_use", "delegation", "cronjob", "kanban",
    "vision", "video", "image_gen", "video_gen", "tts", "todo", "connections", "homeassistant",
    "spotify", "x_search", "a2a",
]
# Blocked by default and switched on per bot in config.toml ([hermes.herramientas]); a subject bot also has
# web and search off.
SWITCHABLE_TOOLSETS = [*BLOCKED_TOOLSETS, "web", "search"]


def hermes_root() -> Path:
    """Hermes' home: ~/.hermes on a PC; the Docker image sets VINCI_HERMES_ROOT to its data volume, since HOME
    there is not where Hermes keeps its profiles."""
    return Path(os.environ.get("VINCI_HERMES_ROOT") or Path.home() / ".hermes")


@dataclass(frozen=True)
class BotConfig:
    core: CoreConfig
    poll_minutes: int
    reminder_hours: tuple[int, ...]
    summary_time: time
    max_messages_per_poll: int
    brief_minutes: int
    hermes_profile: str
    hermes_provider: str
    hermes_model: str
    telegram_api: str
    summarize_at_tokens: int = 80_000  # when Hermes summarizes a chat ([hermes] summarize_at_tokens)
    token_form_url: str = DEFAULT_TOKEN_FORM_URL
    dashboard_url: str = DEFAULT_DASHBOARD_URL  # empty: no dashboard, the chat keeps its usual menu button
    dashboard_page: str = DEFAULT_DASHBOARD_URL  # the same page, which /entregas links to on WhatsApp (a friend's too)
    grades_page: str = DEFAULT_GRADES_URL        # empty: no grades page
    album_page: str = DEFAULT_ALBUM_URL          # empty: no album, and no packs
    study_page: str = DEFAULT_STUDY_URL          # empty: no study pages
    features_page: str = DEFAULT_FEATURES_URL    # empty: no features page, and the news go without its button
    semester_end: date | None = None             # the last day of classes; None: the aula term's end
    classes_resume: date | None = None           # classes suspended until this day: no class notices nor briefs
    notes_folder: Path | None = None  # the captain's class notes (notes.py); None: not read
    notes_idle_minutes: int = 15
    vinci_toolsets: tuple[str, ...] = ()
    subject_toolsets: tuple[str, ...] = ()
    subject_toolsets_by_code: dict[str, tuple[str, ...]] = field(default_factory=dict)
    handwritten_subjects: tuple[str, ...] = ()  # codes whose assignments the captain does by hand and hands in as a PDF
    friend: str | None = None  # a friend's Vinci (amigos.py): its slug; None for the captain's own
    telegram: bool = True  # False: Vinci talks only on WhatsApp ([channels] telegram; a friend's Vinci always)
    open_signup: bool = False  # anyone who writes Vinci privately gets their own (amigos.signup)
    friend_cap: int = 40       # friends at most, pending ones included
    whatsapp_bridge: str = DEFAULT_WHATSAPP_BRIDGE  # Hermes' WhatsApp bridge, where a friend's alerts go out
    portal_url: str = DEFAULT_PORTAL_URL  # ESPOL's Académico (academic_portal.py)
    portal_form_url: str = DEFAULT_PORTAL_FORM_URL
    portal_login_minutes: int = 15

    def extra_toolsets(self, code: str | None) -> tuple[str, ...]:
        """Toolsets the captain switched on for Vinci (`code` None) or for one subject bot, in config.toml."""
        if code is None:
            return self.vinci_toolsets
        return (*self.subject_toolsets, *self.subject_toolsets_by_code.get(code.upper(), ()))

    def subject_profile(self, code: str) -> str:
        """Hermes profile of a subject bot: `vinci-estg1034` for Vinci's ESTG1034."""
        return f"{self.hermes_profile}-{code.lower()}"


@dataclass(frozen=True)
class TelegramSecrets:
    bot_token: str
    user_id: str


def load_bot_config(core: CoreConfig | None = None) -> BotConfig:
    core = core or load_config()
    notif = section(core.raw, "notificaciones")
    clases = section(core.raw, "clases")
    hermes = section(core.raw, "hermes")

    summary_raw = str(notif.get("resumen_diario", "07:00"))
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", summary_raw)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ConfigError(f"resumen_diario debe tener formato HH:MM, no {summary_raw!r}")

    poll_minutes = int(notif.get("intervalo_minutos", 30))
    if poll_minutes < 5:
        raise ConfigError("intervalo_minutos debe ser al menos 5 para no saturar el aula virtual")

    reminder_hours = tuple(sorted({int(h) for h in notif.get("recordatorios_horas", [24, 3])}, reverse=True))
    if any(h <= 0 for h in reminder_hours):
        raise ConfigError("recordatorios_horas solo admite números positivos")

    brief_minutes = int(clases.get("brief_minutos_antes", 30))
    if not 5 <= brief_minutes <= 180:
        raise ConfigError("brief_minutos_antes debe estar entre 5 y 180")
    resume_raw = clases.get("sin_clases_hasta") or None
    try:
        classes_resume = resume_raw if isinstance(resume_raw, date) or resume_raw is None \
            else date.fromisoformat(str(resume_raw))
    except ValueError:
        raise ConfigError(f"[clases] sin_clases_hasta debe ser una fecha AAAA-MM-DD, no {resume_raw!r}") from None

    profile = str(hermes.get("perfil", "vinci"))
    if not PROFILE_RE.fullmatch(profile) or profile == "default":
        raise ConfigError(f"perfil de Hermes inválido: {profile!r}")

    tools = section(hermes, "herramientas")
    by_code = section(tools, "por_materia")

    api = os.environ.get("ESPOL_TELEGRAM_API_BASE") or DEFAULT_TELEGRAM_API
    if not api.startswith(("https://", "http://")):
        raise ConfigError("ESPOL_TELEGRAM_API_BASE debe empezar con https://")

    handwritten = section(core.raw, "submissions").get("handwritten", [])
    if not isinstance(handwritten, list) or not all(isinstance(c, str) and c.strip() for c in handwritten):
        raise ConfigError('[submissions] handwritten debe ser una lista de códigos de materia, ej. ["ESTG1034"]')

    notes = section(core.raw, "notes")
    folder = str(notes.get("folder") or "").strip()
    idle = int(notes.get("idle_minutes", 15))
    if not 5 <= idle <= 240:
        raise ConfigError("[notes] idle_minutes debe estar entre 5 y 240")

    form_url = str(section(core.raw, "canvas").get("token_form_url") or DEFAULT_TOKEN_FORM_URL)
    if not form_url.startswith("https://"):
        raise ConfigError("canvas.token_form_url debe empezar con https:// (Telegram solo abre Mini Apps así)")

    dashboard = section(core.raw, "dashboard")
    dashboard_url = str(dashboard.get("url", DEFAULT_DASHBOARD_URL) or "")
    if dashboard_url and not dashboard_url.startswith("https://"):
        raise ConfigError("dashboard.url debe empezar con https:// (Telegram solo abre Mini Apps así)")
    grades_url = str(dashboard.get("grades_url", DEFAULT_GRADES_URL) or "")
    if grades_url and not grades_url.startswith("https://"):
        raise ConfigError("dashboard.grades_url debe empezar con https://")
    album_url = str(dashboard.get("album_url", DEFAULT_ALBUM_URL) or "")
    if album_url and not album_url.startswith("https://"):
        raise ConfigError("dashboard.album_url debe empezar con https://")
    study_url = str(dashboard.get("study_url", DEFAULT_STUDY_URL) or "")
    if study_url and not study_url.startswith("https://"):
        raise ConfigError("dashboard.study_url debe empezar con https://")
    features_url = str(dashboard.get("features_url", DEFAULT_FEATURES_URL) or "")
    if features_url and not features_url.startswith("https://"):
        raise ConfigError("dashboard.features_url debe empezar con https://")
    end_raw = dashboard.get("semester_end") or None
    try:
        semester_end = end_raw if isinstance(end_raw, date) or end_raw is None else date.fromisoformat(str(end_raw))
    except ValueError:
        raise ConfigError(f"dashboard.semester_end debe ser una fecha AAAA-MM-DD, no {end_raw!r}") from None

    portal = section(core.raw, "academic_portal")
    portal_url = str(portal.get("url") or DEFAULT_PORTAL_URL).rstrip("/")
    portal_form_url = str(portal.get("form_url") or DEFAULT_PORTAL_FORM_URL)
    if not portal_url.startswith("https://") or not portal_form_url.startswith("https://"):
        raise ConfigError("[academic_portal] url y form_url deben empezar con https://")
    login_minutes = int(portal.get("login_minutes", 15))
    if not 5 <= login_minutes <= 60:
        raise ConfigError("[academic_portal] login_minutes debe estar entre 5 y 60")

    summarize_at = hermes.get("summarize_at_tokens", 80_000)
    if not isinstance(summarize_at, int) or summarize_at < 50_000:
        raise ConfigError("[hermes] summarize_at_tokens debe ser un número de 50000 en adelante")

    friend = os.environ.get("ESPOL_AMIGO") or None
    telegram = section(core.raw, "channels").get("telegram", True)
    if not isinstance(telegram, bool):
        raise ConfigError("[channels] telegram debe ser true o false")
    telegram = telegram and not friend
    open_signup = section(core.raw, "channels").get("inscripcion_abierta", False)
    friend_cap = section(core.raw, "channels").get("cupo_amigos", 40)
    if not isinstance(open_signup, bool) or not isinstance(friend_cap, int) or friend_cap < 0:
        raise ConfigError("[channels] inscripcion_abierta debe ser true o false, y cupo_amigos un número de 0 en adelante")
    bridge = str(section(core.raw, "test").get("whatsapp_puente") or DEFAULT_WHATSAPP_BRIDGE).rstrip("/")

    return BotConfig(
        core=core,
        poll_minutes=poll_minutes,
        reminder_hours=reminder_hours,
        summary_time=time(int(match[1]), int(match[2])),
        max_messages_per_poll=max(1, int(notif.get("max_mensajes_por_sondeo", 8))),
        brief_minutes=brief_minutes,
        hermes_profile=profile,
        hermes_provider=str(hermes.get("proveedor", "anthropic")),
        hermes_model=str(hermes.get("modelo", "claude-sonnet-5-5")),
        summarize_at_tokens=summarize_at,
        telegram_api=api.rstrip("/"),
        token_form_url=form_url,
        # On WhatsApp only (a friend's Vinci too) there is no Telegram dashboard button; class notes are the captain's.
        dashboard_url=dashboard_url if telegram else "",
        dashboard_page=dashboard_url,
        grades_page=grades_url,
        album_page=album_url,
        study_page=study_url,
        features_page=features_url,
        semester_end=semester_end,
        classes_resume=classes_resume,
        notes_folder=Path(folder).expanduser() if folder and not friend else None,
        notes_idle_minutes=idle,
        vinci_toolsets=_names(tools.get("vinci", []), "vinci"),
        subject_toolsets=_names(tools.get("materias", []), "materias"),
        subject_toolsets_by_code={code.upper(): _names(names, f"por_materia.{code}") for code, names in by_code.items()},
        handwritten_subjects=tuple(c.strip().upper() for c in handwritten),
        friend=friend,
        telegram=telegram,
        open_signup=open_signup,
        friend_cap=friend_cap,
        whatsapp_bridge=bridge,
        portal_url=portal_url,
        portal_form_url=portal_form_url,
        portal_login_minutes=login_minutes,
    )


def _names(value: object, key: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError(f"[hermes.herramientas] {key} debe ser una lista de nombres de herramientas, ej. [\"terminal\"]")
    unknown = [v.strip() for v in value if v.strip() not in SWITCHABLE_TOOLSETS]
    if unknown:
        raise ConfigError(f"[hermes.herramientas] {key}: no conozco {', '.join(unknown)}. Las que se pueden activar: "
                          f"{', '.join(SWITCHABLE_TOOLSETS)}")
    return tuple(dict.fromkeys(v.strip() for v in value))


def captain_id(values: dict[str, str] | None = None) -> str:
    values = load_secret_values() if values is None else values
    user_id = values.get("TELEGRAM_USER_ID", "")
    if not user_id:
        raise ConfigError("Falta TELEGRAM_USER_ID en secrets.env")
    if not re.fullmatch(r"\d+", user_id):
        raise ConfigError("TELEGRAM_USER_ID debe ser tu ID numérico de Telegram (pídeselo a @userinfobot)")
    return user_id


@dataclass(frozen=True)
class WhatsApp:
    captain: str  # the captain's number, country code and no «+» (593…)


def whatsapp_settings(values: dict[str, str] | None = None) -> WhatsApp | None:
    """Vinci on WhatsApp, or None when secrets.env has no WHATSAPP_CAPTAIN (Telegram only). The groups and the
    friends live in the data folder (amigos.py): the captain changes them from the chat."""
    values = load_secret_values() if values is None else values
    captain = re.sub(r"[\s+-]", "", values.get("WHATSAPP_CAPTAIN", ""))
    if not captain:
        return None
    if not re.fullmatch(r"\d{8,15}", captain):
        raise ConfigError("WHATSAPP_CAPTAIN debe ser tu número de WhatsApp con el código de país y sin «+» "
                          "(en Ecuador: 593 y el número sin el 0 inicial)")
    return WhatsApp(captain)


def token_key(code: str | None = None) -> str:
    """secrets.env key of a bot token: Vinci's own, or one subject bot's."""
    return f"TELEGRAM_BOT_TOKEN_{code.upper()}" if code else "TELEGRAM_BOT_TOKEN"


def load_telegram_secrets(code: str | None = None) -> TelegramSecrets:
    """Vinci's bot token (or a subject bot's) plus the captain's user ID."""
    values = load_secret_values()
    key = token_key(code)
    token = values.get(key, "")
    if not token:
        raise ConfigError(f"Falta {key} en secrets.env")
    return TelegramSecrets(token, captain_id(values))
