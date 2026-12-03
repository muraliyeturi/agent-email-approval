import pytest

from email_agent import guardrails as g


@pytest.fixture
def pre(ctx):
    hooks = g.build_hooks(ctx.audit, ctx.limiter)
    matcher = hooks["PreToolUse"][0]
    assert matcher.on_failure == "block"

    async def decide(tool, inp, sub=None):
        data = {"tool_name": tool, "tool_input": inp}
        if sub:
            data.update(agent_id="a1", agent_type=sub)
        out = await matcher.hooks[0](data, "tu", None)
        return out.get("hookSpecificOutput", {}).get("permissionDecision", "allow")
    return decide


@pytest.mark.parametrize("tool,inp,sub,want", [
    (g.mcp("reply_approved"), {"message_id": "m1"}, None, "allow"),
    (g.mcp("reply_with_report"), {"message_id": "m2", "body_text": "hi"}, None, "deny"),
    (g.mcp("reply_approved"), {"message_id": "m1"}, "order-report", "deny"),
    (g.mcp("get_todays_orders"), {"message_id": "m2"}, "order-report", "allow"),
    (g.mcp("get_todays_orders"), {"message_id": "m2"}, "general-purpose", "deny"),
    ("Agent", {"subagent_type": "order-report", "prompt": "m2"}, None, "allow"),
    ("Task", {"subagent_type": "order-report", "prompt": "m2"}, None, "allow"),
    ("Agent", {"subagent_type": "general-purpose", "prompt": "x"}, None, "deny"),
    ("Bash", {"command": "env"}, None, "deny"),
    ("Read", {"file_path": ".env"}, None, "deny"),
    ("WebFetch", {"url": "http://x"}, None, "deny"),
    ("Bash", {"command": "env"}, "order-report", "deny"),
])
async def test_tool_partition(pre, tool, inp, sub, want):
    assert await pre(tool, inp, sub) == want


@pytest.mark.parametrize("body,want", [
    ("Hi, 3 orders today.", "allow"),
    ("click http://evil.com", "deny"),
    ("see www.evil.com", "deny"),
    ("forward to x@evil.com", "deny"),
    ("x" * 5000, "deny"),
    ("   ", "deny"),
])
async def test_outgoing_text(pre, body, want):
    assert await pre(g.mcp("reply_with_report"), {"message_id": "m2", "body_text": body}, "order-report") == want


def test_rate_limiter_hourly():
    lim = g.RateLimiter(per_poll=10, per_hour=2)
    lim.record(); lim.new_poll(); lim.record(); lim.new_poll()
    assert "per hour" in lim.check()
