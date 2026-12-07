"""«Agreguemos esta funcionalidad»: the captain asks his Vinci for a change to Vinci itself, and Vinci programs it.

Only the captain's Vinci has the tool (`program_feature`). It starts `espol-bot dev run` on its own, so the chat
goes on: a fresh clone of the repo, a branch, and a coding agent (the `builder` Hermes profile: terminal and files,
no WhatsApp, the repo's AGENTS.md as its rules) that writes the change and its docs. Then this module commits,
pushes, opens the PR, waits for the PR's checks (lint and the docs check) and sends the captain the PR with a poll:
«🚀 Mergear» merges it into main (botones `v1:d:<pr>:ok`), «🗑️ Descartar» closes it.

What it cannot do: deploy. Coolify builds main only when someone presses Redeploy, and its API is off for the whole
instance on purpose, so after the merge Vinci asks the captain for that click instead of pretending it is live.

The GitHub token (GITHUB_TOKEN in secrets.env) never reaches the agent: the clone's remote has no token, the
agent's env does not carry it, and Hermes' approvals deny reading secrets.env.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

from aula_core.config import ConfigError, load_secret_values
from espol_bot.config import BotConfig

log = logging.getLogger(__name__)

REPO = "SebasB76/vinci"
API = f"https://api.github.com/repos/{REPO}"
PROFILE = "builder"  # not vinci-*: those names are the parked subject bots
AGENT_TIMEOUT = 50 * 60
CHECKS_WAIT = 12 * 60
PR_FILE = ".vinci-pr.json"
PROMPT = """Eres el programador de Vinci y estás en una copia recién clonada de su repositorio, en una rama nueva.

El capitán (el dueño de Vinci) pidió esto por WhatsApp:

«{request}»

1. Lee AGENTS.md entero y sigue sus reglas: código y docs en inglés, español solo en lo que lee el usuario, sin
   pruebas unitarias, y cada doc que el cambio deja mal se corrige en el mismo cambio («Keep docs in sync»).
2. Busca en el código dónde vive lo que hay que cambiar y haz el cambio completo, sin versiones de juguete.
3. Corre `python3 scripts/docs_check.py` y arregla lo que marque. Si hay `ruff` (`python3 -m ruff check .`), córrelo.
4. Escribe {pr_file} con {{"title": "<conventional commit en inglés>", "body": "## What\\n<qué cambia, en inglés>\\n\\nDocs: <qué docs actualizaste>"}}.
5. No hagas commit, push ni PR: eso lo hago yo con tu {pr_file}. No toques secrets.env ni nada fuera de esta carpeta.

