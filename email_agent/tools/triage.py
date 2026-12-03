"""Tools for the triage agent: list, approve, skip."""

from __future__ import annotations

import json
import logging

from claude_agent_sdk import tool

from email_agent.context import PollContext, text

log = logging.getLogger(__name__)


def triage_tools(ctx: PollContext) -> list:
    @tool("list_pending_emails", "List the unread request emails from this poll that still need handling.", {})
    async def list_pending_emails(args: dict) -> dict:
        pending = [
            {k: m[k] for k in ("id", "kind", "from", "subject", "date", "snippet")}
            for mid, m in ctx.candidates.items()
            if mid not in ctx.results
        ]
        return text(json.dumps(pending))

    @tool(
        "reply_approved",
        'Reply "Approved" in an approval email\'s thread, then mark it read and processed.',
        {"message_id": str},
    )
    async def reply_approved(args: dict) -> dict:
        msg, err = ctx.lookup(args["message_id"], "approval")
        if err:
            return text(f"Error: {err}", is_error=True)
        if problem := ctx.limiter.check():
            return text(f"Error: {problem}", is_error=True)
        if ctx.dry_run:
            log.info("[DRY RUN] would reply %r to %s (%s)", ctx.config.reply_text, msg["from_address"], msg["subject"])
        else:
            ctx.gmail.reply(msg, ctx.config.reply_text)
            log.info("Replied %r to %s (%s)", ctx.config.reply_text, msg["from_address"], msg["subject"])
        ctx.limiter.record()
        ctx.done(msg["id"], "approved")
        return text("Replied and marked processed." + (" (dry run, nothing sent)" if ctx.dry_run else ""))

    @tool(
        "skip_email",
        "Leave an email without replying and mark it processed so it is not checked again.",
        {"message_id": str, "reason": str},
    )
    async def skip_email(args: dict) -> dict:
        msg, err = ctx.lookup(args["message_id"])
        if err:
            return text(f"Error: {err}", is_error=True)
        log.info("Skipped %s (%s): %s", msg["id"], msg["subject"], args["reason"][:200])
        ctx.done(msg["id"], f"skipped: {args['reason'][:200]}")
        return text("Skipped and marked processed." + (" (dry run)" if ctx.dry_run else ""))

    return [list_pending_emails, reply_approved, skip_email]
