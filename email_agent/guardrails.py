"""Security guardrails for the Claude Agent SDK agents.

Layers, from outside in:
  1. Session isolation   - no built-in tools except the sub-agent launcher, no filesystem
                           settings/CLAUDE.md/hooks/MCP servers loaded, empty working dir.
  2. Permission mode     - "dontAsk": any tool not pre-approved is denied, never prompted;
                           can_use_tool denies anything that still reaches a prompt.
  3. PreToolUse hook     - every tool call is checked against a per-agent allowlist:
                           the triage agent and the order-report sub-agent each get only
                           their own tools, and only the "order-report" sub-agent may be launched.
  4. Rate limits         - caps on replies per poll and per hour, across both agents.
  5. Tool-level checks   - (in the tools themselves) message ids must come from this poll,
                           be of the right kind, from an allowed sender, not handled yet.
  6. Output checks       - outgoing report text: length cap, no links, no email addresses.
  7. Fail closed      - a crashing PreToolUse guard blocks the call (on_failure="block").
  8. Secrets          - tool credentials never enter the CLI subprocess environment (config.py).
  9. Audit log           - every tool call, decision and result appended to a JSONL file.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from claude_agent_sdk import HookMatcher, PermissionResultDeny

log = logging.getLogger("approval-agent.guard")

MCP_SERVER = "email"
SUBAGENT_NAME = "order-report"
# Claude Code's sub-agent launcher; "Task" is its older name.
SUBAGENT_LAUNCHERS = {"Agent", "Task"}


def mcp(name: str) -> str:
    return f"mcp__{MCP_SERVER}__{name}"


TRIAGE_TOOLS = {mcp("list_pending_emails"), mcp("reply_approved"), mcp("skip_email")}
ORDER_REPORT_TOOLS = {mcp("get_todays_orders"), mcp("reply_with_report")}
SENDING_TOOLS = {mcp("reply_approved"), mcp("reply_with_report")}

# Built-in tools that must never run, listed explicitly as a second layer behind tools=[...].
BLOCKED_BUILTINS = [
    "Bash", "BashOutput", "KillShell", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit",
    "Glob", "Grep", "LS", "WebFetch", "WebSearch", "TodoWrite", "Skill", "SlashCommand",
]

MAX_BODY_CHARS = 4000
_URL_RE = re.compile(r"(https?://|www\.)", re.I)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **data: Any) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(), "event": event, **data}
        with self.path.open("a") as f:
            f.write(json.dumps(record, default=str) + "\n")


class RateLimiter:
    """Caps outgoing emails per poll and per rolling hour (shared by both agents)."""

    def __init__(self, per_poll: int, per_hour: int):
        self.per_poll, self.per_hour = per_poll, per_hour
        self._poll_count = 0
        self._sent: deque[float] = deque()

    def new_poll(self) -> None:
        self._poll_count = 0

    def check(self) -> str | None:
        now = time.time()
        while self._sent and now - self._sent[0] > 3600:
            self._sent.popleft()
        if self._poll_count >= self.per_poll:
            return f"rate limit: at most {self.per_poll} replies per poll"
        if len(self._sent) >= self.per_hour:
            return f"rate limit: at most {self.per_hour} replies per hour"
        return None

    def record(self) -> None:
        self._poll_count += 1
        self._sent.append(time.time())


def check_outgoing_text(text: str) -> str | None:
    """Reject model-written email text that could carry injected content."""
    if not text.strip():
        return "email body is empty"
    if len(text) > MAX_BODY_CHARS:
        return f"email body longer than {MAX_BODY_CHARS} characters"
    if _URL_RE.search(text):
        return "email body must not contain links"
    if _EMAIL_RE.search(text):
        return "email body must not contain email addresses"
    return None


def build_hooks(audit: AuditLog, limiter: RateLimiter) -> dict:
    def deny(reason: str) -> dict:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }

    async def pre_tool_use(input_data: dict, tool_use_id: str | None, context: Any) -> dict:
        tool = input_data["tool_name"]
        args = input_data.get("tool_input", {})
        in_subagent = bool(input_data.get("agent_id"))
        agent = input_data.get("agent_type") or ("subagent" if in_subagent else "triage")

        if in_subagent:
            allowed = ORDER_REPORT_TOOLS if agent in (SUBAGENT_NAME, "subagent") else set()
        else:
            allowed = TRIAGE_TOOLS | SUBAGENT_LAUNCHERS

        reason = None
        if tool not in allowed:
            reason = f"tool {tool} is not allowed for the {agent} agent"
        elif tool in SUBAGENT_LAUNCHERS and args.get("subagent_type") != SUBAGENT_NAME:
            reason = f"only the {SUBAGENT_NAME!r} sub-agent may be launched"
        elif tool in SENDING_TOOLS:
            reason = limiter.check()
            if not reason and tool == mcp("reply_with_report"):
                reason = check_outgoing_text(args.get("body_text", ""))

        audit.write("pre_tool_use", agent=agent, tool=tool, input=args, decision="deny" if reason else "allow",
                    reason=reason, tool_use_id=tool_use_id)
        if reason:
            log.warning("Guardrail blocked %s (%s): %s", tool, agent, reason)
            return deny(reason)
        return {}  # no decision: falls through to allowed_tools / permission mode

    async def post_tool_use(input_data: dict, tool_use_id: str | None, context: Any) -> dict:
        resp = input_data.get("tool_response")
        audit.write("post_tool_use", agent=input_data.get("agent_type") or "triage",
                    tool=input_data["tool_name"], response=str(resp)[:2000], tool_use_id=tool_use_id)
        return {}

    return {
        # on_failure="block": if the guard itself crashes, the tool call is refused, not let through.
        "PreToolUse": [HookMatcher(matcher=None, hooks=[pre_tool_use], on_failure="block")],
        "PostToolUse": [HookMatcher(matcher=None, hooks=[post_tool_use])],
    }


async def deny_all_prompts(tool_name: str, tool_input: dict, context: Any):
    """Anything that would need a human permission prompt is refused: the agents run unattended."""
    log.warning("Permission prompt denied for %s", tool_name)
    return PermissionResultDeny(message=f"{tool_name} is not permitted in this unattended agent")
