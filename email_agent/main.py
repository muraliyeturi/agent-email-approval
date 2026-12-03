"""Entry point: the poll loop.

Every POLL_INTERVAL_SECONDS: filter the inbox in code; if anything is pending,
run the triage agent (Claude Agent SDK query()) on it. Idle polls never start an agent.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from claude_agent_sdk import AssistantMessage, ClaudeSDKError, ResultMessage, TextBlock, query

from email_agent.agents.triage import build_options
from email_agent.config import Config
from email_agent.context import PollContext
from email_agent.guardrails import AuditLog, RateLimiter
from email_agent.inbox import find_candidates
from email_agent.integrations.gmail import GmailClient
from email_agent.integrations.shopify import ShopifyClient

log = logging.getLogger("email_agent")


class Agent:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.gmail = GmailClient(str(cfg.gmail_credentials_file), str(cfg.gmail_token_file), cfg.processed_label)
        self.shopify = self._make_shopify()
        self.limiter = RateLimiter(per_poll=cfg.max_emails_per_poll, per_hour=cfg.max_replies_per_hour)
        self.audit = AuditLog(cfg.audit_log)
        self.dry_run_handled: set[str] = set()  # dry-run labels nothing in Gmail; remember here instead

    def _make_shopify(self) -> ShopifyClient | None:
        if not self.cfg.shopify_shop:
            log.info("SHOPIFY_SHOP not set: order-report emails are ignored.")
            return None
        return ShopifyClient(
            shop=self.cfg.shopify_shop,
            api_version=self.cfg.shopify_api_version,
            access_token=self.cfg.shopify_access_token,
            client_id=self.cfg.shopify_client_id,
            client_secret=self.cfg.shopify_client_secret,
        )

    async def poll(self) -> None:
        candidates = find_candidates(self.cfg, self.gmail, self.shopify is not None, self.dry_run_handled)
        if not candidates:
            log.info("No pending emails.")
            return

        log.info("Found %d pending email(s).", len(candidates))
        self.limiter.new_poll()
        ctx = PollContext(config=self.cfg, gmail=self.gmail, shopify=self.shopify,
                          candidates=candidates, limiter=self.limiter, audit=self.audit)
        self.audit.write("poll_start", dry_run=self.cfg.dry_run,
                         emails=[{"id": m["id"], "kind": m["kind"], "from": m["from_address"]}
                                 for m in candidates.values()])

        summary = ""
        async for message in query(prompt="Process the pending emails.", options=build_options(ctx)):
            if isinstance(message, AssistantMessage) and message.parent_tool_use_id is None:
                summary = " ".join(b.text for b in message.content if isinstance(b, TextBlock)) or summary
            elif isinstance(message, ResultMessage):
                self.audit.write("poll_end", subtype=message.subtype, is_error=message.is_error,
                                 turns=message.num_turns, cost_usd=message.total_cost_usd,
                                 denials=message.permission_denials, results=ctx.results)
                if message.is_error or message.subtype != "success":
                    log.error("Agent run ended with %s: %s", message.subtype, message.errors or message.result)
                log.info("Run finished (%d turns, $%.4f). %s", message.num_turns,
                         message.total_cost_usd or 0, summary.strip())

        if self.cfg.dry_run:
            self.dry_run_handled.update(ctx.results)
        if unhandled := set(candidates) - set(ctx.results):
            log.warning("Left unhandled this run (will retry next poll): %s", sorted(unhandled))

    async def run(self) -> None:
        watching = [self.cfg.approval_keyword] + ([self.cfg.order_report_keyword] if self.shopify else [])
        log.info("Watching %s every %ds for subjects %s%s", self.gmail.my_address,
                 self.cfg.poll_interval_seconds, watching, " [DRY RUN]" if self.cfg.dry_run else "")
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)

        while not stop.is_set():
            try:
                await self.poll()
            except ClaudeSDKError as e:
                log.error("Agent SDK error: %s", e)
            except Exception:
                log.exception("Poll failed")
            if self.cfg.run_once:
                break
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.cfg.poll_interval_seconds)
            except asyncio.TimeoutError:
                pass
        log.info("Stopped.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = Config.load()
    cfg.validate()
    asyncio.run(Agent(cfg).run())


if __name__ == "__main__":
    main()
