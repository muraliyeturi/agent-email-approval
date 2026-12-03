# Email approval agent

Built with the Claude Agent SDK, using Claude (`claude-opus-5-5`). It handles two kinds of email:
- **"approval"** in the subject: replies "Approved".
- **"order report"** in the subject: a sub-agent pulls today's Shopify orders and replies
  with a summary and a CSV attachment.

Every few minutes it checks Gmail for matching unread emails from allowed senders. Claude
handles each one, or skips it if it isn't really a request. Handled emails are marked read and
get the label `approval-agent/processed`, so none is answered twice.

## How it works

```mermaid
flowchart TD
    start([Every POLL_INTERVAL_SECONDS]) --> search

    subgraph code1 ["Code: no model involved"]
        search["Search Gmail:<br/>unread, subject has 'approval' or 'order report',<br/>not already processed"]
        filter{"Allowed sender?<br/>Not our own mail?<br/>Under MAX_EMAILS_PER_POLL?"}
        classify["Assign a kind to each email<br/>approval / order_report"]
        search --> filter
        filter -- "no" --> ignore["Ignore and log"]
        filter -- "yes" --> classify
    end

    classify --> any{"Any emails left?"}
    any -- "no" --> sleep(["Wait for the next poll<br/>no Claude call, no cost"])

    any -- "yes" --> triage
    subgraph agent ["Triage agent: Claude Agent SDK query()"]
        triage["list_pending_emails"] --> decide{"Claude decides<br/>for each email"}
        decide -- "approval request" --> approve["reply_approved<br/>sends the fixed 'Approved' text"]
        decide -- "not a real request" --> skip["skip_email<br/>with a reason"]
        decide -- "order report request" --> launch["Launch the order-report sub-agent<br/>Agent tool, with the message_id"]
    end

    launch --> fetch
    subgraph sub ["order-report sub-agent"]
        fetch["get_todays_orders<br/>Shopify: orders since midnight, shop time"] --> build["Code builds the CSV and figures<br/>count, sales, unfulfilled, top products"]
        build --> write["Claude writes a short summary email<br/>using only those figures"]
        write --> send["reply_with_report<br/>reply in the thread, CSV attached"]
    end

    approve --> done
    skip --> done
    send --> done
    done["Label processed, mark read<br/>write to the audit log"] --> sleep
```

Every tool call, from either agent, goes through the guardrail hook first:

```mermaid
flowchart LR
    call["Claude asks to call a tool"] --> hook{"PreToolUse hook"}
    hook -- "tool not on this agent's allowlist" --> deny["Denied<br/>logged to the audit log"]
    hook -- "launching any sub-agent<br/>other than order-report" --> deny
    hook -- "reply limit per poll or per hour reached" --> deny
    hook -- "report text has a link or an email address,<br/>or is too long" --> deny
    hook -- "passes" --> tool{"Tool's own checks"}
    tool -- "message not from this poll, wrong kind,<br/>or already handled" --> err["Error returned to Claude"]
    tool -- "passes" --> act["Act: in dry run, only log"]
    act --> audit["Audit log"]
```

## Setup

1. **Python environment**
   ```bash
   python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
   ```
2. **Claude credentials:** set `ANTHROPIC_API_KEY` in `.env` (from the Claude Console).
3. **Gmail API credentials**
   - In Google Cloud Console, create a project and enable the **Gmail API**.
   - Set up the OAuth consent screen and add your Gmail address as a test user.
   - Create an **OAuth client ID** of type *Desktop app*, download it and save it here as `credentials.json`.
4. **Config:** `cp .env.example .env`, then set `ALLOWED_SENDERS`.
5. **Shopify (optional, for order reports):** in the Shopify Dev Dashboard, create an app
   in the same organization as your store, give it the `read_orders` scope, and install it on
   the store. Put its Client ID and Secret in `.env` with `SHOPIFY_SHOP`. If you already
   have an Admin API token (`shpat_...`), set `SHOPIFY_ACCESS_TOKEN` instead.
   Leave `SHOPIFY_SHOP` empty to turn order reports off.
6. **First run** (opens a browser once for Google consent and saves `token.json`):
   ```bash
   .venv/bin/email-agent
   ```
   `DRY_RUN=true` is the default: it logs what it would send. When the output looks right,
   set `DRY_RUN=false` to send real replies.

## Project layout

