"""In-process MCP tools. All live on one SDK MCP server, so their names are mcp__email__<tool>."""

from claude_agent_sdk import create_sdk_mcp_server

from email_agent.context import PollContext
from email_agent.guardrails import MCP_SERVER
from email_agent.tools.order_report import order_report_tools
from email_agent.tools.triage import triage_tools


def build_server(ctx: PollContext):
    tools = triage_tools(ctx)
    if ctx.shopify is not None:
        tools += order_report_tools(ctx)
    return create_sdk_mcp_server(name=MCP_SERVER, tools=tools)
