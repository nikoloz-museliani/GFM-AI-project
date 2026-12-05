"""Verifies the real MCP stdio transport (separate process), not just the fallback."""
from __future__ import annotations

from app.config import settings
from app.mcp.client import MCPClient


def test_stdio_mcp_server_lists_and_executes_tools(monkeypatch, client):
    # `client` resets the demo DB and guarantees the seed is present.
    monkeypatch.setattr(settings, "mcp_transport", "stdio")
    transport = MCPClient("fam_demo", "usr_nino")
    transport.start()
    try:
        tools = {tool["name"] for tool in transport.list_tools()}
        assert {"search_products", "compare_prices", "get_family_budget"} <= tools
        # Write tools exist but the agent never receives the executor token.
        assert "create_order" in tools

        result = transport.call("get_family_budget", {})
        assert result["monthly_budget"] == 1500.0

        search = transport.call("search_products", {"query": "ბანანი", "limit": 3})
        assert search["results"]
        assert search["results"][0]["product"]["name_ka"] == "ბანანი"
    finally:
        transport.close()
