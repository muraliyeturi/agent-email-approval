"""Deterministic inbox filtering, done in code before any agent runs."""

from __future__ import annotations

import logging

from email_agent.config import Config
from email_agent.integrations.gmail import GmailClient

log = logging.getLogger(__name__)


def sender_allowed(cfg: Config, address: str) -> bool:
    if cfg.allow_any_sender:
        return True
    domain = address.rsplit("@", 1)[-1]
    return address in cfg.allowed_senders or f"@{domain}" in cfg.allowed_senders


def classify(cfg: Config, subject: str, reports_enabled: bool) -> str | None:
    s = subject.lower()
    if reports_enabled and cfg.order_report_keyword.lower() in s:
        return "order_report"
    if cfg.approval_keyword.lower() in s:
        return "approval"
    return None


def find_candidates(cfg: Config, gmail: GmailClient, reports_enabled: bool, skip_ids: set[str]) -> dict[str, dict]:
    subjects = f'subject:"{cfg.approval_keyword}"'
    if reports_enabled:
        subjects = f'{{{subjects} subject:"{cfg.order_report_keyword}"}}'  # {a b} = OR in Gmail search
    query = f'is:unread in:inbox {subjects} -label:{cfg.processed_label.replace("/", "-")}'
    candidates: dict[str, dict] = {}
    for msg in gmail.search(query):
        if gmail.processed_label_id in msg["label_ids"] or msg["id"] in skip_ids:
            continue
        kind = classify(cfg, msg["subject"], reports_enabled)
        if kind is None:
            continue  # Gmail subject search is word-based; re-check exactly
        if msg["from_address"] == gmail.my_address:
            continue  # never answer our own mail
        if not sender_allowed(cfg, msg["from_address"]):
            log.warning("Ignoring %s from non-allowed sender %s", msg["id"], msg["from_address"])
            continue
        msg["kind"] = kind
        candidates[msg["id"]] = msg
        if len(candidates) >= cfg.max_emails_per_poll:
            log.warning("More than %d pending emails; the rest wait for the next poll.", cfg.max_emails_per_poll)
            break
    return candidates
