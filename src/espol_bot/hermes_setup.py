"""Creates or updates the Hermes profiles of Vinci and of every subject bot. Idempotent.

Only touches `~/.hermes/profiles/<vinci>/` and `~/.hermes/profiles/<vinci>-<código>/`
(plus the `~/.local/bin/<vinci>` alias Hermes creates for Vinci's profile). It never
reads or writes the default profile's config, `.env`, skills, or cron jobs.

Mechanics, checked against Hermes Agent 2026.9 (docs under ~/.hermes/hermes-agent/website/docs):
- `hermes profile create <name> --no-skills` makes `~/.hermes/profiles/<name>`; `hermes -p
  <name> ...` scopes config, cron and gateway commands to it. `profile rename` keeps memory.
- One host gateway (the default profile's) serves every profile, each with its own
  Telegram token; a `gateway.parked` file in a profile takes it offline and excludes
  its cron jobs from the ticks.
- Tools: `platform_toolsets.<platform>` lists what each platform may use and
  `agent.disabled_toolsets` removes toolsets everywhere, after everything else; a
  MCP server in `mcp_servers:` becomes the `mcp-<server>` toolset (tools
  `mcp__<server>__<tool>`), and a plugin's tool its own toolset (ver_pagina: `vinci-paginas`, the one
  way a tool's image reaches the model). Tool Search is turned off so the model sees exactly that list.
  `skills.auto_load` pins a skill fully loaded in every chat session (a cron agent run only loads the
  skills its job names with `--skill`), but Hermes ignores
  it unless the agent has one of the skills toolset's tools (skills_list, skill_view, skill_manage), so
  every bot gets that toolset. Its skill_manage writes files under the bot's own profile `skills/`.
  Every skill in a profile's `skills/` is also a slash command in its Telegram chat: the `quiz` skill is
  `/quiz <tema>`, whose text reaches the model with the skill. The shared gateway builds each bot's command
  menu from the default profile's skills, so the plugin sets a menu for the captain's chat that lists /quiz.
- Cron: `--no-agent` jobs run a script with zero model calls; an agent job with
  `--script` runs the script first and skips the model when its last line is
  `{"wakeAgent": false}`. `timezone` sets the zone cron expressions use. The ticker checks
  once a minute and plans a job's next run from when its last run ended, so `every 1m` misses
  the next check and runs every 2 minutes (`every 30m`, every 31); a cron expression keeps the
  clock, and its optional sixth field is seconds.
- Plugins in a profile's `plugins/` load only when named in `plugins.enabled`. A running gateway
  looks for a profile's plugins once, as soon as `profile create` announces it (before setup
  installs any), and again only on its `reload-plugins` control-socket verb, which `hermes plugins
  enable` sends; setup sends it itself after installing the plugin, before the bot's token.
- `compression.threshold_tokens` caps when a chat gets summarized (default 256K); a running
  gateway rebuilds its cached agent when it changes, so it applies at the next message.
- A profile's first message ever gets an onboarding note; `onboarding.profile_build: off` makes it a
  plain introduction instead of an offer to build a profile of the user.
- Telegram updates that arrive while a bot is not served yet are dropped when the gateway starts
  serving it, unless `platforms.telegram.extra.drop_pending_on_cold_boot` is false.

Each bot sets its own Telegram profile photo from the party (characters.py; setMyProfilePhoto,
Bot API 9.4) and a subject bot its name, just its subject («Estadística», setMyName), with its
own token, so neither BotFather nor the manager bot is involved and an existing bot is renamed
in place.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import yaml

from aula_core.config import (
    REPO_ROOT,
    ConfigError,
    config_path,
    load_secret_values,
    secrets_path,
    update_secret_values,
)
from espol_bot import characters, herramientas, maintenance_service, materias, mcp_shared, poll_service, quiz, skill_check
from espol_bot.config import (
    BLOCKED_TOOLSETS,
    CAPTAIN_SECRETS,
    DEFAULT_TELEGRAM_API,
    BotConfig,
    TelegramSecrets,
    captain_id,
    hermes_root,
    token_key,
    whatsapp_settings,
)
from espol_bot.telegram import Telegram, TelegramError

MARKER = "Generado por setup.sh de espol-academic-bot"
LEGACY_PROFILE = "espol"
PLUGIN = "vinci-botones"
SKILLS_CATEGORY = "vinci"
TEMPLATES = REPO_ROOT / "hermes"

# `skills` is what makes skills.auto_load pin each bot's own skill (see the docstring).
# tts: Vinci answers with a voice note when the student asks for one (text_to_speech).
VINCI_TOOLSETS = ["web", "memory", "session_search", "clarify", "skills", "mcp-vinci", "vinci-paginas", "tts"]
VINCI_BLOCKED = [t for t in BLOCKED_TOOLSETS if t not in VINCI_TOOLSETS]
# Vinci in any WhatsApp group (groups.py): no memory nor past-chat search, which would carry one group's talk into
# another; skills yes, so what it learns to do serves every group; delegation runs long work in the background while
# it keeps answering, and cronjob lets it schedule its own work for a group.
GROUPS_TOOLSETS = ["web", "clarify", "skills", "mcp-groups", "tts", "delegation", "cronjob"]
GROUPS_BLOCKED = [t for t in BLOCKED_TOOLSETS if t not in GROUPS_TOOLSETS] + ["memory", "session_search"]
GROUPS_PLUGIN = "vinci-groups"
# The coding agent behind «agreguemos esta funcionalidad» (dev.py): run from the CLI only, never on a chat.
DEV_TOOLSETS = ["terminal", "file", "web", "code_execution", "todo"]
SUBJECT_TOOLSETS = ["memory", "session_search", "clarify", "skills", "mcp-materia", "vinci-paginas"]
APPROVALS_DENY = ["*secrets.env*", "*CANVAS_TOKEN*", "*api/v1*"]
# Hermes tools (besides the MCP ones in herramientas.GUEST_TOOLS) someone in a WhatsApp group other than the
# captain may use: the web and reading skills. Not memory or skill_manage: what a guest says must never become
# something Vinci remembers or does for the captain. Not session_search: it reads the captain's private chats too.
GUEST_HERMES_TOOLS = ["web_search", "web_extract", "skills_list", "skill_view", "clarify"]
WHATSAPP_ROUTE_PREFIX = "vinci-whatsapp-"
WHATSAPP_PLUGIN = "vinci-whatsapp"
# The voice of a spoken answer: Edge TTS (free) with an Ecuadorian voice.
VOICE = {"tts": {"provider": "edge", "edge": {"voice": "es-EC-LuisNeural"}}}
GROUP_IDLE_SECONDS = 4 * 3600  # a group's conversation starts over after this long without a message
TELEGRAM_ENV = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USERS", "TELEGRAM_HOME_CHANNEL")
# Set in the Docker image: every profile's tools come from the one `espol-bot mcp-http` (mcp_shared.py), not a stdio
# process each. Without it (setup.sh on a PC), stdio as before.
SHARED_MCP_ENV = "VINCI_MCP_URL"
MCP_TRANSPORT_KEYS = {"stdio": ("command", "args", "env"), "http": ("url", "headers")}
# The model's API key (and Groq's, for voice notes) in the Docker image comes from the container's environment
# (Coolify), but a multiplexed gateway reads each profile's secrets from that profile's .env only: setup copies it.
MODEL_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "ZAI_API_KEY",
              "KIMI_API_KEY", "DASHSCOPE_API_KEY", "GROQ_API_KEY")


def find_hermes(explicit: str | None) -> str:
    for candidate in (explicit, os.environ.get("HERMES_BIN"), str(Path.home() / ".local/bin/hermes"),
                      shutil.which("hermes")):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise ConfigError("No encuentro el comando hermes. ¿Está instalado Hermes Agent en ~/.local/bin/hermes?")


def _deep_merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _section(parent: dict, key: str) -> dict:
    """parent[key] as a dict to write into; Hermes' own config.yaml has empty sections (`gateway:` is None)."""
    if not isinstance(parent.get(key), dict):
        parent[key] = {}
    return parent[key]


