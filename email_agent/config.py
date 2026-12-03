"""Configuration, read from .env and the environment.

.env is parsed with dotenv_values instead of being loaded into os.environ: the
Agent SDK starts the Claude Code CLI with the parent's environment, and the
Shopify and Gmail secrets have no business there. Only what the CLI needs is
passed to it explicitly (see Config.agent_env).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

MODEL = "claude-opus-5-5"


def _bool(v: str | None, default: bool) -> bool:
    return default if v is None or v == "" else v.strip().lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Config:
    allowed_senders: frozenset[str]
    allow_any_sender: bool
    dry_run: bool
    run_once: bool
    poll_interval_seconds: int
    approval_keyword: str
    order_report_keyword: str
    reply_text: str
    processed_label: str
    gmail_credentials_file: Path
    gmail_token_file: Path
    reports_dir: Path
    audit_log: Path
    workspace: Path
    max_emails_per_poll: int
    max_replies_per_hour: int
    max_budget_usd_per_poll: float
    shopify_shop: str
    shopify_api_version: str
    model: str = MODEL
    # Secrets: excluded from repr so they never end up in logs.
    anthropic_api_key: str = field(default="", repr=False)
    shopify_access_token: str = field(default="", repr=False)
    shopify_client_id: str = field(default="", repr=False)
    shopify_client_secret: str = field(default="", repr=False)

    @classmethod
    def load(cls, env_file: str | Path = ".env") -> "Config":
        values = {**dotenv_values(env_file), **os.environ}  # real environment overrides .env
        get = lambda k, d="": (values.get(k) or d).strip()  # noqa: E731
        return cls(
            allowed_senders=frozenset(s.strip().lower() for s in get("ALLOWED_SENDERS").split(",") if s.strip()),
            allow_any_sender=_bool(values.get("ALLOW_ANY_SENDER"), False),
            dry_run=_bool(values.get("DRY_RUN"), True),
            run_once=_bool(values.get("RUN_ONCE"), False),
            poll_interval_seconds=int(get("POLL_INTERVAL_SECONDS", "300")),
            approval_keyword=get("SUBJECT_KEYWORD", "approval"),
            order_report_keyword=get("ORDER_REPORT_KEYWORD", "order report"),
            reply_text=get("REPLY_TEXT", "Approved"),
            processed_label=get("PROCESSED_LABEL", "approval-agent/processed"),
            gmail_credentials_file=Path(get("GMAIL_CREDENTIALS_FILE", "credentials.json")).resolve(),
            gmail_token_file=Path(get("GMAIL_TOKEN_FILE", "token.json")).resolve(),
            reports_dir=Path(get("REPORTS_DIR", "reports")).resolve(),
            audit_log=Path(get("AUDIT_LOG", "logs/audit.jsonl")).resolve(),
            workspace=Path(get("AGENT_WORKSPACE", ".agent-workspace")).resolve(),
            max_emails_per_poll=int(get("MAX_EMAILS_PER_POLL", "10")),
            max_replies_per_hour=int(get("MAX_REPLIES_PER_HOUR", "30")),
            max_budget_usd_per_poll=float(get("MAX_BUDGET_USD_PER_POLL", "1.00")),
            shopify_shop=get("SHOPIFY_SHOP"),
            shopify_api_version=get("SHOPIFY_API_VERSION", "2026-10"),
            anthropic_api_key=get("ANTHROPIC_API_KEY"),
            shopify_access_token=get("SHOPIFY_ACCESS_TOKEN"),
            shopify_client_id=get("SHOPIFY_CLIENT_ID"),
            shopify_client_secret=get("SHOPIFY_CLIENT_SECRET"),
        )

    def validate(self) -> None:
        if not self.allowed_senders and not self.allow_any_sender:
            raise SystemExit("Set ALLOWED_SENDERS (or ALLOW_ANY_SENDER=true) before running.")

    def agent_env(self) -> dict[str, str]:
        """Extra environment for the Claude Code CLI subprocess."""
        env = {
            # Auto memory is loaded and written regardless of setting_sources: switch it off.
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            # Blank out tool secrets in case they were exported in the parent shell.
            "SHOPIFY_ACCESS_TOKEN": "",
            "SHOPIFY_CLIENT_SECRET": "",
        }
        if self.anthropic_api_key:
            env["ANTHROPIC_API_KEY"] = self.anthropic_api_key
        return env
