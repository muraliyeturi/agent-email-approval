"""Tools for the order-report sub-agent: fetch today's orders, send the report."""

from __future__ import annotations

import json
import logging

from claude_agent_sdk import tool

from email_agent.context import PollContext, text
from email_agent.guardrails import check_outgoing_text
from email_agent.reports import build_report

log = logging.getLogger(__name__)


def order_report_tools(ctx: PollContext) -> list:
    @tool(
        "get_todays_orders",
        "Fetch today's Shopify orders (shop timezone) for an order_report email, build the "
        "CSV report and return summary figures.",
        {"message_id": str},
    )
    async def get_todays_orders(args: dict) -> dict:
        msg, err = ctx.lookup(args["message_id"], "order_report")
        if err:
            return text(f"Error: {err}", is_error=True)
        shop, date, orders = ctx.shopify.todays_orders()
        report = build_report(shop, date, orders)
        ctx.config.reports_dir.mkdir(exist_ok=True)
        (ctx.config.reports_dir / report.filename).write_bytes(report.csv_bytes)
        ctx.reports[msg["id"]] = report
        log.info("Built %s with %d orders", report.filename, len(orders))
        return text(json.dumps(report.summary))

    @tool(
        "reply_with_report",
        "Reply to the requester of an order_report email with the CSV report attached. "
        "Call once, after get_todays_orders.",
        {"message_id": str, "body_text": str},
    )
    async def reply_with_report(args: dict) -> dict:
        msg, err = ctx.lookup(args["message_id"], "order_report")
        if err:
            return text(f"Error: {err}", is_error=True)
        report = ctx.reports.get(msg["id"])
        if report is None:
            return text("Error: call get_todays_orders first.", is_error=True)
        body = args["body_text"]
        if problem := (check_outgoing_text(body) or ctx.limiter.check()):  # re-checked here, not only in the hook
            return text(f"Error: {problem}", is_error=True)
        if ctx.dry_run:
            log.info("[DRY RUN] would reply to %s with %s:\n%s", msg["from_address"], report.filename, body)
        else:
            ctx.gmail.reply(msg, body, attachments=[(report.filename, report.csv_bytes, "text/csv")])
            log.info("Sent %s to %s", report.filename, msg["from_address"])
        ctx.limiter.record()
        ctx.done(msg["id"], "order report sent")
        return text("Report sent." + (" (dry run, nothing sent)" if ctx.dry_run else ""))

    return [get_todays_orders, reply_with_report]