def _write_if_changed(path: Path, text: str, mode: int | None = None) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    changed = not path.exists() or path.read_text(encoding="utf-8") != text
    if changed:
        path.write_text(text, encoding="utf-8")
    if mode is not None:
        os.chmod(path, mode)
    return changed


def poll_schedule(minutes: int, summary_minute: int) -> str:
    """Every `minutes` on the clock, half a period away from the daily summary, which polls Canvas itself.
    A period that does not divide the hour stays a Hermes interval (a minute late each run)."""
    if 60 % minutes:
        return f"every {minutes}m"
    first = (summary_minute + minutes // 2) % minutes
    return ",".join(map(str, range(first, 60, minutes))) + " * * * *"


def _join_ni(names: list[str]) -> str:
    """«web, terminal ni archivos»."""
    return f"{', '.join(names[:-1])} ni {names[-1]}" if len(names) > 1 else "".join(names)


CHANNEL_BLOCK_RE = re.compile(r"^<!-- solo (telegram|whatsapp) -->\n(.*?)^<!-- fin -->\n?", re.S | re.M)


def _render(template: Path, values: dict[str, str], *, telegram: bool | None = None) -> str:
    """The template with its values; with `telegram`, only the «<!-- solo telegram/whatsapp -->» blocks of that
    channel (Vinci's SOUL.md and SKILL.md: with Telegram off, no subject bots to speak of)."""
    text = template.read_text(encoding="utf-8")
    if telegram is not None:
        keep = "telegram" if telegram else "whatsapp"
        text = CHANNEL_BLOCK_RE.sub(lambda m: m[2] if m[1] == keep else "", text)
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def upsert_env(path: Path, values: dict[str, str]) -> bool:
    return update_secret_values(values, path=path)


class Setup:
    """One provisioning run: the shared facts (hermes binary, paths, captain) plus the steps."""

    def __init__(self, cfg: BotConfig, *, hermes_bin: str | None = None):
        self.cfg = cfg
        self.hermes = find_hermes(hermes_bin)
        self.root = hermes_root()
        self.bin_dir = Path(sys.prefix) / "bin"
        self.bot_bin = self.bin_dir / "espol-bot"
        if not self.bot_bin.exists():
            raise ConfigError(f"Falta {self.bot_bin}; corre ./setup.sh para instalar las dependencias.")
        self.configured: list[tuple[str, str]] = []  # (profile, its pinned skill) for check_skills
        self.secrets = load_secret_values()
        self.whatsapp = whatsapp_settings(self.secrets)
        if not cfg.telegram and self.whatsapp is None:
            raise ConfigError("[channels] telegram = false necesita WHATSAPP_CAPTAIN en secrets.env")
        # Without Telegram the captain's Telegram id is only kept, if he has one, for when he turns it back on
        self.captain = captain_id(self.secrets) if cfg.telegram else self.secrets.get("TELEGRAM_USER_ID", "")
        guests = {**{f"mcp__vinci__{name}": sorted(args) for name, args in herramientas.GUEST_TOOLS.items()},
                  **{name: [] for name in GUEST_HERMES_TOOLS}}
        self.values = {"BOT": str(self.bot_bin), "CONFIG": str(config_path()), "SECRETS": str(secrets_path()),
                       "MARKER": MARKER, "USER_ID": self.captain, "MINUTOS": str(cfg.brief_minutes),
                       "VINCI": cfg.hermes_profile, "HERMES": self.hermes, "HERMES_ROOT": str(self.root),
                       # Whose Vinci a profile is, on WhatsApp: the captain's number here, a friend's in theirs.
                       "WHATSAPP_OWNER": self.whatsapp.captain if self.whatsapp else "",
                       "GUEST_TOOLS": json.dumps(guests, sort_keys=True),
                       # A friend's profile points the same code at its own folder (amigos.env); empty here.
                       "DATA_DIR": "", "AMIGO": "", "ENV_EXTRA": ""}

    # -- plumbing -------------------------------------------------------------------------

    def profile_dir(self, name: str) -> Path:
        return self.root / "profiles" / name

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "HERMES_HOME"}
        if os.environ.get("VINCI_HERMES_ROOT"):  # the Docker image: Hermes' root is the volume, not ~/.hermes
            env["HERMES_HOME"] = str(self.root)
        proc = subprocess.run([self.hermes, *args], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if check and proc.returncode != 0:
            raise ConfigError(f"`hermes {' '.join(args)}` falló:\n{proc.stdout}\n{proc.stderr}".strip())
        return proc

    def ensure_profile(self, name: str, description: str, *, alias: bool) -> Path:
        profile = self.profile_dir(name)
        if profile.is_dir():
            print(f"• Perfil de Hermes «{name}» ya existe: lo actualizo.")
        else:
            self.run("profile", "create", name, "--no-skills", *([] if alias else ["--no-alias"]),
                     "--description", description)
            print(f"• Perfil de Hermes «{name}» creado en {profile}")
        return profile

    def managed_config(self, profile: Path, managed: dict, *, plugins: list[str] | None = None) -> bool:
        config_file = profile / "config.yaml"
        current = yaml.safe_load(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
        current = current if isinstance(current, dict) else {}
        keys = {k: os.environ[k] for k in MODEL_KEYS if os.environ.get(k)}
        if "model" in managed and keys and os.environ.get("VINCI_HERMES_ROOT"):
            upsert_env(profile / ".env", keys)
        self._mcp_transport(profile, managed)
        merged = _deep_merge(copy.deepcopy(current), managed)
        for name, entry in (managed.get("mcp_servers") or {}).items():  # nothing left of the other transport
            for key in MCP_TRANSPORT_KEYS["http" if "command" in entry else "stdio"]:
                merged["mcp_servers"][name].pop(key, None)
        if "model" in managed:
            # `hermes profile create` seeds OpenRouter's base_url, which would send any other provider's calls there.
            merged["model"].pop("base_url", None)
        if plugins:
            section = _section(merged, "plugins")
            enabled = section.get("enabled") if isinstance(section.get("enabled"), list) else []
            section["enabled"] = enabled + [p for p in plugins if p not in enabled]
        if merged == current and config_file.exists():  # Hermes may re-serialize the file: compare values
            return False
        return _write_if_changed(config_file, yaml.safe_dump(merged, allow_unicode=True, sort_keys=False))

    @staticmethod
    def _mcp_transport(profile: Path, managed: dict) -> None:
        """With SHARED_MCP_ENV, the profile's stdio entry becomes its spec for the shared server plus the URL and
        token Hermes reaches it with; without it, a spec left from before is removed, and its token with it."""
        base = os.environ.get(SHARED_MCP_ENV)
        for entry in (managed.get("mcp_servers") or {}).values():
            if not base:
                mcp_shared.drop_spec(profile)
                continue
            token = mcp_shared.write_spec(profile, entry.pop("args")[1:], entry.pop("env"))
            del entry["command"]
            entry.update(url=mcp_shared.url_for(base, profile.name), headers={"Authorization": f"Bearer {token}"})

    def toolset_switches(self, code: str | None, toolsets: list[str], blocked: list[str],
                         label: str) -> tuple[list[str], list[str]]:
        """The bot's toolsets and blocked list once the captain's [hermes.herramientas] switches are applied."""
        extra = self.cfg.extra_toolsets(code)
        if extra:
            print(f"• {label}: herramientas extra activadas en config.toml: {', '.join(extra)} (riesgos en docs/guia/privacidad.md)")
        return toolsets + [t for t in extra if t not in toolsets], [t for t in blocked if t not in extra]

    def _closed(self, code: str | None, files: str) -> list[str]:
        """Which of web (subject bots only), terminal and file the bot still lacks, named for the prompts."""
        extra = set(self.cfg.extra_toolsets(code))
        wanted = (*([("web", "web")] if code else []), ("terminal", "terminal"), (files, "file"))
        return [name for name, toolset in wanted if toolset not in extra]

    def _closed_note(self, code: str | None) -> str:
        closed = self._closed(code, "archivos")
        return f"; sin {' ni '.join(closed)}" if closed else ""

    def _tool_limits(self, code: str | None) -> dict[str, str]:
        """The SOUL.md and SKILL.md lines that deny a tool, so a tool switched on is never denied to the model.

        With every switch at its default they render exactly the text the templates used to hardcode."""
        closed = self._closed(code, "archivos del computador")
        denied = _join_ni(closed)
        if code:
            only = (" (solo los adjuntos que te manda por Telegram y los\n  enlaces públicos del aula)"
                    if "archivos del computador" in closed else "")
            skill = f"- Sin {denied}{only}.\n" if closed else ""
            soul = f"No tienes {_join_ni(self._closed(code, 'acceso a archivos del computador'))}. " if closed else ""
            return {"SIN_HERRAMIENTAS": soul, "LIMITE_HERRAMIENTAS": skill}
        extra = self.cfg.extra_toolsets(None)
        if not extra:
            soul = ("No tienes terminal ni acceso a archivos del computador, y no los necesitas: tus herramientas son\n"
                    "  las de Vinci (`mcp__vinci__*`), la búsqueda web, tu memoria y la voz.")
        else:
            lacking = self._closed(None, "acceso a archivos del computador")
            soul = ((f"No tienes {_join_ni(lacking)}. " if lacking else "")
                    + "Tus herramientas son las de Vinci (`mcp__vinci__*`), la búsqueda web, tu memoria, la voz y las que el "
                    f"estudiante activó en config.toml ({', '.join(extra)}).")
        skill = f"- Sin {denied}; no leas" if closed else "- No leas"
        return {"SIN_HERRAMIENTAS": soul, "LIMITE_HERRAMIENTAS": skill}

    def base_config(self, toolsets: list[str], blocked: list[str], mcp_name: str, mcp_args: list[str],
                    skill: str) -> dict:
        managed = {
            "model": {"provider": self.cfg.hermes_provider, "default": self.cfg.hermes_model},
            "timezone": str(self.cfg.core.tz),
            "platform_toolsets": {"telegram": toolsets, "whatsapp": toolsets, "cli": toolsets,
                                  "cron": [t for t in toolsets if t not in ("clarify", "session_search", "tts")]},
            "agent": {"disabled_toolsets": blocked},
            "tools": {"tool_search": {"enabled": "off"}},
            "skills": {"auto_load": [skill], "project_discovery": False},
            # Hermes' own default is half the model's window. The fixed prompt and the tools already weigh ~40K
            # and a summary frees only 10-20K, so a low trigger summarizes again every question or two.
            "compression": {"threshold_tokens": self.cfg.summarize_at_tokens},
            "mcp_servers": {mcp_name: {
                "command": str(self.bot_bin), "args": ["mcp", *mcp_args],
                "env": {"AULA_CONFIG": self.values["CONFIG"], "AULA_SECRETS": self.values["SECRETS"],
                        "VINCI_HERMES_ROOT": self.values["HERMES_ROOT"]},
                "timeout": 180, "tools": {"resources": False, "prompts": False},
            }},
            "approvals": {"deny": APPROVALS_DENY},
            # Only the captain (TELEGRAM_ALLOWED_USERS): anyone else gets silence, not a pairing code.
            "unauthorized_dm_behavior": "ignore",
            # Hermes' WhatsApp default posts a line per tool call («⚙️ mcp__vinci__semana…»); Telegram's is off.
            # Hermes' warnings («Context is over the compression threshold… Run /new») are English and for an operator,
            # not a student: in a WhatsApp group the whole group reads them.
            # Hermes dates only a chat's first day: a chat open for a week answered «mañana» from that day.
            "gateway": {"message_timestamps": {"enabled": True}},
            # A message sent mid-turn interrupts it in silence: no «↪ Redirected current run» nor first-time tip.
            "display": {"suppress_warning_notifications": True, "busy_ack_enabled": False,
                        "platforms": {"whatsapp": {"tool_progress": "off", "busy_ack_detail": False}}},
            # Voice notes are in Spanish (Hermes' Whisper hint defaults to English).
            "stt": {"language": "es"},
            **copy.deepcopy(VOICE),
            # No generic «shall I build a profile of you?» in a bot's first reply: each bot knows its job.
            "onboarding": {"profile_build": "off"},
            # By default the gateway drops what a bot got while it was not serving it: whatever the captain sent
            # during a restart, or a new bot's first /start (it serves a new bot a minute after it is created).
            "platforms": {"telegram": {"extra": {"drop_pending_on_cold_boot": False}}},
        }
        if self.cfg.telegram_api != DEFAULT_TELEGRAM_API:
            # A local Bot API server (or the E2E test's stand-in) for Hermes' own Telegram client and
            # the MCP server too.
            managed["platforms"]["telegram"]["extra"].update(base_url=f"{self.cfg.telegram_api}/bot",
                                                             base_file_url=f"{self.cfg.telegram_api}/file/bot")
            managed["mcp_servers"][mcp_name]["env"]["ESPOL_TELEGRAM_API_BASE"] = self.cfg.telegram_api
        return managed

    def telegram_env(self, profile: Path, token: str) -> bool:
        return upsert_env(profile / ".env", {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_ALLOWED_USERS": self.captain,
                                             "TELEGRAM_HOME_CHANNEL": self.captain})

    def jobs(self, name: str) -> list[dict]:
        jobs_file = self.profile_dir(name) / "cron" / "jobs.json"
        return json.loads(jobs_file.read_text(encoding="utf-8")).get("jobs", []) if jobs_file.exists() else []

    def reconcile_job(self, name: str, job_name: str, schedule: str, script: str, *, no_agent: bool,
                      prompt: str | None = None, skills: tuple[str, ...] = (), enabled: bool = True,
                      deliver: str | None = None) -> None:
        # without Telegram a failing job's output stays in Hermes' cron output; `espol-bot doctor` reports it
        deliver = deliver or (f"telegram:{self.captain}" if self.cfg.telegram else "local")
        existing = [j for j in self.jobs(name) if j.get("name") == job_name]
        if not existing:
            self.run("-p", name, "cron", "create", schedule, *([prompt] if prompt else []), "--script", script,
                     "--deliver", deliver, "--name", job_name, *(["--no-agent"] if no_agent else []),
                     *[arg for skill in skills for arg in ("--skill", skill)],
                     *([] if enabled else ["--paused", "--paused-reason", "materia archivada"]))
            print(f"• cron «{job_name}» creado ({schedule})")
            return
        job = existing[0]
        current_schedule = (job.get("schedule") or {}).get("display") or job.get("schedule_display")
        wanted = (schedule, script, deliver, no_agent, prompt or "", list(skills))
        have = (current_schedule, job.get("script"), job.get("deliver"), bool(job.get("no_agent")),
                job.get("prompt") or "", list(job.get("skills") or []))
        changes = []
        if have != wanted:
            self.run("-p", name, "cron", "edit", job["id"], "--schedule", schedule, "--script", script,
                     "--deliver", deliver, "--no-agent" if no_agent else "--agent",
                     *(["--prompt", prompt] if prompt else []),
                     *([arg for skill in skills for arg in ("--skill", skill)] if skills else ["--clear-skills"]))
            changes.append("actualizado")
        if enabled and job.get("enabled") is False:
            self.run("-p", name, "cron", "resume", job["id"])
            changes.append("reanudado")
        elif not enabled and job.get("enabled") is not False:
            self.run("-p", name, "cron", "pause", job["id"])
            changes.append("pausado")
        print(f"• cron «{job_name}» {' y '.join(changes) or 'sin cambios'} ({schedule})")
        for extra in existing[1:]:
            self.run("-p", name, "cron", "remove", extra["id"])
            print(f"  · quité un «{job_name}» duplicado")

    def remove_jobs(self, name: str, job_names: tuple[str, ...]) -> None:
        for job in self.jobs(name):
            if job.get("name") in job_names:
                self.run("-p", name, "cron", "remove", job["id"])
                print(f"• cron viejo «{job['name']}» quitado")

    def telegram_profile(self, profile: Path, token: str, character: characters.Character, label: str,
                         name: str | None = None) -> None:
        """Sets the bot's Telegram photo (its avatar from the party) and, for a subject bot, its name, with its
        own token. A stamp records what was set on which bot, so a rerun calls Telegram only when the
        wanted name or photo changes, and a name or photo the captain later changed by hand stays."""
        stamp_file = profile / "telegram-profile.json"
        bot_id = token.split(":", 1)[0]
        try:
            stamp = json.loads(stamp_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stamp = {}
        stamp = stamp if isinstance(stamp, dict) and stamp.get("bot") == bot_id else {"bot": bot_id}
        telegram = Telegram(TelegramSecrets(token, self.captain), api=self.cfg.telegram_api)
        retry = "Lo intento de nuevo la próxima vez que corras ./setup.sh"
        if name is not None:
            if stamp.get("name") == name:
                print(f"• {label}: nombre en Telegram sin cambios")
            else:
                try:
                    if telegram.my_name() != name:
                        telegram.set_my_name(name)
                    stamp["name"] = name
                    print(f"• {label}: su nombre en Telegram quedó «{name}»")
                except TelegramError as exc:
                    print(f"⚠ No pude ponerle el nombre «{name}» en Telegram ({exc}). {retry}, o cámbialo tú en "
                          "@BotFather con /setname.")
        if character.avatar is None:
            print(f"• {label}: sin foto propia en la party; su foto de Telegram queda como está")
        else:
            photo = character.avatar.read_bytes()
            digest = hashlib.sha256(photo).hexdigest()
            if stamp.get("photo") == digest:
                print(f"• Foto de perfil de {label} sin cambios ({character.avatar.name})")
            else:
                try:
                    telegram.set_profile_photo(photo)
                    stamp["photo"] = digest
                    print(f"• Foto de perfil de {label} puesta ({character.avatar.name})")
                except TelegramError as exc:
                    print(f"⚠ No pude ponerle su foto a {label} ({exc}). {retry}, o pónsela tú en @BotFather con "
                          f"/setuserpic ({character.avatar}).")
        _write_if_changed(stamp_file, json.dumps(stamp, ensure_ascii=False) + "\n")

    def set_parked(self, name: str, parked: bool, why: str = "materia archivada (pídele a Vinci reactivarla)") -> bool:
        marker = self.profile_dir(name) / "gateway.parked"
        if parked and not marker.exists():
            marker.write_text(f"{MARKER}: {why}\n", encoding="utf-8")
            return True
        if not parked and marker.exists() and MARKER in marker.read_text(encoding="utf-8", errors="replace"):
            marker.unlink()
            return True
        return False

    # -- Vinci --------------------------------------------------------------------------

    def migrate_legacy(self) -> None:
        """The pre-Vinci bot lived in the `espol` profile: rename it so Vinci keeps its memory."""
        name, legacy = self.cfg.hermes_profile, self.profile_dir(LEGACY_PROFILE)
        if name == LEGACY_PROFILE or not legacy.is_dir() or self.profile_dir(name).exists():
            return
        soul = legacy / "SOUL.md"
        if not soul.exists() or MARKER not in soul.read_text(encoding="utf-8", errors="replace"):
            return  # somebody else's profile called espol: leave it alone
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        unit = config_home / "systemd" / "user" / f"hermes-gateway-{LEGACY_PROFILE}.service"
        if unit.exists():
            raise ConfigError(
                f"Antes de convertir el bot «{LEGACY_PROFILE}» en Vinci, apaga su servicio viejo:\n"
                f"  {LEGACY_PROFILE} gateway stop && {LEGACY_PROFILE} gateway uninstall\n"
                "y vuelve a correr ./setup.sh (desde ahora un solo gateway de Hermes atiende a todos tus bots).")
        self.run("profile", "rename", LEGACY_PROFILE, name)
        print(f"• Perfil «{LEGACY_PROFILE}» renombrado a «{name}»: Vinci conserva la memoria y las conversaciones "
              "del bot académico.")

    def vinci(self) -> None:
        name = self.cfg.hermes_profile
        token = self.secrets.get(token_key(), "")
        if not token and self.cfg.telegram:
            raise ConfigError("Falta TELEGRAM_BOT_TOKEN (el bot de Vinci) en secrets.env")
        self.migrate_legacy()
        profile = self.ensure_profile(name, "Vinci: tu bot principal de ESPOL (avisos del aula, consultas generales, "
                                            "reparte cosas a los bots de cada materia).", alias=True)
        toolsets, blocked = self.toolset_switches(None, VINCI_TOOLSETS, VINCI_BLOCKED, "Vinci")
        managed = self.base_config(toolsets, blocked, "vinci", ["vinci", "--hermes-home", str(profile)], "vinci")
        changed = self.managed_config(profile, managed, plugins=[PLUGIN])
        self.configured.append((name, "vinci"))
        print(f"• config.yaml {'actualizado' if changed else 'sin cambios'} (modelo {self.cfg.hermes_model}, "
              f"zona {self.cfg.core.tz}; herramientas: búsqueda web, memoria, skills y las de Vinci"
              f"{self._closed_note(None)})")
        if self.cfg.telegram:
            changed = self.telegram_env(profile, token)
            print(f"• .env de Vinci {'actualizado' if changed else 'sin cambios'} (Telegram solo para tu ID)")
        else:  # the token stays in secrets.env: telegram = true brings the bot back
            changed = update_secret_values({}, remove=TELEGRAM_ENV, path=profile / ".env")
            print(f"• Telegram apagado ([channels] telegram = false): Vinci te habla solo por WhatsApp"
                  f"{' (token quitado de su perfil)' if changed else ''}")

        party = "\n".join(f"- «{characters.bot_name(code, c.subject or code)}»: {c.subject} ({code})"
                          for code, c in characters.party().items())
        values = {**self.values, "PROFILE_HOME": str(profile), "PARTY": party, "CODIGO": "",
                  **self._tool_limits(None)}
        telegram = self.cfg.telegram
        changed = _write_if_changed(profile / "SOUL.md", _render(TEMPLATES / "vinci" / "SOUL.md", values,
                                                                 telegram=telegram))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "vinci" / "SKILL.md",
                                     _render(TEMPLATES / "vinci" / "SKILL.md", values, telegram=telegram))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "quiz" / "SKILL.md",
                                     _render(TEMPLATES / "vinci" / "quiz" / "SKILL.md", values))
        for script, command in {"vinci-sondeo.sh": "sondeo", "vinci-resumen.sh": "resumen",
                                "vinci-mantenimiento.sh": "mantenimiento", "vinci-apuntes.sh": "notes",
                                "vinci-agenda.sh": "agenda"}.items():
            changed |= _write_if_changed(profile / "scripts" / script,
                                         _render(TEMPLATES / "cron-script.sh", {**values, "COMMAND": command}), 0o755)
        plugin_changed = self._install_plugin(profile, values)
        if plugin_changed:
            self._reload_gateway_plugins(profile)
        changed |= plugin_changed | self._drop_legacy_files(profile)
        print(f"• SOUL.md, skills vinci y quiz, plugin de botones y scripts de cron {'instalados' if changed else 'sin cambios'}")
        if self.cfg.telegram:
            self.telegram_profile(profile, token, characters.vinci(), "Vinci")

        self.remove_jobs(name, ("espol-sondeo", "espol-resumen"))
        if poll_service.enabled():  # the container's s6 service polls every aula, one at a time, outside the gateway
            self.remove_jobs(name, ("vinci-sondeo", "vinci-resumen"))
        else:
            self.reconcile_job(name, "vinci-sondeo",
                               poll_schedule(self.cfg.poll_minutes, self.cfg.summary_time.minute),
                               "vinci-sondeo.sh", no_agent=True)
            self.reconcile_job(name, "vinci-resumen",
                               f"{self.cfg.summary_time.minute} {self.cfg.summary_time.hour} * * *",
                               "vinci-resumen.sh", no_agent=True)
        if maintenance_service.enabled():  # the container's s6 service renews every chain, outside the gateway
            self.remove_jobs(name, ("vinci-mantenimiento",))
        else:
            self.reconcile_job(name, "vinci-mantenimiento", "2,12,22,32,42,52 * * * *",
                               "vinci-mantenimiento.sh", no_agent=True)
        self.reconcile_job(name, "vinci-apuntes", "* * * * *", "vinci-apuntes.sh", no_agent=True)
        if self.cfg.telegram:
            self.remove_jobs(name, ("vinci-agenda",))
        else:  # the briefs and class notes the subject bots wrote, into the captain's WhatsApp chat (agenda.run_vinci)
            self.reconcile_job(name, "vinci-agenda", "* * * * * */30", "vinci-agenda.sh", no_agent=True,
                               deliver="local")

    def groups(self) -> None:
        """Vinci as one more member of any WhatsApp group (groups.py): one profile, one conversation per group."""
        from espol_bot import groups
        profile = self.ensure_profile(groups.PROFILE, "Vinci en cualquier grupo de WhatsApp: un miembro más del grupo.",
                                      alias=False)
        managed = self.base_config(GROUPS_TOOLSETS, GROUPS_BLOCKED, "groups",
                                   ["groups", "--hermes-home", str(profile)], "groups")
        changed = self.managed_config(profile, managed, plugins=[GROUPS_PLUGIN])
        values = {**self.values, "PROFILE_HOME": str(profile)}
        changed |= _write_if_changed(profile / "SOUL.md", _render(TEMPLATES / "groups" / "SOUL.md", values))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "groups" / "SKILL.md",
                                     _render(TEMPLATES / "groups" / "SKILL.md", values))
        plugin_changed = False
        for plugin_file in sorted((TEMPLATES / "plugins" / GROUPS_PLUGIN).glob("*.*")):
            plugin_changed |= _write_if_changed(profile / "plugins" / GROUPS_PLUGIN / plugin_file.name,
                                                _render(plugin_file, values))
        if plugin_changed:
            self._reload_gateway_plugins(profile)
        self.configured.append((groups.PROFILE, "groups"))
        print(f"• Vinci en los grupos (perfil «{groups.PROFILE}») {'actualizado' if changed | plugin_changed else 'sin cambios'}")

    def dev(self) -> None:
        """The captain's coding agent (dev.py): a profile with terminal and files, reached only by `espol-bot dev run`."""
        from espol_bot import dev
        profile = self.ensure_profile(dev.PROFILE, "Vinci programando cambios a sí mismo, a pedido del capitán.",
                                      alias=False)
        managed = {"model": {"provider": self.cfg.hermes_provider, "default": self.cfg.hermes_model},
                   "timezone": str(self.cfg.core.tz),
                   "platform_toolsets": {"cli": DEV_TOOLSETS},
                   "agent": {"disabled_toolsets": [t for t in BLOCKED_TOOLSETS if t not in DEV_TOOLSETS]},
                   "approvals": {"deny": APPROVALS_DENY}, "onboarding": {"profile_build": "off"}}
        changed = self.managed_config(profile, managed)
        changed |= _write_if_changed(profile / "SOUL.md", _render(TEMPLATES / "dev" / "SOUL.md", self.values))
        print(f"• El programador de Vinci (perfil «{dev.PROFILE}») {'actualizado' if changed else 'sin cambios'}")

    def _whatsapp_bridge(self) -> Path | None:
        """Vinci's launcher next to Hermes' bridge.js (hermes/whatsapp/vinci-bridge.js: bridge.js plus the route for
        URL buttons), which the gateway then starts instead; None when Hermes' bridge is not installed yet."""
        from espol_bot import whatsapp
        try:
            bridge_dir = whatsapp.bridge_dir()
        except ConfigError:
            return None
        for name in ("vinci-bridge.js", "url_button.js", "vinci_groups.js"):
            _write_if_changed(bridge_dir / name, (TEMPLATES / "whatsapp" / name).read_text(encoding="utf-8"))
        return bridge_dir / "vinci-bridge.js"

    def whatsapp_session(self) -> Path:
        return self.root / "platforms" / "whatsapp" / "session"

    def whatsapp_on(self) -> None:
        """Vinci on WhatsApp. Hermes' WhatsApp bridge belongs to the default profile (one number for the whole
        gateway), so this is the one step that writes the default profile: its .env (who may write), its
        config.yaml (a route per sender: the captain to Vinci, each friend to their own Vinci) and its plugin
        vinci-whatsapp, which sorts every WhatsApp message before Hermes does (hermes/plugins/vinci-whatsapp)."""
        wa = self.whatsapp
        if wa is None:
            return
        from espol_bot import amigos
        friends = amigos.active(self.cfg)
        paired = (self.whatsapp_session() / "creds.json").exists()
        env = {"WHATSAPP_MODE": "bot", "WHATSAPP_ALLOWED_USERS": ",".join([wa.captain, *(f.numero for f in friends)]),
               "WHATSAPP_HOME_CHANNEL": wa.captain,
               # Every group reaches the plugin, which answers only in the groups the captain turned on; only a
               # mention of Vinci gets that far, the rest of a group's talk stays in the bridge. Hermes accepts an
               # open group policy only with allow-all: the plugin drops strangers, and the catch-all route below
               # sends any it missed to Vinci's guest tools, never to the default profile.
               "WHATSAPP_GROUP_POLICY": "open", "WHATSAPP_ALLOW_ALL_USERS": "true", "WHATSAPP_REQUIRE_MENTION": "true"}
        if paired:  # enabled without a session, every gateway start would wait on a bridge that only shows a QR
            env["WHATSAPP_ENABLED"] = "true"
        changed = update_secret_values(env, remove=("WHATSAPP_GROUP_ALLOWED_USERS",), path=self.root / ".env")

        config_file = self.root / "config.yaml"
        current = yaml.safe_load(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
        current = current if isinstance(current, dict) else {}
        merged = copy.deepcopy(current)
        gateway = _section(merged, "gateway")
        gateway["multiplex_profiles"] = True
        # One conversation per group in the groups profile, whoever writes (groups.session_key).
        merged["group_sessions_per_user"] = False
        gateway["message_timestamps"] = {"enabled": True}
        routes = [r for r in gateway.get("profile_routes") or []
                  if not str((r or {}).get("name", "")).startswith(WHATSAPP_ROUTE_PREFIX)]
        for key, number, profile in [("captain", wa.captain, self.cfg.hermes_profile),
                                     *((f.slug, f.numero, amigos.profile_name(f)) for f in friends)]:
            routes += self._whatsapp_routes(f"{WHATSAPP_ROUTE_PREFIX}{key}", number, profile)
        routes.append({"name": f"{WHATSAPP_ROUTE_PREFIX}others", "platform": "whatsapp",
                       "profile": self.cfg.hermes_profile})
        gateway["profile_routes"] = routes
        section = _section(merged, "whatsapp")
        section.pop("group_allowed_chats", None)  # groups are the plugin's now
        section.update({
            "reply_prefix": "",
            "unauthorized_dm_behavior": "ignore",
            # «vinci, …» or «@vinci …» typed by hand also counts, not only a mention picked from the list. A voice
            # note cannot mention anyone: the bridge's text for one lets it through, and the plugin hears it. A vote
            # on a group quiz reaches Hermes as the option's text, which starts with 🇦 🇧 🇨 🇩; one on a card to join
            # an aula group, with 👥.
            "mention_patterns": [r"(?<![\w@])@?vinci\w*\b", r"^\[(?:ptt|audio) received\]$",
                                 f"^[{quiz.GROUP_LETTERS}] ", "^👥 "],
        })
        test = self.cfg.core.raw.get("test") or {}
        if test.get("whatsapp_puente"):  # E2E: the stand-in bridge already running on its own port
            section["bridge_port"] = int(str(test["whatsapp_puente"]).rsplit(":", 1)[1])
            section["bridge_script"] = str(test["whatsapp_script"])
        else:
            launcher = self._whatsapp_bridge()
            if launcher is not None:
                section["bridge_script"] = str(launcher)
            else:
                section.pop("bridge_script", None)
        # The plugin hears audio in the gateway, which may read the stt settings here: Spanish, as in each Vinci.
        # busy_ack_enabled is read once per gateway, from this root config. The voice too, in case the gateway reads it
        # here: without it Hermes speaks with an English one.
        _deep_merge(merged, {"display": {"suppress_warning_notifications": True, "busy_ack_enabled": False,
                                         "platforms": {"whatsapp": {"tool_progress": "off", "busy_ack_detail": False}}},
                             "stt": {"language": "es"}, **copy.deepcopy(VOICE)})
        plugins = _section(merged, "plugins")
        enabled = plugins.get("enabled") if isinstance(plugins.get("enabled"), list) else []
        plugins["enabled"] = enabled + [p for p in [WHATSAPP_PLUGIN] if p not in enabled]
        # The plugin puts a queued turn (the brief before a class, a question the Académico's sign-in held back) in
        # its Vinci session: an older Hermes lets only the default profile's plugins inject, a recent one only the
        # session's own profile's (below).
        injection = {"plugins": {"entries": {WHATSAPP_PLUGIN: {"allow_gateway_injection": True}}}}
        _deep_merge(merged, copy.deepcopy(injection))
        if merged != current:
            changed |= _write_if_changed(config_file, yaml.safe_dump(merged, allow_unicode=True, sort_keys=False))

        from espol_bot import relay
        mailboxes = relay.registry_path(self.cfg)
        changed |= relay.set_url(mailboxes, self.secrets.get("WHATSAPP_RELAY_URL", "").rstrip("/"))
        values = {**self.values, "CAPTAIN": wa.captain, "REGISTRY": str(amigos.registry_path(self.cfg)),
                  "GROUPS": str(amigos.groups_path(self.cfg)), "BRIDGE": self.cfg.whatsapp_bridge,
                  "SESSION": str(self.whatsapp_session()),
                  "GROUP_IDLE": str(int(test.get("whatsapp_grupo_inactivo_segundos") or GROUP_IDLE_SECONDS))}
        # The gateway runs pre_gateway_dispatch with the plugins of the profile the sender is routed to, so the
        # plugin goes in every profile a WhatsApp route reaches, plus the default for anything unrouted.
        from espol_bot import groups
        routed = [self.profile_dir(self.cfg.hermes_profile), *(self.profile_dir(amigos.profile_name(f)) for f in friends),
                  self.profile_dir(groups.PROFILE)]
        for home in [self.root, *routed]:
            if home != self.root:
                changed |= self._share_whatsapp_ids(home)
            plugin_changed = home != self.root and self.managed_config(home, copy.deepcopy(injection),
                                                                         plugins=[WHATSAPP_PLUGIN])
            # only the default profile's copy polls the relay: one poller, in the process that owns the bridge
            own = {**values, "RELAY": str(mailboxes) if home == self.root else ""}
            for plugin_file in sorted((TEMPLATES / "plugins" / WHATSAPP_PLUGIN).glob("*.*")):
                plugin_changed |= _write_if_changed(home / "plugins" / WHATSAPP_PLUGIN / plugin_file.name,
                                                    _render(plugin_file, own))
            if plugin_changed:
                self._reload_gateway_plugins(home)
            changed |= plugin_changed
        who = f"tu chat y {len(friends)} amigo{'s' if len(friends) != 1 else ''}" if friends else "tu chat"
        print(f"• WhatsApp: {who} y los grupos que actives {'(actualizado)' if changed else '(sin cambios)'}")
        if not paired:
            print("⚠ WhatsApp: el número de Vinci no está vinculado. Corre `.venv/bin/espol-bot whatsapp-vincular "
                  "<número>` y vuelve a correr ./setup.sh.")
        elif changed:
            print("  Reinicia el gateway para que lo tome: hermes gateway restart")

    def _share_whatsapp_ids(self, profile: Path) -> bool:
        """The bridge's lid-mapping files, seen from a routed profile. Hermes keys a chat that arrives by its LID
        under the profile's home during the turn and under the default home in the adapter; without the files there
        the two keys differ and the adapter drops every message a plugin injects (the Académico's held question)."""
        link = profile / "platforms" / "whatsapp" / "session"
        target = self.whatsapp_session()
        if link.is_symlink():
            if link.readlink() == target:
                return False
            link.unlink()
        elif link.is_dir():
            if any(link.iterdir()):  # not ours to remove
                print(f"⚠ WhatsApp: {link} ya tiene archivos; no lo enlazo a la sesión del puente")
                return False
            link.rmdir()
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)
        return True

    def _whatsapp_routes(self, name: str, number: str, profile: str) -> list[dict]:
        """One person's routes. Hermes compares a route's user_id with the sender as the bridge gives it: the
        phone JID, or the LID when WhatsApp hides the number (known once the session saw it). In a private
        chat, the chat_id route matches either form."""
        senders = [f"{number}@s.whatsapp.net"]
        try:
            lid = json.loads((self.whatsapp_session() / f"lid-mapping-{number}.json").read_text(encoding="utf-8"))
            senders += [f"{str(lid).split('@')[0]}@lid"] if str(lid).strip() else []
        except (OSError, ValueError):
            pass
        return [*({"name": name, "platform": "whatsapp", "user_id": s, "profile": profile} for s in senders),
                {"name": name, "platform": "whatsapp", "chat_id": number, "profile": profile}]

    def friend(self, friend) -> None:
        """A friend's own Vinci (amigos.py): a profile like Vinci's, over the friend's folder, answering on WhatsApp
        only; its poll, token renewal and 7:00 summary write to the friend's chat through the bridge."""
        from espol_bot import amigos
        name = amigos.profile_name(friend)
        profile = self.ensure_profile(name, f"El Vinci de {friend.nombre}: su aula de ESPOL por WhatsApp.", alias=False)
        env = amigos.env(self.cfg, friend)
        toolsets, blocked = VINCI_TOOLSETS, VINCI_BLOCKED
        managed = self.base_config(toolsets, blocked, "vinci", ["amigo", "--hermes-home", str(profile)], "amigo")
        managed["mcp_servers"]["vinci"]["env"].update(env)
        if os.environ.get("AULA_NOW"):  # the E2E's clock: Hermes serves a friend's new Vinci before the test can patch it
            managed["mcp_servers"]["vinci"]["env"]["AULA_NOW"] = os.environ["AULA_NOW"]
        changed = self.managed_config(profile, managed, plugins=[PLUGIN])
        self.configured.append((name, "amigo"))
        extra = "".join(f"export {key}='{env[key]}'\n" for key in ("AULA_DATA_DIR", "ESPOL_AMIGO", CAPTAIN_SECRETS))
        values = {**self.values, "PROFILE_HOME": str(profile), "NOMBRE": friend.nombre, "CODIGO": "",
                  "SECRETS": env["AULA_SECRETS"], "DATA_DIR": env["AULA_DATA_DIR"], "AMIGO": friend.slug,
                  "WHATSAPP_OWNER": friend.numero, "ENV_EXTRA": extra}
        changed |= _write_if_changed(profile / "SOUL.md", _render(TEMPLATES / "amigo" / "SOUL.md", values))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "amigo" / "SKILL.md",
                                     _render(TEMPLATES / "amigo" / "SKILL.md", values))
        for script, command in {"amigo-sondeo.sh": "sondeo", "amigo-resumen.sh": "resumen",
                                "amigo-mantenimiento.sh": "mantenimiento"}.items():
            changed |= _write_if_changed(profile / "scripts" / script,
                                         _render(TEMPLATES / "cron-script.sh", {**values, "COMMAND": command}), 0o755)
        plugin_changed = self._install_plugin(profile, values)
        if plugin_changed:
            self._reload_gateway_plugins(profile)
        print(f"• Vinci de {friend.nombre}: {'instalado' if changed | plugin_changed else 'sin cambios'}")
        if poll_service.enabled():
            self.remove_jobs(name, ("amigo-sondeo", "amigo-resumen"))
        else:
            self.reconcile_job(name, "amigo-sondeo",
                               poll_schedule(self.cfg.poll_minutes, self.cfg.summary_time.minute),
                               "amigo-sondeo.sh", no_agent=True, deliver="local")
            self.reconcile_job(name, "amigo-resumen",
                               f"{self.cfg.summary_time.minute} {self.cfg.summary_time.hour} * * *",
                               "amigo-resumen.sh", no_agent=True, deliver="local")
        if maintenance_service.enabled():
            self.remove_jobs(name, ("amigo-mantenimiento",))
        else:
            self.reconcile_job(name, "amigo-mantenimiento", "2,12,22,32,42,52 * * * *", "amigo-mantenimiento.sh",
                               no_agent=True, deliver="local")

    def drop_friend(self, friend) -> None:
        from espol_bot import amigos
        name = amigos.profile_name(friend)
        if self.profile_dir(name).is_dir():
            (self.profile_dir(name) / "gateway.parked").touch()  # the running gateway lets it go first
            self.run("profile", "delete", "-y", name)
            print(f"• Vinci de {friend.nombre}: perfil borrado")

    @staticmethod
    def _install_plugin(profile: Path, values: dict[str, str]) -> bool:
        changed = False
        for plugin_file in sorted((TEMPLATES / "plugins" / PLUGIN).glob("*.*")):
            changed |= _write_if_changed(profile / "plugins" / PLUGIN / plugin_file.name, _render(plugin_file, values))
        return changed

    def _reload_gateway_plugins(self, profile: Path) -> None:
        """Has a running gateway load the profile's plugins now, like `hermes plugins enable` does (that command
        also runs Hermes' package-manager admission, which can refuse on an install without its lock file)."""
        sock = self.root / "gateway.sock"
        pointer = self.root / "gateway.sock.path"  # where Hermes puts it when the path is too long for a socket
        if not sock.exists() and pointer.is_file():
            sock = Path(pointer.read_text(encoding="utf-8-sig").strip())
        if not sock.exists():
            return  # no gateway running: it finds the plugin when it starts
        request = {"verb": "reload-plugins", "id": 1, "protocol": 1, "params": {"home": str(profile)}}
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(30)
                conn.connect(str(sock))
                conn.sendall(json.dumps(request).encode() + b"\n")
                answer = json.loads(conn.makefile("rb").readline() or b"{}")
        except (OSError, ValueError) as exc:
            answer = {"error": str(exc)}
        if not (answer.get("ok") and (answer.get("result") or {}).get("reloaded")):
            print(f"⚠ El gateway de Hermes no cargó el plugin de {profile.name} ({answer.get('error') or answer}); "
                  "reinícialo: hermes gateway stop && hermes gateway start")

    @staticmethod
    def _drop_legacy_files(profile: Path) -> bool:
        changed = False
        old_skill = profile / "skills" / "espol" / "espol-academico" / "SKILL.md"
        if old_skill.exists() and MARKER in old_skill.read_text(encoding="utf-8", errors="replace"):
            shutil.rmtree(old_skill.parent)
            changed = True
        for script in ("espol-sondeo.sh", "espol-resumen.sh"):
            path = profile / "scripts" / script
            if path.exists() and MARKER in path.read_text(encoding="utf-8", errors="replace"):
                path.unlink()
                changed = True
        return changed

    # -- subject bots ---------------------------------------------------------------------

    def subject(self, subject: materias.Subject) -> None:
        name = self.cfg.subject_profile(subject.code)
        if not self.cfg.telegram:  # its profile, memory and notebook stay; Vinci does its work on WhatsApp
            if self.profile_dir(name).is_dir() and self.set_parked(name, True, "Telegram apagado ([channels] telegram)"):
                print(f"• {subject.display}: apagado con Telegram (gateway.parked); Vinci lleva su materia")
            return
        token = self.secrets.get(token_key(subject.code), "")
        if not token:
            print(f"• {subject.display}: falta su token ({token_key(subject.code)}); créalo desde Vinci (pídele «arma mi equipo»).")
            return
        if token == self.secrets.get(token_key()):
            raise ConfigError(f"{subject.display} usa el mismo token que Vinci; cada bot necesita el suyo.")
        profile = self.ensure_profile(name, f"El bot de la materia {subject.name} ({subject.code}).", alias=False)
        toolsets, blocked = self.toolset_switches(subject.code, SUBJECT_TOOLSETS, BLOCKED_TOOLSETS + ["web", "search"],
                                                  subject.display)
        managed = self.base_config(toolsets, blocked, "materia",
                                   ["materia", "--curso", subject.code, "--hermes-home", str(profile)], "vinci-materia")
        managed["cron"] = {"wrap_response": False}
        changed = self.managed_config(profile, managed, plugins=[PLUGIN])
        self.configured.append((name, "vinci-materia"))
        values = {**self.values, "NOMBRE": subject.name, "CODIGO": subject.code, "BOT_NOMBRE": subject.display,
                  "PROFILE_HOME": str(profile), **self._tool_limits(subject.code)}
        changed |= _write_if_changed(profile / "SOUL.md", _render(TEMPLATES / "materia" / "SOUL.md", values))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "vinci-materia" / "SKILL.md",
                                     _render(TEMPLATES / "materia" / "SKILL.md", values))
        changed |= _write_if_changed(profile / "skills" / SKILLS_CATEGORY / "quiz" / "SKILL.md",
                                     _render(TEMPLATES / "materia" / "quiz" / "SKILL.md", values))
        if self._install_plugin(profile, values):
            changed = True
            self._reload_gateway_plugins(profile)
        # The token last: the gateway connects the bot once its .env has one, and the /start the captain may
        # have sent already must find the plugin loaded.
        changed |= self.telegram_env(profile, token)
        changed |= _write_if_changed(profile / "scripts" / "vinci-agenda.sh", _render(
            TEMPLATES / "cron-script.sh", {**values, "COMMAND": f"agenda --curso {subject.code}"}), 0o755)
        print(f"• {subject.display}: config, .env, SOUL.md, skill, plugin y agenda {'instalados' if changed else 'sin cambios'}"
              f" (solo su materia, su cuaderno y sus skills{self._closed_note(subject.code)})")
        self.telegram_profile(profile, token, characters.for_subject(subject.code), subject.display,
                              name=subject.display)
        prompt = (f"Eres el bot de la materia {subject.name} ({subject.code}). El script de tu "
                  "agenda (arriba) te dice qué hacer ahora: el brief antes de una clase o algo que Vinci te pasó. "
                  "Sigue sus instrucciones; tu respuesta final le llega al estudiante en tu chat de Telegram.")
        active = subject.state == "activa"
        # Due every half minute (a sixth field is seconds) and run at each once-a-minute check. `* * * * *` would
        # skip a minute whenever a run ends just past the mark, and every other minute for good if the gateway's
        # check falls in a minute's last second.
        self.reconcile_job(name, "vinci-agenda", "* * * * * */30", "vinci-agenda.sh", no_agent=False,
                           prompt=prompt, skills=("vinci-materia",), enabled=active)
        if self.set_parked(name, not active):
            print(f"• {subject.display}: {'archivada (gateway.parked)' if not active else 'reactivada'}")


    # -- install check --------------------------------------------------------------------

    def check_skills(self) -> bool:
        """False when a bot's SKILL does not reach the prompt a fresh session would store."""
        ok = True
        for name, skill in self.configured:
            profile = self.profile_dir(name)
            try:
                lines = skill_check.skill_lines(
                    (profile / "skills" / SKILLS_CATEGORY / skill / "SKILL.md").read_text(encoding="utf-8"),
                    (profile / "SOUL.md").read_text(encoding="utf-8"))
                found = skill_check.problems(skill_check.inspect_profile(self.hermes, profile), lines)
            except skill_check.Unavailable as exc:
                print(f"⚠ {name}: no pude revisar si su skill llega al modelo ({exc}).")
                continue
            except OSError as exc:
                found = [f"no leí su skill o su SOUL.md ({exc})"]
            if found:
                ok = False
                print(f"✗ {name}: su skill NO llega al modelo, así que el bot no sigue sus reglas:"
                      + "".join(f"\n    {line}" for line in found)
                      + f"\n  Arréglalo: vuelve a correr ./setup.sh y luego `hermes gateway restart`. Si sigue igual, "
                        f"revisa que `skills` no esté en agent.disabled_toolsets de {profile / 'config.yaml'}.")
            else:
                print(f"✓ {name}: su skill llega al modelo ({len(lines)} líneas en su prompt de Telegram)")
        return ok


def provision(cfg: BotConfig, *, hermes_bin: str | None = None) -> int:
    setup = Setup(cfg, hermes_bin=hermes_bin)
    setup.vinci()
    from espol_bot import amigos
    for friend in amigos.active(cfg):
        setup.friend(friend)
    if setup.whatsapp is not None:
        setup.groups()
        setup.dev()
    setup.whatsapp_on()
    subjects = materias.load(cfg.core)
    stray = sorted(set(cfg.subject_toolsets_by_code) - {s.code for s in subjects})
    if stray:
        print(f"⚠ [hermes.herramientas.por_materia] {', '.join(stray)} no es ninguna de tus materias en materias.toml; revisa el código.")
    for subject in subjects:
        if subject.state != "pendiente":
            setup.subject(subject)
    return 0 if setup.check_skills() else 1
