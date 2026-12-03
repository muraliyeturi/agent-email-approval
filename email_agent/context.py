"""Per-poll state shared by the tools of the triage agent and the order-report sub-agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from email_agent.config import Config
from email_agent.guardrails import AuditLog, RateLimiter
from email_agent.integrations.gmail import GmailClient
from email_agent.integrations.shopify import ShopifyClient


@dataclass
class PollContext:
    config: Config
    gmail: GmailClient
    shopify: ShopifyClient | None
    candidates: dict[str, dict]          # message id -> email metadata (+ "kind"), from this poll only
    limiter: RateLimiter
    audit: AuditLog
    results: dict[str, str] = field(default_factory=dict)   # message id -> outcome
    reports: dict[str, Any] = field(default_factory=dict)   # message id -> Report

    @property
    def dry_run(self) -> bool:
        return self.config.dry_run

    def lookup(self, message_id: str, kind: str | None = None) -> tuple[dict | None, str | None]:
        msg = self.candidates.get(message_id)
        if msg is None:
            return None, f"{message_id} is not a pending email from this poll."
        if message_id in self.results:
            return None, f"already handled: {self.results[message_id]}"
        if kind and msg["kind"] != kind:
            return None, f"{message_id} is a {msg['kind']} email, not {kind}."
        return msg, None

    def done(self, message_id: str, outcome: str) -> None:
        if not self.dry_run:
            self.gmail.mark_processed(message_id)
        self.results[message_id] = outcome
        self.audit.write("email_handled", message_id=message_id, outcome=outcome, dry_run=self.dry_run)


def text(s: str, is_error: bool = False) -> dict:
    """MCP tool result."""
    out: dict = {"content": [{"type": "text", "text": s}]}
    if is_error:
        out["is_error"] = True
    return out
