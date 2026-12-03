from unittest.mock import MagicMock

import pytest

from email_agent.config import Config
from email_agent.context import PollContext
from email_agent.guardrails import AuditLog, RateLimiter


def make_email(i: str, subject: str, kind: str, sender: str = "boss@x.com") -> dict:
    return {"id": i, "thread_id": "t" + i, "from": f"Boss <{sender}>", "from_address": sender,
            "subject": subject, "date": "", "message_id_header": f"<{i}@x>", "references": "",
            "snippet": "", "label_ids": [], "kind": kind}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    for k in ("ALLOWED_SENDERS", "DRY_RUN", "SHOPIFY_SHOP", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text(f"ALLOWED_SENDERS=boss@x.com,@corp.com\nDRY_RUN=false\nSHOPIFY_SHOP=s\n"
                   f"SHOPIFY_CLIENT_SECRET=topsecret\nANTHROPIC_API_KEY=sk-test\n"
                   f"REPORTS_DIR={tmp_path}/reports\nAUDIT_LOG={tmp_path}/audit.jsonl\n"
                   f"AGENT_WORKSPACE={tmp_path}/ws\nMAX_EMAILS_PER_POLL=2\nMAX_REPLIES_PER_HOUR=3\n")
    return Config.load(env)


@pytest.fixture
def ctx(cfg):
    shopify = MagicMock()
    shopify.todays_orders.return_value = (
        {"name": "S", "ianaTimezone": "UTC", "currencyCode": "USD"}, "2026-12-03", [])
    return PollContext(
        config=cfg, gmail=MagicMock(), shopify=shopify,
        candidates={"m1": make_email("m1", "Approval", "approval"),
                    "m2": make_email("m2", "Order report", "order_report"),
                    "m3": make_email("m3", "Approval 2", "approval")},
        limiter=RateLimiter(per_poll=cfg.max_emails_per_poll, per_hour=cfg.max_replies_per_hour),
        audit=AuditLog(cfg.audit_log),
    )
