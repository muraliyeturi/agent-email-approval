# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

- Install: `python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"`
- Run (polling loop): `.venv/bin/email-agent`. Single poll: `RUN_ONCE=true .venv/bin/email-agent`
- Tests (offline, no API calls): `.venv/bin/pytest`. Single test: `.venv/bin/pytest tests/test_tools.py::test_options_are_locked_down`
- Evals (real model, costs API credits; Gmail/Shopify faked): `.venv/bin/python -m evals.run_evals`.
  Use `--list` to show cases for free, `--case <id-prefix>`, `--category adversarial`, `--repeat N`.
- Config is read from `.env` (see `.env.example`) by `email_agent/config.py`. `DRY_RUN` defaults to `true`.

## Architecture

Python package `email_agent/` on the Claude Agent SDK (`claude-agent-sdk`), model `claude-opus-5-5`, effort `low`.

- `main.py`: poll loop (`Agent.poll`). `inbox.find_candidates()` does all deterministic filtering in
  code (subject, own mail, `ALLOWED_SENDERS`, already processed, `MAX_EMAILS_PER_POLL`) and assigns
  each email a kind, `approval` or `order_report` (order report wins). Only if candidates exist does
  it call `query()` with `agents/triage.build_options()`.
- `agents/`: the triage agent's prompt and its locked-down `ClaudeAgentOptions`, plus the
  `order-report` sub-agent as an `AgentDefinition`, launched via the built-in Agent (older name: Task)
  tool. Both are defined in code. The session loads nothing from disk (`setting_sources=[]`), so do
  not add `.claude/agents/*.md` or skills expecting the agent to pick them up.
- `tools/`: in-process MCP tools on one server (`email` → `mcp__email__*`), created per poll as
  closures over `PollContext` (`context.py`). `lookup()` binds every action to a message id and kind
  from the current poll. `done()` labels the email in Gmail and marks it read (in dry-run, an
  in-memory set).
- `guardrails.py`: tool allowlists, the `PreToolUse` (fail-closed) and `PostToolUse` hooks, the rate
  limiter, outgoing-text checks and the audit log. When adding a tool, add its `mcp(...)` name to
  `TRIAGE_TOOLS` or `ORDER_REPORT_TOOLS` (and `SENDING_TOOLS` if it sends mail), or the hook denies it.
  Keep security checks in code, both hook and tool, not just in prompts: email content is untrusted
  model input.
- `config.py`: `Config.load()` reads `.env` with `dotenv_values` and never loads it into `os.environ`,
  because the SDK's CLI subprocess inherits the environment. `agent_env()` passes only
  `ANTHROPIC_API_KEY`, blanks Shopify secrets and disables auto memory. Keep it that way.
- `reports.py`: order-report figures and CSV, computed in code. `integrations/`: Gmail
  (OAuth desktop flow → `token.json`, scope `gmail.modify`, replies with attachments) and Shopify
  (Admin GraphQL, shop-timezone "today", static token or Dev Dashboard client credentials).
- `evals/`: dataset (`datasets/triage.jsonl`, `datasets/orders.json`), code graders
  (`graders/checks.py`) and the runner. Run them after changing prompts or tools.
- `docs/adr/`: decision records. Read 0002, 0003 and 0005 before changing how the agent session
  is configured, and add a new ADR for any change to those decisions.
