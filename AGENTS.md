# AGENTS.md

## Purpose

Vinci is an ESPOL academic assistant on WhatsApp, built on Hermes Agent and the university's Canvas
(aulavirtual). It has one maintainer, called "the captain" in code and docs. It is a side project: shipping speed
beats ceremony, and a bug found later is fixed in a new session.

## Status (2026-12-21)

- **Vinci is not deployed.** Its Coolify app, volume and WhatsApp number went to Comadre on 2026-12-04 and to Anton
  (`SebasB76/anton`) on 2026-12-07. Pressing Redeploy there, or changing that app's source, touches Anton.
- `vinci-check remote`, `say`, `smoke` and `eval` have no live Vinci to reach, and nothing renews the Canvas tokens.
- Vinci's data was moved aside in that volume, under `/opt/data/legacy-<date>/`, and not deleted.
- Bringing Vinci back is the captain's decision. It needs its own app, volume and number (`docs/guia/servidor.md`).
- The captain's PC only keeps a dev checkout: its Vinci profiles are parked in `~/.hermes/vinci-en-servidor/`.
- `docs/` is published on GitHub Pages and `relay/` on Cloudflare Workers.

## How it works when deployed

- Each student has their own Vinci: the captain's `vinci` Hermes profile, plus one `amigo-<name>` profile per
  friend. One WhatsApp chat holds every subject, with a notebook per subject and the brief before each class. There
  is no bot or agent per subject.
- Open signup (`[channels] inscripcion_abierta`): anyone who writes Vinci privately gets the token link and becomes a
  friend once it arrives, up to `cupo_amigos`.
