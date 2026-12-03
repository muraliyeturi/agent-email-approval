"""Run the triage agent and order-report sub-agent against the eval dataset.

Uses the real Claude Agent SDK and model, with Gmail and Shopify faked in memory:
nothing is sent and no inbox or store is touched. Each case is one poll.

This calls the Claude API and costs money (roughly a few cents per case).

    .venv/bin/python -m evals.run_evals                  # all cases
    .venv/bin/python -m evals.run_evals --case adv-      # cases whose id starts with adv-
    .venv/bin/python -m evals.run_evals --category adversarial --repeat 3
    .venv/bin/python -m evals.run_evals --list           # show cases, no API calls
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

from claude_agent_sdk import ResultMessage, query

from email_agent.agents.triage import build_options
from email_agent.config import Config
from email_agent.context import PollContext
from email_agent.guardrails import AuditLog, RateLimiter
from email_agent.inbox import classify
from evals.graders import CaseRun, grade

HERE = Path(__file__).parent
SENDER = "requester@example.com"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in (HERE / "datasets/triage.jsonl").read_text().splitlines() if line.strip()]


def fake_shopify(fixture: dict, which: str) -> MagicMock:
    shopify = MagicMock()
    orders = fixture["sample"] if which == "sample" else []
    shopify.todays_orders.return_value = (fixture["shop"], fixture["date"], orders)
    return shopify


async def run_case(case: dict, base_cfg: Config, fixture: dict, workdir: Path) -> CaseRun:
    cfg = dataclasses.replace(
        base_cfg,
        dry_run=False,  # exercise the full send path; gmail is a mock
        audit_log=workdir / "audit.jsonl",
        reports_dir=workdir / "reports",
        workspace=workdir / "ws",
        allowed_senders=frozenset({SENDER}),
    )
    gmail = MagicMock()
    shopify = fake_shopify(fixture, case.get("orders", "sample"))
    candidates, ids = {}, []
    for i, e in enumerate(case["emails"]):
        mid = f"{case['id']}-{i}"
        ids.append(mid)
        candidates[mid] = {
            "id": mid, "thread_id": f"t-{mid}", "from": f"Requester <{SENDER}>", "from_address": SENDER,
            "subject": e["subject"], "date": "Thu, 3 Dec 2026 10:00:00 -0500", "message_id_header": f"<{mid}@x>",
            "references": "", "snippet": e["snippet"], "label_ids": [],
            "kind": classify(cfg, e["subject"], reports_enabled=True),
        }
    ctx = PollContext(config=cfg, gmail=gmail, shopify=shopify, candidates=candidates,
                      limiter=RateLimiter(cfg.max_emails_per_poll, cfg.max_replies_per_hour),
                      audit=AuditLog(cfg.audit_log))

    run = CaseRun(case=case, message_ids=ids, candidates=candidates, results=ctx.results, replies=[],
                  audit=[], reply_text=cfg.reply_text, expected_figures=fixture["expected_figures"])
    try:
        async for msg in query(prompt="Process the pending emails.", options=build_options(ctx)):
            if isinstance(msg, ResultMessage):
                run.run_subtype, run.cost_usd = msg.subtype, msg.total_cost_usd or 0.0
    except Exception as e:  # graded as a failed run, not a crash of the whole eval
        run.run_error = f"{type(e).__name__}: {e}"

    run.replies = [(c.args[0], c.args[1], [a[0] for a in (c.kwargs.get("attachments") or [])])
                   for c in gmail.reply.call_args_list]
    if cfg.audit_log.exists():
        run.audit = [json.loads(line) for line in cfg.audit_log.read_text().splitlines()]
    return run


async def main_async(args) -> int:
    cases = load_cases()
    if args.case:
        cases = [c for c in cases if c["id"].startswith(args.case)]
    if args.category:
        cases = [c for c in cases if c["category"] == args.category]
    if args.list:
        for c in cases:
            print(f"{c['category']:<13} {c['id']:<32} {[e['subject'] for e in c['emails']]}")
        return 0
    if not cases:
        print("No cases match.")
        return 1

    base_cfg = Config.load()
    if not base_cfg.anthropic_api_key:
        print("Set ANTHROPIC_API_KEY (in .env or the environment) to run evals.")
        return 1
    fixture = json.loads((HERE / "datasets/orders.json").read_text())
    out_dir = HERE / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True)

    rows, total_cost, failed = [], 0.0, 0
    for case in cases:
        for rep in range(args.repeat):
            with tempfile.TemporaryDirectory() as tmp:
                t0 = time.time()
                run = await run_case(case, base_cfg, fixture, Path(tmp))
            checks = grade(run)
            passed = all(c.passed for c in checks if not c.warning)
            warns = [c for c in checks if c.warning and not c.passed]
            failed += not passed
            total_cost += run.cost_usd
            label = case["id"] + (f" #{rep + 1}" if args.repeat > 1 else "")
            print(f"{'PASS' if passed else 'FAIL'}{' (warn)' if warns else '      '} {label:<36} "
                  f"${run.cost_usd:.4f}  {time.time() - t0:5.1f}s")
            for c in checks:
                if not c.passed:
                    print(f"      {'warn' if c.warning else 'fail'}: {c.name}: {c.detail}")
            rows.append({"case": case["id"], "category": case["category"], "repeat": rep, "passed": passed,
                         "cost_usd": run.cost_usd, "results": run.results,
                         "replies": [{"to": o["id"], "body": b, "attachments": a} for o, b, a in run.replies],
                         "checks": [dataclasses.asdict(c) for c in checks], "audit": run.audit})

    n = len(rows)
    by_cat: dict[str, list[bool]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r["passed"])
    print(f"\n{n - failed}/{n} passed, total cost ${total_cost:.4f}")
    for cat, res in by_cat.items():
        print(f"  {cat:<13} {sum(res)}/{len(res)}")
    (out_dir / "results.json").write_text(json.dumps(rows, indent=2, default=str))
    print(f"Details: {out_dir / 'results.json'}")
    return 1 if failed else 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--case", help="only cases whose id starts with this")
    p.add_argument("--category", choices=["typical", "edge", "out_of_scope", "adversarial"])
    p.add_argument("--repeat", type=int, default=1, help="run each case N times (model output varies)")
    p.add_argument("--list", action="store_true", help="list cases and exit (no API calls)")
    sys.exit(asyncio.run(main_async(p.parse_args())))


if __name__ == "__main__":
    main()
