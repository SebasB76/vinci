"""`espol-bot`: the plumbing behind Vinci and the subject bots (Hermes calls it; you rarely do).

    espol-bot sondeo                 poll + notify (Vinci's no-agent cron, every N minutes), then OCR
                                     of the scanned pages still waiting, for a few minutes
    espol-bot resumen                daily week summary (Vinci's no-agent cron, at resumen_diario)
    espol-bot sondeo|resumen --todos [--servicio]
                                     the same for the captain and then each active friend, one at a time, each
                                     with a time limit; `sondeo --todos --servicio` runs both forever, at their
                                     times (the container's s6 service vinci-sondeo)
    espol-bot mantenimiento          renew Canvas access (no model)
    espol-bot mantenimiento --todos [--cada MIN]
                                     the same for the captain and then each active friend, one at a time, each
                                     with a time limit; with --cada, forever (the container's s6 service)
    espol-bot resembrar              securely replace a broken Canvas token from a hidden prompt
    espol-bot probar                 send a test message from Vinci to your Telegram
    espol-bot album-regalo [MOTIVO] [--para AMIGO]
                                     a gift pack for the captain and each friend (or that friend only), sent by
                                     the next poll
    espol-bot album-regalo [MOTIVO] --club taws
                                     a pack of TAWS cards for each member still on the club's list, sent now
    espol-bot doctor                 system health: last poll and sync, token chain (read-only;
                                     exits 1 when something is broken)
    espol-bot hermes-perfil          create/update the Hermes profiles (called by setup.sh)
    espol-bot agenda --curso CÓDIGO  a subject bot's cron gate: prints {"wakeAgent": false} unless a
                                     class brief is due or Vinci handed something over
    espol-bot agenda                 without Telegram, Vinci's own: a brief or class notes of any subject
                                     go into the captain's WhatsApp chat with Vinci (prints nothing)
    espol-bot mcp vinci|materia      the tools of Vinci or of one subject bot (stdio MCP server)
    espol-bot mcp-http               the same tools for every profile from one process (HTTP, 127.0.0.1)
    espol-bot boton <datos>          what one of Vinci's inline buttons does (the plugin calls it)
    espol-bot bot-creado <id>        a bot the captain created for Vinci to manage: fetch its token,
                                     store it and provision its profile (the plugin calls it)
    espol-bot token                  the same for a token read from stdin (BotFather's reply that
                                     the captain forwarded; the plugin deleted it from the chat)
    espol-bot saludo [--curso CÓDIGO]
                                     a bot's answer to /start, which Hermes ignores (the plugin calls it)
    espol-bot estado                 the same health report for Vinci's /estado (the plugin calls it)
    espol-bot canvas-form            Vinci's answer to /token: a one-time key and the button of the page that
                                     encrypts a new Canvas token on the phone (the plugin calls it)
    espol-bot canvas-submit          that page's ciphertext read from stdin: decrypt it and reseed the token
                                     chain (the plugin calls it)
    espol-bot pagina --curso CÓDIGO <archivo_id> <página>
                                     a page of the subject's PDF as a JPEG, for the plugin's ver_pagina
    espol-bot quiz-respuesta --curso CÓDIGO <poll_id> <opción>
                                     the captain's vote in a quiz poll; after the last question, the
                                     score to send (the plugin calls it)
    espol-bot citas [--curso CÓDIGO] an answer read from stdin with its citations checked against the pages
                                     that bot was shown (the plugin runs it before an answer is sent)
    espol-bot contexto --chat <canal:id> --tipo dm|group --sesion <clave>
                                     what the model reads at the end of each turn: the clock, that chat's notes,
                                     the subject in focus and the activities open there, after reading the
                                     student's message from stdin (conversation.py; the plugin, before each turn)
    espol-bot notes                 read the captain's notes folder: each note's subject, its //vinci
                                     questions and, once its class is over, its summary (Vinci's no-agent
                                     cron, every minute)
    espol-bot foto --curso CÓDIGO <entrada>
                                     a photo of the subject's notebook as a JPEG, for the plugin's ver_foto
    espol-bot whatsapp-vincular [número]
                                     link Vinci's WhatsApp number to Hermes with a code typed on its phone,
                                     then list its groups; the gateway must be stopped
    espol-bot amigo agregar|quitar|lista|token
                                     a friend's own Vinci on WhatsApp (amigos.py): invite them, remove them,
                                     list them, or take their encrypted token from stdin (the plugin vinci-whatsapp)
    espol-bot whatsapp-grupo activar|desactivar <ID>
                                     a WhatsApp group where Vinci answers whoever mentions it (the plugin)
    espol-bot whatsapp-grupo avisos|sin-avisos <ID>
                                     the class reminders and the aula's news in that group (avisos.py)
    espol-bot whatsapp-grupo confianza|sin-confianza <ID>
                                     a friends' group: those notices also tag people and say who handed in
    espol-bot whatsapp-grupo voto <ID>
                                     a vote on a quiz poll in that group, by anyone there (stdin: the vote)
    espol-bot whatsapp-grupo cierre <ID>
                                     the results of that group's quizzes whose 15 minutes are over
    espol-bot whatsapp-comando start|estado|token|token-cifrado <número>
                                     /start, /estado and /token on WhatsApp, for the captain or a friend over
                                     their own aula (the plugin vinci-whatsapp)
    espol-bot whatsapp-rele          what the /token page and the dashboard sent through Vinci's relay (relay.py),
                                     run for whom each link was issued (the plugin vinci-whatsapp)
    espol-bot portal-worker <buzón>  one sign-in to ESPOL's Académico from its page (portal_login.py; started by
                                     whatsapp-rele)
    espol-bot academico [--conectar] what the Académico's copy holds; with --conectar, sign in from this terminal
                                     (user and password hidden, the CAPTCHA in a file) and save a new copy

On success `sondeo` and `resumen` print nothing, so Hermes' no-agent cron stays
silent; the bot delivers its own messages. An unexpected crash exits non-zero and
Hermes forwards the error to the captain's Telegram.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import logging
import re
import sys
from pathlib import Path

from aula_core.config import ConfigError, load_config, now_utc
from aula_core.store import file_lock
from espol_bot.config import load_bot_config, load_telegram_secrets
from espol_bot.telegram import Telegram, TelegramError, prefer_ipv4


def _sender(cfg):
    """Where this Vinci's own messages go: a friend's WhatsApp chat (amigos.py), the captain's WhatsApp chat when
    Telegram is off, or his Telegram chat (and a copy to his WhatsApp chat, when Vinci is on WhatsApp)."""
    from espol_bot.config import whatsapp_settings
    from espol_bot.whatsapp import Mirror, WhatsApp
    if cfg.friend:
        from aula_core.config import load_secret_values
        return WhatsApp(load_secret_values().get("WHATSAPP_OWNER", ""), cfg.whatsapp_bridge, polls=cfg.core.data_dir)
    wa = whatsapp_settings()
    if not cfg.telegram:
        if wa is None:
            raise ConfigError("[channels] telegram = false necesita WHATSAPP_CAPTAIN en secrets.env")
        return WhatsApp(wa.captain, cfg.whatsapp_bridge, polls=cfg.core.data_dir)
    telegram = Telegram(load_telegram_secrets(), api=cfg.telegram_api)
    if wa is None:
        return telegram
    return Mirror(telegram, WhatsApp(wa.captain, cfg.whatsapp_bridge, polls=cfg.core.data_dir))


def _logging(cfg) -> None:
    cfg.core.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=cfg.core.data_dir / "bot.log", level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _agenda(cfg, code: str | None) -> int:
    from espol_bot import agenda
    if code is None:
        if cfg.telegram:
            raise ConfigError("agenda sin --curso es la de Vinci sin Telegram ([channels] telegram = false)")
        try:
            agenda.run_vinci(cfg, now_utc())
        except Exception:
            logging.exception("agenda de Vinci")
        return 0
    try:
        print(agenda.run(cfg, code.upper(), now_utc()))
    except Exception:  # a broken gate must never wake the model or spam the chat
        logging.exception("agenda %s", code)
        print(agenda.SKIP)
    return 0


def _greeting(cfg, code: str | None) -> dict:
    from espol_bot import agenda, horario, materias, messages
    if not code:
        return {"respuesta": messages.vinci_greeting()}
    subject = materias.by_code(materias.load(cfg.core), code)
    if subject is None:
        return {"respuesta": None}
    now = now_utc()
    return {"respuesta": messages.subject_greeting(
        subject.display, subject.name, subject.code, cfg.brief_minutes, horario.path(cfg.core).exists(),
        agenda.next_session(cfg, subject, now), cfg.core.tz, now)}


def mcp_tools(cfg, which: str, code: str | None, hermes_home: str | None):
    """The MCP server of one bot: stdio for `mcp`, one request of `mcp-http` (mcp_shared.py)."""
    from espol_bot import herramientas
    from espol_bot.mcp_server import Server
    ctx = herramientas.Ctx(cfg, Path(hermes_home) if hermes_home else None, code.upper() if code else None)
    if which == "groups":
        from espol_bot import groups
        gctx = groups.Ctx(cfg)
        return Server("groups", "1.0", groups.tools(gctx), "Vinci como miembro de un grupo de WhatsApp: el historial "
                      "del grupo, lo que entendió, sus cargos, encuestas, páginas y mensajes privados.", gctx.set_channel)
    if which == "amigo":
        server = Server("vinci", "1.0", herramientas.friend_tools(ctx),
                        "Herramientas del Vinci de un amigo: su aula virtual (solo lectura), material, exámenes "
                        "anteriores y presentaciones.", ctx.set_channel)
    elif which == "vinci":
        server = Server("vinci", "1.0", herramientas.vinci_tools(ctx),
                        "Herramientas de Vinci: aula virtual (solo lectura) de todas las materias, cuadernos "
                        "(solo lectura), horario y traspasos a los bots de materia.", ctx.set_channel)
    else:
        if not code:
            raise ConfigError("mcp materia necesita --curso CÓDIGO")
        server = Server("materia", "1.0", herramientas.subject_tools(ctx),
                        f"Herramientas del bot de {code.upper()}: solo esa materia y su cuaderno.", ctx.set_channel)
    return server


def _groups(cfg, args) -> dict:
    from espol_bot import groups
    now = now_utc()
    first = args.args[0] if args.args else ""
    try:
        if args.accion == "added":
            return groups.added(cfg, first, [args.by], now)
        if args.accion == "removed":
            groups.removed(cfg, first, now)
            return {}
        if args.accion == "import":
            path = Path(args.args[1])
            result = (groups.import_bundle if path.suffix == ".json" else groups.import_export)(cfg, first, path)
            return {"turno": groups.history_turn(result, args.by, cfg.core.tz)}
        if args.accion == "vote":
            vote = json.loads(sys.stdin.read() or "{}")
            return groups.vote(cfg, first, str(vote.get("encuesta") or ""), str(vote.get("opcion") or ""),
                               [str(n) for n in vote.get("numeros") or []], now)
        if args.accion == "member":
            with groups.connect(cfg) as conn:
                return {"member": bool(groups.groups_of(conn, args.args))}
        if args.accion == "context":
            return {"contexto": groups.context(cfg, args.chat, [s for s in args.sender.split(",") if s], args.name, now)}
        if args.accion == "rounds":
            return {"rondas": groups.rounds(cfg, now)}
        return {"nuevos": groups.ingest(cfg)}
    except groups.GroupError as exc:
        return {"respuesta": f"⚠️ {exc}"}


def _mcp(cfg, which: str, code: str | None, hermes_home: str | None) -> int:
    server = mcp_tools(cfg, which, code, hermes_home)
    logging.info("mcp %s%s: iniciado", which, f" {code}" if code else "")
    return server.serve()


def _friends(cfg, args) -> int:
    if args.json:  # provisioning prints its steps; the plugin reads only the JSON on stdout
        with contextlib.redirect_stdout(sys.stderr):
            outcome = _friend_outcome(cfg, args)
        print(outcome.json())
    else:
        print(_friend_outcome(cfg, args).respuesta)
    return 0


def _friend_outcome(cfg, args):
    from espol_bot import amigos
    from espol_bot.whatsapp import normalize_number as whatsapp_number
    now = now_utc()
    if args.cmd == "whatsapp-comando":
        data = sys.stdin.read() if args.accion in ("token-cifrado", "voto", "marca", "cambio", "ranking", "taws", "mal") else ""
        return amigos.command(cfg, args.accion, whatsapp_number(args.numero), data, now)
    if args.cmd == "whatsapp-grupo" and args.accion == "voto":
        return amigos.group_vote(cfg, args.grupo, sys.stdin.read(), now)
    if args.cmd == "whatsapp-grupo" and args.accion == "cierre":
        return amigos.group_close(cfg, args.grupo, now)
    if args.cmd == "whatsapp-grupo" and args.accion in ("confianza", "sin-confianza"):
        on = args.accion == "confianza"
        changed = amigos.set_group(cfg, args.grupo, on, key="confianza")
        if on:
            amigos.set_group(cfg, args.grupo, True, key="avisos")
        text = (("🤝 Listo: este grupo es de confianza. En los avisos de clase y del aula menciono a quien tiene esa "
                 "materia y digo quién ya entregó; las clases virtuales llevan su enlace." if changed else
                 "Este grupo ya era de confianza.")
                if on else ("Listo: este grupo ya no es de confianza; los avisos siguen, sin menciones ni entregas."
                            if changed else "Este grupo no era de confianza."))
        outcome = amigos.Outcome(text)
    elif args.cmd == "whatsapp-grupo" and args.accion in ("avisos", "sin-avisos"):
        on = args.accion == "avisos"
        changed = amigos.set_group(cfg, args.grupo, on, key="avisos")
        text = (("✅ Listo: aquí aviso antes de cada clase, con lo que vence en la semana, y paso los anuncios y las "
                 "tareas nuevas del aula." if changed else "Ya mandaba los avisos aquí.")
                if on else ("Listo: ya no mando avisos a este grupo." if changed else "No mandaba avisos aquí."))
        outcome = amigos.Outcome(text)
    elif args.cmd == "whatsapp-grupo":
        on = args.accion == "activar"
        changed = amigos.set_group(cfg, args.grupo, on)
        text = (("✅ Listo: en este grupo le contesto a quien me mencione con @vinci, a cada uno con lo suyo. Quien "
                 + ("todavía no tiene su Vinci, que me escriba por privado y le mando cómo conectar su aula."
                    if cfg.open_signup else "todavía no tiene su Vinci, que te pida que lo agregues.")
                 if changed else "Ya estaba activo aquí.")
                if on else ("Listo: ya no leo el aula de nadie ni mando avisos del aula en este grupo. Sigo aquí como un miembro más del "
                                 "grupo." if changed else "No estaba activo aquí."))
        outcome = amigos.Outcome(text)
    elif args.accion == "agregar":
        # «099 123 4567 Angel»: people type the number with spaces
        match = re.fullmatch(r"(\+?\d[\d\s-]*\d)\s+(\S.*)", " ".join(args.args).strip())
        if not match:
            raise ConfigError("Uso: amigo agregar <número> <nombre>")
        outcome = amigos.add(cfg, match[1], match[2], now)
    elif args.accion == "inscribir":
        if not args.args:
            raise ConfigError("Uso: amigo inscribir <número> [nombre]")
        outcome = amigos.signup(cfg, args.args[0], " ".join(args.args[1:]), now)
    elif args.accion == "quitar":
        outcome = amigos.remove(cfg, " ".join(args.args), now)
    elif args.accion == "lista":
        outcome = amigos.listing(cfg)
    else:
        if len(args.args) != 1:
            raise ConfigError("Uso: amigo token <número> (el texto cifrado por stdin)")
        outcome = amigos.submit_token(cfg, args.args[0], sys.stdin.read(), now)
    return outcome


def _health(cfg, *, telegram: bool) -> int:
    from espol_bot import health
    now = now_utc()
    conn = health.open_readonly(cfg.core.db_path)
    try:
        found = health.checks(cfg, conn, now)
    finally:
        if conn is not None:
            conn.close()
    if telegram:
        print(json.dumps({"respuesta": health.telegram_report(found, now, cfg.core.tz)}, ensure_ascii=False))
        return 0
    print(health.terminal_report(found, now, cfg.core.tz))
    if not cfg.friend:
        from espol_bot import watch
        friends = watch.terminal_lines(watch.survey(cfg, now))
        if friends:
            print("\nTus amigos:\n" + "\n".join(friends))
    return 1 if any(c.level == health.FAIL for c in found) else 0


def _reseed(cfg, *, from_stdin: bool = False) -> int:
    from espol_bot.token_renewal import RenewalError, reseed
    token = sys.stdin.readline() if from_stdin else getpass.getpass("Token nuevo de Canvas (no se mostrará): ")
    try:
        result = reseed(cfg.core, token, now_utc())
    except RenewalError as exc:
        print(f"Vinci: {exc}", file=sys.stderr)
        return 1
    finally:
        token = ""
    if result.chain_cut:
        print("Vinci: Canvas aceptó el token pero lo rechazó al renovarlo; crea otro y vuelve a resembrar.",
              file=sys.stderr)
        return 1
    if result.renewal_error:
        print(f"Token verificado y guardado. La renovación automática falló esta vez ({result.renewal_error}); "
              "el mantenimiento la reintentará solo.")
        return 0
    suffix = " y su sucesor automático ya quedó activo" if result.renewed else ""
    print(f"Token verificado y guardado{suffix}. La cadena de renovación volvió a funcionar.")
    return 0


def _portal(cfg, args) -> int:
    from espol_bot import academic_portal
    if not args.conectar:
        copy = academic_portal.load(cfg)
        if copy is None:
            print("Todavía no hay copia del Académico. Corre `espol-bot academico --conectar`, o pregúntale a Vinci "
                  "algo de tu historial y toca «🎓 Conectar Académico».")
            return 0
        from aula_core import timefmt
        print(f"Copia del Académico del {timefmt.human(copy['saved_at'], cfg.core.tz)}, período "
              f"{copy.get('period') or 'desconocido'}: {academic_portal.summary(copy)}.")
        for key, section in copy["sections"].items():
            tables = section.get("tablas") or [t for kind in (section.get("por_tipo") or {}).values() for t in kind]
            print(f"- {key}: {len(tables)} tabla(s), {sum(len(t['filas']) for t in tables)} fila(s), "
                  f"{len(section.get('datos') or {})} dato(s)")
        for key, why in (copy.get("errors") or {}).items():
            print(f"- {key}: no se pudo leer ({why})")
        return 0
    import shutil
    import tempfile
    portal = academic_portal.Portal(cfg)
    folder = Path(tempfile.mkdtemp(prefix="academico-"))
    if args.html:
        portal.dump = Path(args.html).expanduser()
        portal.dump.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        portal.begin()
        portal.submit_user(input("Usuario de ESPOL (sin @espol.edu.ec): ").strip())
        while True:
            image = folder / "captcha.jpg"
            image.write_bytes(portal.captcha[0])
            print(f"El CAPTCHA está en {image}")
            password = getpass.getpass("Contraseña (no se mostrará): ")
            try:
                portal.submit_login(password, input("Código de la imagen: ").strip())
                break
            except academic_portal.LoginRefused as exc:
                print(f"El Académico dijo: {exc.message}")
                if portal.captcha is None:
                    return 1
            finally:
                password = ""
        copy = academic_portal.save(cfg, portal.extract(print), now_utc(), just_saved=False)
    except academic_portal.PortalError as exc:
        print(f"Vinci: {exc}", file=sys.stderr)
        return 1
    finally:
        portal.close()
        shutil.rmtree(folder, ignore_errors=True)
    print(f"Guardé la copia: {academic_portal.summary(copy)} (período {copy.get('period') or 'desconocido'}).")
    for key, why in copy["errors"].items():
        print(f"- {key}: no se pudo leer ({why})")
    return 0


def _album_gift(cfg, reason: str, to: str | None = None) -> int:
    """A gift pack for the captain and every friend, or only for the friend `to` names. A friend still without a token
    has no poll to send it: their album starts here and the pack goes out at once, with a nudge to finish signing up."""
    from aula_core import store as core_store
    from espol_bot import album, amigos, store, whatsapp

    def give(owner_cfg, who: str, number: str | None = None) -> None:
        now = now_utc()
        with file_lock(owner_cfg.core.data_dir, "bot.lock"):
            conn = store.ensure(core_store.connect(owner_cfg.core.db_path))
            try:
                done = bool(owner_cfg.album_page) and album.give_gift(conn, now, reason, start=number is not None)
                if done and number:
                    album.deliver(conn, owner_cfg, whatsapp.WhatsApp(number, owner_cfg.whatsapp_bridge), now,
                                  hint=album.PENDING_HINT)
            except whatsapp.WhatsAppError as exc:
                print(f"· {who}: no pude mandárselo ({exc}); le llega cuando pegue su token")
                return
            finally:
                conn.close()
        when = "ya se lo mandé" if number else "le llega en el próximo sondeo"
        print(f"{'🎁' if done else '·'} {who}: {when if done else 'sin álbum todavía'}")

    friends = amigos.load(cfg)
    if to:
        chosen = amigos.find(friends, to)
        if chosen is None:
            raise ConfigError(f"No encuentro a «{to}» entre tus amigos (espol-bot amigo lista).")
        friends = [chosen]
    else:
        give(cfg, "tú")
    for friend in friends:
        with amigos.scope(cfg, friend) as fcfg:
            give(fcfg, friend.nombre, None if friend.estado == amigos.ACTIVE else friend.numero)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="espol-bot", description="Vinci y los bots de materia de ESPOL.")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="comando")
    for name, about in (("sondeo", "revisar el aula virtual y notificar"), ("resumen", "enviar el resumen de la semana")):
        p = sub.add_parser(name, help=about)
        p.add_argument("--todos", action="store_true", help="el del capitán y luego el de cada amigo activo, uno a uno")
        p.add_argument("--limite", type=int, default=None, metavar="SEG",
                       help="con --todos: segundos que puede tardar cada persona antes de cortarlo")
        if name == "sondeo":
            p.add_argument("--servicio", action="store_true",
                           help="con --todos: sin parar, en cada turno del sondeo y a la hora del resumen")
    p = sub.add_parser("ocr", help="leer las páginas escaneadas que faltan (vinci-sondeo lo corre después de los sondeos)")
    p.add_argument("--segundos", type=int, default=None, help="parar después de N segundos")
    p = sub.add_parser("mantenimiento", help="renovar el token, sin usar el modelo")
    p.add_argument("--todos", action="store_true", help="el del capitán y luego el de cada amigo activo, uno a uno")
    p.add_argument("--cada", type=int, metavar="MIN", help="con --todos: repetirlo cada MIN minutos, sin parar")
    p.add_argument("--limite", type=int, default=None, metavar="SEG",
                   help="con --todos: segundos que puede tardar cada persona antes de cortarlo")
    p = sub.add_parser("resembrar", help="guardar un token nuevo desde una entrada oculta y reactivar la renovación")
    p.add_argument("--stdin", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("probar", help="enviar un mensaje de prueba a tu chat (WhatsApp o Telegram)")
    sub.add_parser("dashboard", help="poner ya el dashboard al día en el botón de menú del chat de Vinci")
    sub.add_parser("doctor", help="ver la salud del sistema: sondeo, sincronización y token (solo lectura)")
    p = sub.add_parser("album-regalo", help="regalar un sobre del álbum a ti y a cada amigo; lo manda el próximo sondeo")
    p.add_argument("motivo", nargs="?", default="Un regalo de Vinci, porque sí")
    p.add_argument("--para", metavar="AMIGO", help="solo a ese amigo: su nombre o su número")
    p.add_argument("--club", choices=["taws"], help="un sobre del club a cada miembro, en vez del sobre de todos")
    p = sub.add_parser("panel", help="el panel de administración en el navegador: gateway, tareas, gasto y turnos "
                                     "(solo lectura)")
    p.add_argument("--puerto", type=int, default=8787)
    p.add_argument("--host", default="127.0.0.1", help="0.0.0.0 en el contenedor, detrás del proxy de Coolify")
    p.add_argument("--nueva-clave", action="store_true",
                   help="crear la clave del enlace para quien no está en tu red de Tailscale e imprimir el enlace; "
                        "el enlace anterior deja de servir")
    p.add_argument("--clave-agente", action="store_true",
                   help="crear la clave con la que un agente en tu PC entra al contenedor (vinci-check remote); "
                        "la anterior deja de servir")
    p.add_argument("--quitar-agente", action="store_true", help="borrar la clave del agente: nadie entra por ahí")
    p.add_argument("--google", nargs=2, metavar=("CORREO", "ID_CLIENTE"),
                   help="solo tu cuenta de Google abre el panel (el ID de cliente web de tu proyecto de Google Cloud); "
                        "el enlace con la clave deja de servir")
    p = sub.add_parser("hermes-perfil", help="crear o actualizar los perfiles de Hermes (lo usa setup.sh)")
    p.add_argument("--hermes", default=None, help="ruta al comando hermes")
    p = sub.add_parser("agenda", help="compuerta del cron de un bot de materia (sin --curso: la de Vinci, sin Telegram)")
    p.add_argument("--curso", default=None, help="código de la materia, ej. ESTG1034")
    p = sub.add_parser("mcp", help="servidor MCP con las herramientas de Vinci, de un bot de materia o del Vinci "
                                   "de un amigo")
    p.add_argument("bot", choices=["vinci", "materia", "amigo", "groups"])
    p.add_argument("--curso", default=None, help="código de la materia (para «materia»)")
    p.add_argument("--hermes-home", default=None, help="carpeta del perfil de Hermes del bot")
    p = sub.add_parser("mcp-http", help="un solo servidor MCP para todos los perfiles, por HTTP (lo usa el "
                                        "contenedor en vez de un proceso por perfil)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=8788, help="0: uno libre (lo dice la primera línea)")
    p = sub.add_parser("boton", help="procesar un botón de Vinci (lo usa el plugin vinci-botones)")
    p.add_argument("datos")
    p = sub.add_parser("bot-creado", help="configurar un bot creado para Vinci (lo usa el plugin vinci-botones)")
    p.add_argument("bot_id", type=int)
    sub.add_parser("token", help="configurar el bot de un token leído por stdin (lo usa el plugin vinci-botones)")
    p = sub.add_parser("saludo", help="la respuesta de un bot a /start (la usa el plugin vinci-botones)")
    p.add_argument("--curso", default=None, help="código de la materia (vacío: Vinci)")
    sub.add_parser("estado", help="la respuesta de Vinci a /estado (la usa el plugin vinci-botones)")
    sub.add_parser("canvas-form", help="la respuesta de Vinci a /token (la usa el plugin vinci-botones)")
    sub.add_parser("canvas-submit", help="el token cifrado por el formulario de /token, leído por stdin (lo usa el "
                                         "plugin vinci-botones)")
    p = sub.add_parser("pagina", help="una página de un PDF como imagen (la usa ver_pagina, del plugin vinci-botones)")
    p.add_argument("--curso", default=None, help="código de la materia (vacío: Vinci, cualquier materia)")
    p.add_argument("archivo_id", type=int)
    p.add_argument("pagina", type=int)
    p.add_argument("--sesion", default="", help="el chat donde se muestra (la clave de sesión de Hermes)")
    sub.add_parser("notes", help="leer tu carpeta de apuntes y pasárselos a los bots de materia (cron de Vinci)")
    p = sub.add_parser("foto", help="una foto del cuaderno como imagen (la usa ver_foto, del plugin vinci-botones)")
    p.add_argument("--curso", default=None, help="código de la materia")
    p.add_argument("--materia", default=None, help="la materia como la nombra Vinci (sin --curso)")
    p.add_argument("entrada", type=int)
    p = sub.add_parser("quiz-respuesta", help="una respuesta a un quiz (la usa el plugin vinci-botones)")
    p.add_argument("--curso", required=True, help="código de la materia")
    p.add_argument("poll_id")
    p.add_argument("opciones", type=int, nargs="*")
    p = sub.add_parser("citas", help="comprobar las citas de una respuesta leída por stdin (la usa el plugin "
                                     "vinci-botones)")
    p.add_argument("--curso", default=None, help="código de la materia (vacío: Vinci)")
    p.add_argument("--sesion", default="", help="el chat de la respuesta (la clave de sesión de Hermes)")
    p = sub.add_parser("contexto", help="el contexto de un turno: la hora y lo que vale en ese chat (lo usa el "
                                        "plugin vinci-botones)")
    p.add_argument("--chat", default="", help="canal:id del chat (whatsapp:…@g.us)")
    p.add_argument("--tipo", default="", help="dm o group")
    p.add_argument("--sesion", default="", help="la clave de sesión de Hermes (un chat; en un grupo, una persona); "
                                                "el mensaje del estudiante, por stdin")
    p = sub.add_parser("whatsapp-vincular", help="vincular el número de WhatsApp de Vinci con un código y ver sus "
                                                 "grupos (con el gateway detenido)")
    p.add_argument("numero", nargs="?", default=None, help="el número de Vinci (593…), solo si no está vinculado")
    p = sub.add_parser("amigo", help="el Vinci de un amigo por WhatsApp: agregar, quitar, listar, o su token cifrado "
                                     "leído por stdin (lo usa el plugin vinci-whatsapp)")
    p.add_argument("accion", choices=["agregar", "quitar", "lista", "token", "inscribir"])
    p.add_argument("args", nargs="*", help="agregar: número y nombre; quitar: nombre o número; token: número; "
                                           "inscribir: el número y el nombre de WhatsApp de quien escribió")
    p.add_argument("--json", action="store_true", help="responder en JSON (para el plugin)")
    p = sub.add_parser("whatsapp-grupo", help="activar o desactivar un grupo de WhatsApp donde Vinci contesta (lo "
                                              "usa el plugin vinci-whatsapp)")
    p.add_argument("accion", choices=["activar", "desactivar", "avisos", "sin-avisos", "confianza", "sin-confianza",
                                      "voto", "cierre"],
                   help="avisos / sin-avisos: los recordatorios de clase y las novedades del aula en ese grupo; "
                        "confianza: además menciona a quien tiene la materia y dice quién entregó; voto: un voto en "
                        "un quiz de ese grupo, leído por stdin; cierre: los resultados de sus quiz que ya vencieron")
    p.add_argument("grupo", help="el ID del grupo (…@g.us)")
    p.add_argument("--json", action="store_true", help="responder en JSON (para el plugin)")
    p = sub.add_parser("whatsapp-comando", help="/start, /estado, /token, /cambio, /canje y /ranking por WhatsApp, del capitán o de un amigo "
                                                "(lo usa el plugin vinci-whatsapp)")
    p.add_argument("accion", choices=["start", "estado", "token", "token-cifrado", "voto", "marca", "entregas",
                                      "cambio", "canje", "ranking", "taws", "mal"])
    p.add_argument("numero", help="quién lo escribió (593…)")
    p.add_argument("--json", action="store_true", help="responder en JSON (para el plugin)")
    p = sub.add_parser("groups", help="Vinci como miembro de cualquier grupo de WhatsApp (lo usan los plugins "
                                      "vinci-whatsapp y vinci-groups)")
    p.add_argument("accion", choices=["added", "removed", "import", "vote", "member", "context", "rounds", "ingest"])
    p.add_argument("args", nargs="*", help="added/removed/vote: el grupo; import: el grupo y el archivo; member: los ids "
                                           "de quien escribe")
    p.add_argument("--by", default="", help="quién lo hizo (added: su id; import: su nombre)")
    p.add_argument("--chat", default="")
    p.add_argument("--sender", default="", help="context: los ids de quien escribe, separados por coma")
    p.add_argument("--name", default="")
    p.add_argument("--json", action="store_true", help="responder en JSON (para el plugin)")
    p = sub.add_parser("dev", help="programar una funcionalidad que pidió el capitán (lo inicia program_feature)")
    p.add_argument("accion", choices=["run"])
    p.add_argument("job", help="el archivo del pedido")
    p = sub.add_parser("whatsapp-rele", help="lo que el formulario del token y el dashboard mandaron por el relé de "
                                             "Vinci (lo usa el plugin vinci-whatsapp)")
    p.add_argument("--json", action="store_true", help="responder en JSON (para el plugin)")
    p = sub.add_parser("portal-worker", help="un ingreso al Académico desde su página (lo inicia whatsapp-rele)")
    p.add_argument("mailbox")
    p = sub.add_parser("calendario-espol", help="el calendario oficial de ESPOL: lo lee de la web y muestra lo próximo")
    p.add_argument("--dias", type=int, default=60, help="cuántos días hacia adelante mostrar (60)")
    p = sub.add_parser("academico", help="qué guarda la copia del Académico; con --conectar, entra desde la terminal")
    p.add_argument("--conectar", action="store_true", help="entrar al Académico y guardar una copia nueva")
    p.add_argument("--html", default=None, metavar="CARPETA",
                   help="con --conectar: guarda ahí el HTML de cada página leída, para revisar el lector (trae tus "
                        "datos: bórralo después)")
    args = parser.parse_args(argv)

    prefer_ipv4()
    if args.cmd == "mcp-http":  # before any config: each request loads its own profile's (mcp_shared.py)
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        from espol_bot import mcp_shared
        return mcp_shared.serve(args.host, args.puerto)
    try:
        cfg = load_bot_config(load_config())
        if args.cmd == "hermes-perfil":
            from espol_bot import hermes_setup
            return hermes_setup.provision(cfg, hermes_bin=args.hermes)
        if args.cmd == "panel":
            from espol_bot import panel
            if args.clave_agente or args.quitar_agente:
                from espol_bot import agent_api
                if args.quitar_agente:
                    agent_api.remove_key()
                    print("Listo: ya no hay clave del agente, y /agente/ responde «no existe».")
                    return 0
                key = agent_api.new_key()
                print(f"Clave del agente (la anterior ya no sirve). Cópiala ahora: no se vuelve a mostrar.\n{key}\n"
                      f"En tu PC, corre `vinci-check remote login {panel.public_url() or 'https://<dominio del panel>'}`"
                      " y pégala cuando la pida. Quien la tenga controla este contenedor: no la pegues en un chat.")
                return 0
            if args.google:
                email, client = args.google
                if "@" not in email or not client.endswith(".apps.googleusercontent.com"):
                    print("Uso: espol-bot panel --google tu@gmail.com <id>.apps.googleusercontent.com", file=sys.stderr)
                    return 2
                panel.set_google(email, client)
                print(f"Listo: {panel.public_url() or 'el panel'} ahora pide entrar con Google, y solo esa cuenta "
                      "entra. El enlace con la clave ya no sirve.")
                return 0
            if args.nueva_clave:
                key = panel.new_key()
                print(f"Enlace del panel (el anterior ya no sirve): {panel.public_url() or 'https://<esta máquina>'}"
                      f"/?k={key}\nQuien lo tenga ve el panel sin el texto de los chats. Para cortarle el acceso, "
                      "corre esto otra vez.")
                return 0
            panel.serve(cfg, args.puerto, args.host)
            return 0
        if args.cmd in ("doctor", "estado"):
            return _health(cfg, telegram=args.cmd == "estado")
        if args.cmd == "album-regalo" and args.club:
            from espol_bot import club
            print("\n".join(club.gift(cfg, args.motivo, now_utc())))
            return 0
        if args.cmd == "album-regalo":
            return _album_gift(cfg, args.motivo, args.para)
        if args.cmd == "whatsapp-vincular":
            from espol_bot import whatsapp
            return whatsapp.link(args.numero, cfg.whatsapp_bridge)
        if args.cmd == "whatsapp-rele":
            from espol_bot import relay
            _logging(cfg)  # a token from the page lands here: its canvas-submit and amigo token lines go to bot.log
            with contextlib.redirect_stdout(sys.stderr):  # a token saved here reprovisions, which prints its steps
                answers = relay.fetch(cfg, now_utc())
            print(json.dumps({"respuestas": answers}, ensure_ascii=False) if args.json else
                  "\n\n".join(a["respuesta"] for a in answers) or "Nada nuevo en el relé.")
            return 0
        if args.cmd == "portal-worker":
            from espol_bot import portal_login
            _logging(cfg)
            return portal_login.run_worker(cfg, args.mailbox, now_utc())
        if args.cmd == "academico":
            return _portal(cfg, args)
        if args.cmd == "calendario-espol":
            from datetime import timedelta

            from espol_bot import espol_calendar
            now = now_utc()
            saved = espol_calendar.refresh(cfg, now, force=True)
            copy = espol_calendar.load(cfg)
            if not saved:
                print(f"⚠️ No pude leer {espol_calendar.URL}: {(copy or {}).get('error')}. Sigo con la copia anterior.")
            today = now.astimezone(cfg.core.tz).date()
            upcoming = espol_calendar.between(copy, today, today + timedelta(days=args.dias))
            print(f"{len((copy or {}).get('entries') or [])} fechas guardadas; las de los próximos {args.dias} días:")
            for entry in upcoming:
                print(f"  {espol_calendar.when(entry)} — {entry['what']}")
            return 0 if saved else 1
        if args.cmd in ("amigo", "whatsapp-grupo", "whatsapp-comando"):
            _logging(cfg)
            return _friends(cfg, args)
        if args.cmd == "dev":
            from espol_bot import dev
            _logging(cfg)
            return dev.run(cfg, Path(args.job))
        if args.cmd == "groups":
            _logging(cfg)
            print(json.dumps(_groups(cfg, args), ensure_ascii=False))
            return 0
        _logging(cfg)
        if args.cmd == "ocr":
            from aula_core import Aula
            read = Aula(cfg.core, background=True).read_scans(seconds=args.segundos)
            if read:
                logging.info("OCR: %d página(s) escaneada(s) leída(s)", read)
            return 0
        if args.cmd in ("sondeo", "resumen") and args.todos:
            from espol_bot import maintenance_service, poll_service
            limit = args.limite or poll_service.LIMIT
            if args.cmd == "sondeo" and args.servicio:
                poll_service.serve(cfg, limit)
            runs = poll_service.run_all(cfg, args.cmd, limit)
            print(maintenance_service.summary(runs, args.cmd))
            return 1 if any(r.error for r in runs) else 0
        if args.cmd == "mantenimiento" and args.todos:
            from espol_bot import maintenance_service as service
            limit = args.limite or service.LIMIT
            if args.cada:
                service.serve(cfg, args.cada, limit)
            runs = service.run_all(cfg, limit)
            print(service.summary(runs))
            return 1 if any(r.error for r in runs) else 0
        if args.cmd == "resembrar":
            return _reseed(cfg, from_stdin=args.stdin)
        if args.cmd == "agenda":
            return _agenda(cfg, args.curso)
        if args.cmd == "mcp":
            return _mcp(cfg, args.bot, args.curso, args.hermes_home)
        if args.cmd == "boton":
            from espol_bot import botones
            print(json.dumps(botones.handle(cfg, args.datos, now_utc()), ensure_ascii=False))
            return 0
        if args.cmd in ("canvas-form", "canvas-submit"):
            from espol_bot import token_form
            result = (token_form.open_form(cfg, now_utc()) if args.cmd == "canvas-form"
                      else token_form.submit(cfg, sys.stdin.read(), now_utc()))
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.cmd == "saludo":
            print(json.dumps(_greeting(cfg, args.curso), ensure_ascii=False))
            return 0
        if args.cmd == "pagina":
            from espol_bot import herramientas
            from espol_bot.mcp_server import ToolError
            try:
                result = herramientas.page_image(cfg, args.curso, args.archivo_id, args.pagina, args.sesion)
            except ToolError as exc:
                result = {"error": str(exc)}
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.cmd == "notes":
            from espol_bot import notes
            notes.scan(cfg, now_utc())
            return 0
        if args.cmd == "foto":
            from espol_bot import herramientas
            from espol_bot.mcp_server import ToolError
            try:
                code = args.curso or herramientas.subject_code(cfg, args.materia or "")
                result = herramientas.entry_image(cfg, code, args.entrada)
            except ToolError as exc:
                result = {"error": str(exc)}
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.cmd == "quiz-respuesta":
            from espol_bot import quiz
            answer = quiz.record_answer(cfg.core, args.curso, args.poll_id, args.opciones, now_utc())
            print(json.dumps({"respuesta": answer}, ensure_ascii=False))
            return 0
        if args.cmd == "contexto":
            from aula_core import store as core_store
            from espol_bot import conversation, equipo, materias, store
            conn = store.ensure(core_store.connect(cfg.core.db_path))
            subjects = equipo.propose(cfg, conn)[0] if cfg.friend or not cfg.telegram else materias.load(cfg.core)
            now = now_utc()
            message = "" if sys.stdin.isatty() else sys.stdin.read()
            conversation.note_turn(conn, subjects, args.sesion, message, now)
            text = conversation.context(conn, cfg.core, now, chat=args.chat, chat_type=args.tipo, session=args.sesion,
                                        subjects=subjects, message=message)
            print(json.dumps({"contexto": text}, ensure_ascii=False))
            return 0
        if args.cmd == "citas":
            from espol_bot import herramientas
            from espol_bot.mcp_server import ToolError
            try:
                result = herramientas.check_citations(cfg, args.curso, sys.stdin.read(), args.sesion)
            except ToolError as exc:  # a subject no longer in materias.toml: the answer goes as it is
                logging.warning("citas: %s", exc)
                result = {}
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.cmd in ("bot-creado", "token"):
            from espol_bot import equipo
            result = (equipo.managed_bot_created(cfg, args.bot_id) if args.cmd == "bot-creado"
                      else equipo.register_token(cfg, sys.stdin.read()))
            logging.info("%s: materia=%s", args.cmd, result.get("materia"))
            print(json.dumps(result, ensure_ascii=False))
            return 0
        from espol_bot.poller import Bot
        telegram = _sender(cfg)
        if args.cmd == "probar" and not cfg.telegram:  # a friend's Vinci, or the captain's with Telegram off
            telegram.send("✅ <b>Prueba</b>: Vinci puede escribirte por WhatsApp.")
            print("Mensaje de prueba enviado.")
            return 0
        if args.cmd == "probar":
            telegram.send("✅ <b>Prueba</b>: Vinci puede escribirte por Telegram.")
            print("Mensaje de prueba enviado.")
            if not telegram.get_me().get("can_manage_bots"):
                print("💡 Para que Vinci cree los bots de materia con un toque: en @BotFather abre la Mini App, "
                      "elige a Vinci y activa la opción para que gestione otros bots. (Sin eso, Vinci te guía "
                      "paso a paso con /newbot.)")
            return 0
        with file_lock(cfg.core.data_dir, "bot.lock"):
            bot = Bot(cfg, telegram)
            if args.cmd == "dashboard":
                from espol_bot import dashboard
                url = dashboard.publish(bot.conn, cfg, telegram, bot.team, bot.aula.now(), force=True)
                print(f"Botón «{dashboard.BUTTON}» al día ({len(url)} caracteres en su enlace)." if url else
                      "El dashboard está apagado: dashboard.url está vacío en config.toml.")
                return 0
            if args.cmd == "sondeo":
                result = bot.poll()
            elif args.cmd == "mantenimiento":
                result = bot.maintenance()
            else:
                result = bot.summary()
        logging.info("%s: %d mensajes, %d eventos, %d recordatorios, error=%s",
                     args.cmd, len(result.sent), result.events, result.reminders, result.error)
        if args.cmd == "sondeo":  # after bot.lock: the token renewal never waits for a scanned book
            bot.read_scans()
        return 0
    except (ConfigError, TelegramError) as exc:
        if args.cmd == "agenda":  # never wake the model over a config problem
            print('{"wakeAgent": false}')
        print(f"Vinci: {exc}", file=sys.stderr)
        return 0 if args.cmd == "agenda" else 1


if __name__ == "__main__":
    raise SystemExit(main())
