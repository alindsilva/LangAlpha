"""Unit tests for host-side portfolio_trading tool wrappers."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from ptc_agent.agent.tools.portfolio_trading_host import (
    create_portfolio_trading_host_tools,
)


def _tool_map(mcp_registry):
    return {
        tool.name: tool
        for tool in create_portfolio_trading_host_tools(mcp_registry)
    }


class TestPortfolioTradingHostTools:
    def test_factory_builds_expected_tool_set(self):
        registry = AsyncMock()
        tools = create_portfolio_trading_host_tools(registry)
        assert {t.name for t in tools} == {
            "get_portfolio_summary",
            "scan_market_regime",
            "get_market_quote",
            "get_active_orders",
            "get_order_history",
            "optimize_portfolio",
        }

    @pytest.mark.asyncio
    async def test_get_market_quote_forwards_required_and_optional_args(self):
        registry = AsyncMock()
        registry.call_tool = AsyncMock(return_value={"success": True})
        tools = _tool_map(registry)

        await tools["get_market_quote"].ainvoke(
            {
                "symbol": "AAPL",
            }
        )

        registry.call_tool.assert_awaited_once_with(
            "portfolio_trading",
            "get_market_quote",
            {
                "symbol": "AAPL",
                "security_type": "STK",
                "exchange": "SMART",
            },
        )

    @pytest.mark.asyncio
    async def test_optimize_portfolio_drops_none_days(self):
        registry = AsyncMock()
        registry.call_tool = AsyncMock(return_value={"success": True})
        tools = _tool_map(registry)

        await tools["optimize_portfolio"].ainvoke(
            {
                "risk_measure": "MV",
            }
        )

        registry.call_tool.assert_awaited_once_with(
            "portfolio_trading",
            "optimize_portfolio",
            {
                "risk_measure": "MV",
                "dry_run": True,
                "security_master_file": "security_master.yaml",
                "constraints_file": "constraints.yaml",
            },
        )

    @pytest.mark.asyncio
    async def test_registry_error_is_returned_as_tool_error_string(self):
        registry = AsyncMock()
        registry.call_tool = AsyncMock(side_effect=RuntimeError("backend unavailable"))
        tools = _tool_map(registry)

        result = await tools["get_portfolio_summary"].ainvoke({})

        assert isinstance(result, str)
        assert "ERROR: portfolio_trading.get_portfolio_summary failed:" in result
        assert "backend unavailable" in result

    @pytest.mark.asyncio
    async def test_large_structured_payload_is_truncated(self):
        registry = AsyncMock()
        registry.call_tool = AsyncMock(
            return_value={
                "success": True,
                "payload": "x" * 35000,
            }
        )
        tools = _tool_map(registry)

        result = await tools["get_portfolio_summary"].ainvoke({})

        assert isinstance(result, str)
        assert result.startswith("Large result from portfolio_trading.get_portfolio_summary")
        assert result.endswith("...[truncated]")

    @pytest.mark.asyncio
    async def test_missing_registry_returns_explicit_error(self):
        tools = _tool_map(None)
        result = await tools["get_portfolio_summary"].ainvoke({})

        assert result == "ERROR: portfolio_trading MCP registry is not available."
