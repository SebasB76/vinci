"""{{MARKER}}. Se sobrescribe cada vez que corres setup.sh.

The groups profile (src/espol_bot/groups.py): Vinci as one more member of any WhatsApp group.

- pre_llm_call: every turn ends with `espol-bot groups context`: the clock, the group as Vinci understands it, its
  roles, goals, corrections and mode, who writes and whether they are an admin, and what the group said since Vinci
  last spoke. In a private chat, that person's groups.
- pre_tool_call: each call to the groups tools gets the chat and every id of whoever wrote (`_canal`), so a tool
  never trusts a group or a name the model passes. Hermes' memory and past-chat search are off in this profile:
  they would carry one group's talk into another.
"""

import json
import logging
import os
import subprocess

logger = logging.getLogger("vinci-groups")

BOT = "{{BOT}}"
ENV = {"AULA_CONFIG": "{{CONFIG}}", "AULA_SECRETS": "{{SECRETS}}", "HERMES_BIN": "{{HERMES}}"}
MCP_TOOLS = ("mcp__groups__",)
CHANNEL_ARG = "_canal"  # mcp_server.CHANNEL_ARG


def register(ctx):
    ctx.register_hook("pre_llm_call", _turn_context)
    ctx.register_hook("pre_tool_call", _before_tool)


def _env():
    drop = ("PYTHONPATH", "PYTHONHOME", "AULA_DATA_DIR", "ESPOL_AMIGO")
    return {**{k: v for k, v in os.environ.items() if k not in drop}, **ENV}


def _session():
    from gateway.session_context import get_session_env
    return {key: get_session_env(f"HERMES_SESSION_{key}", "") for key in
            ("PLATFORM", "CHAT_ID", "CHAT_TYPE", "USER_ID", "USER_ID_ALT", "USER_NAME", "KEY")}


def _channel():
    s = _session()
    return {"canal": s["PLATFORM"], "tipo": s["CHAT_TYPE"], "sesion": s["KEY"],
            "chat": f"{s['PLATFORM']}:{s['CHAT_ID']}" if s["PLATFORM"] and s["CHAT_ID"] else "",
            "sender": [i for i in (s["USER_ID"], s["USER_ID_ALT"]) if i], "name": s["USER_NAME"]}


def _turn_context(**_):
    try:
        s = _session()
        if s["PLATFORM"] != "whatsapp":
            return None
        proc = subprocess.run([BOT, "groups", "context", "--chat", s["CHAT_ID"], "--name", s["USER_NAME"],
                               "--sender", ",".join(i for i in (s["USER_ID"], s["USER_ID_ALT"]) if i), "--json"],
                              capture_output=True, text=True, timeout=20, env=_env())
        text = json.loads(proc.stdout or "{}").get("contexto")
        return {"context": text} if text else None
    except Exception as exc:  # the turn goes on without it
        logger.warning("contexto del grupo: %s", exc)
        return None


def _before_tool(tool_name="", args=None, **_):
    if tool_name.startswith(MCP_TOOLS):  # always set, so a value the model made up never gets through
        try:
            return {"action": "modify", "args": {CHANNEL_ARG: _channel()}}
        except Exception as exc:
            logger.warning("no supe de qué chat viene la llamada: %s", exc)
    return None