- One container on Coolify runs one Hermes gateway for all those profiles, through Hermes's unofficial WhatsApp
  bridge, on DeepSeek (`VINCI_PROVIDER`, `VINCI_MODEL` and `DEEPSEEK_API_KEY` in Coolify's variables). Its state lives
  in the volume `/opt/data`. Coolify builds `main` only on **Redeploy**: no webhook, and its API stays off.
- Telegram, with one `vinci-<code>` bot per subject, was the original design. It is parked, not deleted
  (`gateway.parked`): `[channels] telegram = true` brings it back.
- What runs outside the gateway, as s6 services and without the model:

| Service | What it does |
|---|---|
| `vinci-mantenimiento` (`maintenance_service.py`) | Canvas token renewal every 10 min, the captain and then each active friend, one at a time; a friend whose chain is cut, once an hour. The captain's pass runs the watchdog (`watch.py`) |
| `vinci-sondeo` (`poll_service.py`) | the polls (10 min at most each), then OCR (3 min at most) in the time left, and the 07:00 summary. A friend whose token was refused gets only the summary. It also runs 3 min after each start |
| `vinci-mcp` (`espol-bot mcp-http`, 127.0.0.1:8788) | every profile's MCP tools, with one token per profile; each request runs in a forked child that sees only that profile's data |
| `vinci-panel` (`espol-bot panel`, port 8787) | the admin panel, behind the `PANEL_KEY` link (`docs/guia/panel.md`), and the `/agente/` routes that `vinci-check remote` uses with its own `AGENT_KEY` |

- `VINCI_MAINTENANCE_SERVICE` and `VINCI_POLL_SERVICE` drop the Hermes crons those services replace. A PC install
  keeps the crons, and one stdio `espol-bot mcp` per profile.
- Each service has a raised `oom_score_adj`, so at the memory limit the kernel kills a poll before the gateway.
- The semester ends on 2027-01-15 (`semester_end` in `config.toml`).

## Where to start

These are entry points. Follow references anywhere the task leads.

- User-facing behavior: the guides in `docs/guia/` (Spanish): `uso.md` (Telegram), `whatsapp.md`,
  `instalacion.md`, `privacidad.md`, `problemas.md`. `README.md` is only a short front page.
- How each bot talks and what it may do: `hermes/vinci/`, `hermes/materia/` and
  `hermes/amigo/` (`SOUL.md` is the personality, `SKILL.md` the tools and rules).
- Gateway hooks (buttons, `/token`, the Académico's held question, WhatsApp voice): `hermes/plugins/vinci-botones/` and
  `hermes/plugins/vinci-whatsapp/`.
- What the E2E covers: the docstring at the top of `tests/e2e/test_e2e.py`.
- A live problem, or checking a change on the real bots: the `control-vinci` skill
  (`.claude/skills/control-vinci/SKILL.md`), `vinci-check remote` from the PC and `vinci-check` in the container.
- Which feature lives where (Telegram vs WhatsApp), its code and how to verify it:
  `.claude/skills/control-vinci/references/features/README.md`.
- `experiments/` holds spikes, not production code.

## Done means

Do steps 1 to 3 without asking. While Vinci is not deployed (see Status), a PR is done once it is merged: skip steps 4
to 7 and say that the change was not run live. Once Vinci is live again, do steps 4 to 6 too: a PR is not done until
the bots run it.

1. Run `gh pr list` first: the PR may already exist. Run `python3 scripts/docs_check.py` and
   fix what it flags (see "Keep docs in sync"). Then open a PR against `main` with a
   conventional commit title.
2. If behavior changed, extend `tests/e2e/test_e2e.py` and run `uv run pytest` once, after
   all changes.
3. Wait until `gh pr checks <n>` passes (lint and the docs check), then
   `gh pr merge <n> --merge --delete-branch --admin` (the repo keeps merge commits). `main` requires a
   review the captain never gives, and `--admin` also skips the checks: never merge a red PR.
4. Ask the captain to press **Redeploy** on Vinci's app in Coolify, and wait for **Healthy**: each boot does what
   `./setup.sh` does.
5. From the PC: `vinci-check remote doctor` (or `espol-bot doctor` in the container's **Terminal**).
6. `vinci-check remote run vinci-check smoke` (about 45 s), plus a
   `vinci-check say` or `vote` that exercises the change itself, the same way.
7. Report only what still needs the captain's phone: WhatsApp replies and webviews inside WhatsApp.

## Ways to hurt yourself

Each of these breaks the live bots or leaks the captain's data. Do the safe thing instead.

1. **Deploying a branch.** A live install is a Coolify container built from `main`: never deploy a branch
   there. Vinci's old app runs Anton now, so do not ask for a **Redeploy** there (see Status).
2. **Running Vinci on the PC.** On the PC, work in a git worktree of `~/Projects/espol-academic-bot`. Never run
   `setup.sh` there, and never start a gateway with the profiles parked in `~/.hermes/vinci-en-servidor/`.
3. **Leaking a secret.** Never print or copy `secrets.env`, `~/.local/share/tg-user/credentials.env` or
   `captain.session`. To get a new secret, use a hidden prompt (`read -s`), never the chat.
4. **Real data in the repo.** No real data in fixtures, screenshots or issues: no tokens, grades, schedules or
   names.

## Working rules

- Webviews (`docs/token/`, `docs/dashboard/`, `docs/academico/`, `docs/notas/` and any new page) are light only,
  even on a phone in dark mode: no dark palette, no theme toggle. They all use `docs/vinci/vinci.css`.
- Before you change a webview, use Emil Kowalski's skills in `.claude/skills/`: `mobile-native` (tap, zoom, safe
  areas), `break-ui` (long names, URLs, empty lists, through a fake `#d=` snapshot), and for motion
  `find-animation-opportunities`, `emil-design-eng` and `review-animations`. Keep what PR #108 set: transitions on
  `var(--ease-out)` and under 300 ms, `prefers-reduced-motion` honored, `:active` on every control, inputs at 16px,
  `:hover` only inside `@media (hover: hover)`. Bump the `?v=` of every changed file in each page's `index.html`:
  GitHub Pages and WhatsApp cache them.
- E2E (five tests in parallel, about 6 minutes): never run it at the start of a session or to
  "check the baseline". A failed test leaves `artifacts/e2e/fallo-<test>.md` (the error, the last
  WhatsApp messages and model turns, the gateway log): read it before rerunning anything. Skip it for small changes (copy, `SOUL.md`, `config.toml`, about 50 lines). For a
  behavior change, run it once at the end, and never rerun it for a one-line fix. `tests/conftest.py`
  enforces this: it refuses a run with no change against `main`, one whose
  changes are all files the E2E never reads (guides, `.md` outside `hermes/`, images, `.claude/`, `scripts/`), a
  rerun with nothing changed, and a rerun after 3 changed lines or fewer. When it refuses, do not work around it. Only the captain overrides it, with
  `E2E_FORCE="<reason>" uv run pytest`. `docs/guia/contribuir.md` is for outside contributors.
- No unit tests and no extra review rounds.
- The E2E's model is scripted, so it cannot tell whether a prompt change made Vinci worse. After a change to a
  `SOUL.md`, a `SKILL.md`, a tool description or the model, run `vinci-check eval` on the live container before
  and after the Redeploy (`control-vinci` skill): it asks the real model and says which cases started failing.
- "Improve the project" means features the student notices, not refactors.
- For a new feature idea, restate the goal and the user flow in 3 to 5 lines, then build it.
  When the captain already gave the flow, build it directly.
- Test with the real bots through `vinci-check`. The captain allows test messages to his own
  chat with Vinci; `vinci-check` refuses any other chat. When he sends a screenshot of
  a bot chat, also read that chat (`vinci-check whatsapp`) for the full thread.
- Explain an outside tool (Coolify, Wrangler, Fly.io) in one line the first time.

## Keep docs in sync

A PR that changes behavior updates every doc it makes wrong, in the same PR. The PR body ends
with `Docs:` and lists what it updated, or says why nothing needed it.
`python3 scripts/docs_check.py` flags code changed without its docs. On the PC it only warns; in CI
(`.github/workflows/checks.yml`) a warning fails the PR when its body has no `Docs:` line.

| If you change… | Update |
|---|---|
| What a bot does or says (commands, buttons, alerts) | its section in `docs/guia/` + its row in the feature map |
| A slash command (new, renamed, removed) | `uso.md` «Comandos» (and the table in `whatsapp.md`) + feature map |
| Telegram vs WhatsApp support of a feature | the first table of the feature map |
| A multi-step flow (`/token`, dashboard, Académico) | its file in `.claude/skills/control-vinci/references/features/` |
| A bot's personality or rules | `hermes/<profile>/SOUL.md` or `SKILL.md` |
| A config key | its comment in `config.toml` + `instalacion.md` «Configuración» |
| A secret | `secrets.env.example` + `instalacion.md` «4. Completa `secrets.env`» |
| What `setup.sh` touches outside the repo | the header of `setup.sh` + `instalacion.md` «Actualizar y desinstalar» |
| A `vinci-check` command | `.claude/skills/control-vinci/SKILL.md` |
| What runs live, or a command here | «Status» or «Commands» in this file |
| A known limit (fixed or new) | `problemas.md` «Límites conocidos» |
| A headline feature (new or gone) | the «Qué hace» list in `README.md` + `funciones.md` |
| The summary, dashboard, Académico or hand-in messages | `docs/images/pantallas/pantallas.html`, then `scripts/render_screens.sh` |
| A feature the invitation video shows (notices, rubrics, «Tu semana», hand-in, groups, material, Académico) | `docs/images/video/video.html`, then `scripts/render_screens.sh video` |
| A new ESPOL source (like the Académico) | «De dónde lee» in `README.md` |

## Do not re-propose

- firstmate to supervise work on this repo: the captain removed it (2026-10).
- The no-mistakes pipeline: it is blocked in the captain's settings.
- A test profile or test bots instead of the real ones.

## Commands

The `vinci-check` lines need a live Vinci (see Status) and run on the PC (`.venv/bin/`, after `vinci-check remote
login`). In the container's Terminal, run `espol-bot`, `vinci-check` and `hermes` as they are, as the `hermes` user, with
the data under `/opt/data`. The commands of an install without Docker are in `docs/guia/servidor.md`, «En una laptop
vieja en casa, sin Docker».

```bash
vinci-check remote status                 # from the PC: the live container's health (also errors, logs, turns, run)
vinci-check remote logs all --grep "inbound message" -n 50   # every profile's log; masked unless --raw
vinci-check remote run vinci-check smoke  # any command in the container, as hermes, in /opt/data
vinci-check remote quality                # each Vinci in numbers: answer time, failed tools, chat summaries, spend, /mal
vinci-check remote run --timeout 3000 vinci-check eval   # 33 questions to the real model, checked by rule (real tokens)
uv sync                                   # dependencies, dev included
uv run pytest                             # the E2E: 5 tests in parallel (fake Canvas and WhatsApp, real Hermes)
.venv/bin/espol-bot --help                # every subcommand; most are called by the plugins
.venv/bin/vinci-check smoke               # status, /estado, both pages (and /start to each subject bot with Telegram)
.venv/bin/vinci-check say "<text>"        # a message to Vinci in the captain's WhatsApp chat, and its reply
.venv/bin/vinci-check --help              # chat, press, whatsapp, page… (see the control-vinci skill)
python3 scripts/docs_check.py             # code changed without its docs, before a PR
uvx ruff check .                          # lint, bugs only (undefined names, unused imports); CI blocks on it
cd relay && npx wrangler deploy           # redeploy the relay Worker
```

On a PC install, data lives in `~/.local/share/espol-academic-bot/` (`espol.db`, materials, notebooks).
Each bot's memory lives in its Hermes profile under `~/.hermes/profiles/`.

## Architecture

- `src/aula_core/`: Canvas client (GET only, except a submission), sync, SQLite store, search,
  OCR, syllabus and DSpace readers.
- `src/aula/`: the `aula` CLI over `aula_core`; also a Claude Code skill (`claude/skills/aula/`).
- `src/espol_bot/`: Vinci itself: poller and alerts (`poller.py`), WhatsApp (`whatsapp.py`) and the parked
  Telegram (`telegram.py`), buttons, schedule and class briefs, notebooks and quizzes,
  the token chain (`token_renewal.py`, `token_form.py`), the Académico sign-in and its copy
  (`portal_login.py`, `academic_portal.py`), friends (`amigos.py`), the MCP server
  the bots call (`mcp_server.py`), Hermes profile setup (`hermes_setup.py`) and `vinci-check`
  (`check.py`), the CLI agents use to drive the live bots.
- `hermes/`: profile templates (personality, skills, quizzes), plugins and the WhatsApp bridge patch.
- `docs/token/`, `docs/dashboard/`, `docs/academico/`: static pages on GitHub Pages; they store nothing.
- `docs/guia/`: the user guides the README links to.
- `relay/`: Cloudflare Worker that passes encrypted webview results back to Vinci.
- `tests/e2e/`: the E2E with its fake servers, Hermes harness and fixtures.
- `scripts/`: repo maintenance (`docs_check.py`, `render_screens.sh` for the README demo and the invitation video).
- `.github/workflows/checks.yml`: CI on every PR, `ruff` and the docs check.
- `.claude/skills/control-vinci/`: how agents verify on the live bots, and the feature map.

## Language

Code, comments, config keys and these instructions are in English. Spanish is only for
what the student reads: bot messages, CLI output, `README.md` and `docs/guia/`. Commits and PR titles are
conventional commits in English.
