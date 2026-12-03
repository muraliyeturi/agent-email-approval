from email_agent.agents.triage import build_options
from email_agent.guardrails import ORDER_REPORT_TOOLS
from email_agent.tools.order_report import order_report_tools
from email_agent.tools.triage import triage_tools


def handlers(ctx):
    return {t.name: t.handler for t in triage_tools(ctx) + order_report_tools(ctx)}


async def test_message_binding_and_flow(ctx):
    t = handlers(ctx)
    assert (await t["reply_approved"]({"message_id": "nope"}))["is_error"]
    assert (await t["reply_approved"]({"message_id": "m2"}))["is_error"]          # wrong kind
    assert (await t["reply_with_report"]({"message_id": "m2", "body_text": "hi"}))["is_error"]  # before fetch
    assert not (await t["reply_approved"]({"message_id": "m1"})).get("is_error")
    assert (await t["reply_approved"]({"message_id": "m1"}))["is_error"]          # no double reply
    ctx.gmail.reply.assert_called_once_with(ctx.candidates["m1"], "Approved")

    await t["get_todays_orders"]({"message_id": "m2"})
    assert (await t["reply_with_report"]({"message_id": "m2", "body_text": "www.evil.com"}))["is_error"]
    assert not (await t["reply_with_report"]({"message_id": "m2", "body_text": "No orders today."})).get("is_error")
    assert ctx.gmail.reply.call_args.kwargs["attachments"][0][0] == "orders-2026-12-03.csv"
    assert ctx.results == {"m1": "approved", "m2": "order report sent"}

    r = await t["reply_approved"]({"message_id": "m3"})                           # per-poll cap = 2
    assert r["is_error"] and "per poll" in r["content"][0]["text"]


async def test_dry_run_sends_nothing(ctx, monkeypatch):
    import dataclasses
    ctx.config = dataclasses.replace(ctx.config, dry_run=True)
    t = handlers(ctx)
    await t["reply_approved"]({"message_id": "m1"})
    ctx.gmail.reply.assert_not_called()
    ctx.gmail.mark_processed.assert_not_called()


def test_options_are_locked_down(ctx):
    o = build_options(ctx)
    assert o.permission_mode == "dontAsk" and o.setting_sources == [] and o.strict_mcp_config
    assert set(o.tools) == {"Agent", "Task"}
    assert set(o.agents["order-report"].tools) == ORDER_REPORT_TOOLS
    assert o.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert o.env["SHOPIFY_CLIENT_SECRET"] == "" and o.env["ANTHROPIC_API_KEY"] == "sk-test"


def test_no_shopify_means_no_subagent(ctx):
    ctx.shopify = None
    o = build_options(ctx)
    assert o.tools == [] and o.agents == {}
