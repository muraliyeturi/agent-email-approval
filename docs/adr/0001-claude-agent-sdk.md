# 0001. Build on the Claude Agent SDK

- Status: Accepted
- Date: 2026-12-03

## Context

The agent reads Gmail on a schedule and acts on two kinds of request: approvals and Shopify
order reports. The order-report work is a separate job, a natural sub-agent. Earlier versions
used the Anthropic SDK tool runner, then LangChain/LangGraph. We want a standard agent framework
with sub-agents, permission modes and hooks built in, rather than putting them together ourselves.

## Decision

Use the Claude Agent SDK (`claude-agent-sdk`) with `claude-opus-5-5` at effort `low`. There is
one `query()` per poll: a triage agent with in-process MCP tools, plus an `order-report`
sub-agent (`AgentDefinition`) that it launches through the built-in Agent tool.

## Consequences

- We get sub-agents, `permission_mode`, `PreToolUse`/`PostToolUse` hooks, turn and budget limits,
  and settings isolation from the framework.
- The SDK runs the Claude Code CLI as a subprocess, which inherits our environment (see 0005) and
  writes session transcripts to local disk under `~/.claude/projects/`.
- Every poll that has work starts a fresh session. No conversation state is carried between polls.