```
email_agent/
  main.py              poll loop (entry point: `email-agent` / `python -m email_agent`)
  config.py            settings from .env and the environment; keeps secrets out of the agent's environment
  inbox.py             deterministic filtering before any agent runs (senders, subjects, limits)
  context.py           per-poll state shared by all tools
  guardrails.py        hooks, tool allowlists, rate limits, output checks, audit log
  reports.py           order-report figures and CSV (code, not model)
  agents/
    triage.py          main agent: system prompt + locked-down ClaudeAgentOptions
    order_report.py    "order-report" sub-agent (AgentDefinition)
  tools/               in-process MCP tools (server "email" → mcp__email__*)
    triage.py          list_pending_emails, reply_approved, skip_email
    order_report.py    get_todays_orders, reply_with_report
  integrations/
    gmail.py           Gmail API client
    shopify.py         Shopify Admin GraphQL client
tests/                 offline tests (no API calls): `.venv/bin/pytest`
evals/                 real-model evals on example emails, Gmail/Shopify faked (costs API credits)
docs/adr/              architecture decision records
```

The agents and sub-agent are defined in code, which the Agent SDK recommends for SDK apps.
The session loads nothing from `.claude/` or CLAUDE.md (`setting_sources=[]`). This repo's
CLAUDE.md is for developers using Claude Code, not for the running agent.

## Running on a schedule

- Keep it running: `.venv/bin/email-agent` (it polls every `POLL_INTERVAL_SECONDS`).
- Or set `RUN_ONCE=true` and run it from cron or launchd, for example every 5 minutes:
  `*/5 * * * * cd /path/to/agent-email-approval && .venv/bin/email-agent`

## Order reports

"Today" means since midnight in the shop's own timezone. All figures are computed in code:
order count, sales excluding cancelled orders, average order value, unfulfilled orders and
top products. Claude only writes the email text around them. The CSV lists each order with
its customer name, items, total and status. A copy is saved in `reports/`.

## Security guardrails

Every layer is enforced in code (`guardrails.py`, plus checks inside each tool). None of
them depends on the model following its instructions.

| Layer | What it does |
|---|---|
| Sender allowlist | Only `ALLOWED_SENDERS` (addresses or `@domain`) are seen or answered. The agent won't start without it. |
| Session isolation | No built-in tools: no shell, files, web or skills. The only one is the launcher for the `order-report` sub-agent. No settings, CLAUDE.md, hooks or MCP servers are loaded from disk (`setting_sources=[]`, `strict_mcp_config`). It runs in an empty working folder. |
| Permissions | `permission_mode="dontAsk"`: any tool not pre-approved is denied, never prompted. |
| Per-agent tool allowlist | A `PreToolUse` hook checks every call. The triage agent gets only list/approve/skip and may launch only the `order-report` sub-agent. The sub-agent gets only get-orders and send-report. |
| Message-id binding | Tools act only on emails found in the current poll, of the right kind, not yet handled. |
| Fixed / checked output | Approvals always send `REPLY_TEXT`. Report bodies are capped at 4,000 characters and may not contain links or email addresses. Recipients are always the original sender. |
| Rate and cost limits | `MAX_EMAILS_PER_POLL`, `MAX_REPLIES_PER_HOUR`, `MAX_BUDGET_USD_PER_POLL`, and a turn limit per run. |
| Prompt-injection handling | Claude sees only sender, subject and snippet, never full bodies, and is told to treat them as untrusted. The checks above limit the damage even if it is fooled. |
| Fail closed | If the guard hook itself crashes, the tool call is blocked (`on_failure="block"`). |
| Secrets kept out | `.env` is read without loading it into the process environment. The Claude Code subprocess gets only `ANTHROPIC_API_KEY`. Shopify secrets are blanked, and auto memory is off. |
| Audit log | Every tool call, allow/deny decision, result, sent email and run cost goes to `logs/audit.jsonl`. |
| Dry run | `DRY_RUN=true` (the default) logs what would be sent without sending. |

Order reports contain sales and customer names, so keep `ALLOWED_SENDERS` tight.

For production, the Agent SDK's secure-deployment guide also recommends a container or sandbox
with outbound access limited to the Anthropic, Gmail and Shopify APIs, and `.env`, `token.json`
and `credentials.json` mounted outside the agent's working folder. Claude Code also keeps session
transcripts on local disk (under `~/.claude/projects/`), and these include email metadata.