Al final, en dos líneas: qué cambiaste y qué no pudiste probar."""


class DevError(ConfigError):
    pass


def _token() -> str:
    token = load_secret_values().get("GITHUB_TOKEN", "").strip()
    if not token:
        raise DevError("no tengo GITHUB_TOKEN en secrets.env: sin él no puedo abrir el PR.")
    return token


def _gh(method: str, path: str, token: str, **kwargs) -> dict | list:
    resp = requests.request(method, f"{API}{path}", timeout=30, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"}, **kwargs)
    if resp.status_code >= 400:
        raise DevError(f"GitHub respondió {resp.status_code}: {resp.text[:200]}")
    return resp.json() if resp.content else {}


def workdir(cfg: BotConfig) -> Path:
    return cfg.core.data_dir / "dev"


def start(cfg: BotConfig, request: str, now: datetime) -> dict:
    """Starts the work in the background and returns at once: the chat goes on meanwhile."""
    request = " ".join(str(request or "").split())
    if len(request) < 8:
        raise DevError("dime qué funcionalidad quieres, en una o dos frases.")
    _token()
    folder = workdir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    job = folder / f"{now.strftime('%Y%m%d-%H%M%S')}.json"
    job.write_text(json.dumps({"request": request, "at": now.isoformat()}, ensure_ascii=False), encoding="utf-8")
    log_file = open(job.with_suffix(".log"), "ab")
    subprocess.Popen([sys.executable, "-m", "espol_bot", "dev", "run", str(job)],
                     stdout=log_file, stderr=log_file, stdin=subprocess.DEVNULL, start_new_session=True,
                     env={k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")})
    return {"message": "Empecé a programarlo en segundo plano. Dile en una línea que es código nuevo, que lo programas "
                       "tú y que le avisas cuando el PR esté listo (suele tomar de 15 a 40 minutos)."}


def _git(work: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=work, capture_output=True, text=True, timeout=300)
    if check and proc.returncode != 0:
        raise DevError(f"git {args[0]} falló: {proc.stderr.strip()[-300:]}")
    return proc.stdout


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:40].strip("-") or "change"


def run(cfg: BotConfig, job_path: Path) -> int:
    """The whole job: clone, agent, PR, checks, and the captain's message with the PR and its poll."""
    from espol_bot import amigos, whatsapp
    job = json.loads(job_path.read_text(encoding="utf-8"))
    request = job["request"]
    chat = whatsapp.WhatsApp(amigos.captain_number(cfg), cfg.whatsapp_bridge, polls=cfg.core.data_dir)
    try:
        token = _token()
        work = job_path.with_suffix("")
        branch = f"vinci/{job_path.stem}-{_slug(request)}"
        subprocess.run(["git", "clone", "--depth", "30", f"https://x-access-token:{token}@github.com/{REPO}.git",
                        str(work)], check=True, capture_output=True, timeout=600)
        _git(work, "remote", "set-url", "origin", f"https://github.com/{REPO}.git")  # the agent never sees the token
        _git(work, "checkout", "-b", branch)
        env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "PYTHONPATH", "PYTHONHOME")}
        hermes = os.environ.get("HERMES_BIN") or "hermes"
        agent = subprocess.run([hermes, "-p", PROFILE, "chat", "-q", PROMPT.format(request=request, pr_file=PR_FILE),
                                "--oneshot", "-Q", "--yolo", "--max-turns", "200"],
                               cwd=work, env={**env, "TERMINAL_CWD": str(work)}, capture_output=True, text=True,
                               timeout=AGENT_TIMEOUT)
        said = (agent.stdout or "").strip()[-600:]
        meta = {}
        try:
            meta = json.loads((work / PR_FILE).read_text(encoding="utf-8"))
            (work / PR_FILE).unlink()
        except (OSError, ValueError):
            pass
        if not _git(work, "status", "--porcelain").strip():
            chat.send(f"No logré programar «{request}»: el agente no dejó cambios.\n\n{said[-400:]}")
            return 1
        title = str(meta.get("title") or f"feat: {request[:60]}")[:120]
        body = str(meta.get("body") or f"## What\n{request}\n\nDocs: not checked") + "\n\nNot run end to end."
        _git(work, "add", "-A")
        _git(work, "-c", "user.name=Vinci", "-c", "user.email=vinci@users.noreply.github.com", "commit", "-m", title)
        _git(work, "push", f"https://x-access-token:{token}@github.com/{REPO}.git", f"HEAD:{branch}")
        pr = _gh("POST", "/pulls", token, json={"title": title, "head": branch, "base": "main", "body": body})
        checks = wait_checks(token, pr["head"]["sha"])
        verdict = {"success": "✅ pasaron", "failure": "❌ fallaron", "pending": "⏳ siguen corriendo"}[checks]
        chat.send_link(f"PR #{pr['number']} listo: «{title}». Las pruebas del PR {verdict}.\n\n{said[-500:]}",
                       {"text": "🔎 Ver el PR", "url": pr["html_url"]})
        chat.poll([("🚀 Mergear", f"v1:d:{pr['number']}:ok"), ("🗑️ Descartar", f"v1:d:{pr['number']}:no")],
                  "¿Lo subo a main?")
        return 0
    except (DevError, subprocess.SubprocessError, OSError, requests.RequestException, KeyError) as exc:
        log.exception("dev: %s", request)
        try:
            chat.send(f"⚠️ No pude terminar «{request}»: {exc}")
        except whatsapp.WhatsAppError:
            pass
        return 1


def wait_checks(token: str, sha: str) -> str:
    """success, failure or pending: the check runs on the PR's head, once they all finish or CHECKS_WAIT passes."""
    deadline = time.monotonic() + CHECKS_WAIT
    time.sleep(20)
    while True:
        runs = (_gh("GET", f"/commits/{sha}/check-runs", token) or {}).get("check_runs") or []
        if runs and all(r.get("status") == "completed" for r in runs):
            return "success" if all(r.get("conclusion") in ("success", "neutral", "skipped") for r in runs) else "failure"
        if time.monotonic() > deadline:
            return "pending"
        time.sleep(20)


def decide(cfg: BotConfig, number: int, merge: bool) -> str:
    """The captain's vote on the PR's poll."""
    token = _token()
    pr = _gh("GET", f"/pulls/{number}", token)
    if pr.get("state") != "open":
        return f"El PR #{number} ya no está abierto."
    if not merge:
        _gh("PATCH", f"/pulls/{number}", token, json={"state": "closed"})
        return f"Descartado: cerré el PR #{number}."
    _gh("PUT", f"/pulls/{number}/merge", token, json={"merge_method": "merge"})
    try:
        requests.delete(f"{API}/git/refs/heads/{pr['head']['ref']}", timeout=30,
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    except requests.RequestException:
        pass
    return (f"Mergeado a main ✅ (PR #{number}). Para que esté en vivo falta un clic tuyo: Redeploy en la app de Vinci "
            "en Coolify. La API de Coolify está apagada a propósito, así que ese paso no lo puedo hacer yo.")
