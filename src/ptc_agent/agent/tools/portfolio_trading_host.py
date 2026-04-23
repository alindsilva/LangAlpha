"""Host-side wrappers for portfolio_trading MCP tools.

These tools call the host MCP registry directly (no sandbox ExecuteCode path),
so streamable_http + Cloudflare-authenticated portfolio operations can run in
the backend execution context.
"""

from __future__ import annotations

import json
from typing import Any

import structlog
from langchain_core.tools import StructuredTool

logger = structlog.get_logger(__name__)

_MAX_STRUCTURED_RESULT_CHARS = 30000


def _drop_none_values(arguments: dict[str, Any]) -> dict[str, Any]:
    """Remove optional null arguments before MCP invocation."""
    return {k: v for k, v in arguments.items() if v is not None}


def _truncate_if_large(tool_name: str, result: Any) -> Any:
    """Guard against very large structured tool payloads entering chat history."""
    if not isinstance(result, (dict, list)):
        return result

    try:
        serialized = json.dumps(result, ensure_ascii=False)
    except Exception:
        return result

    if len(serialized) <= _MAX_STRUCTURED_RESULT_CHARS:
        return result

    logger.warning(
        "portfolio_trading result exceeded size threshold; truncating",
        tool=tool_name,
        size_chars=len(serialized),
        max_chars=_MAX_STRUCTURED_RESULT_CHARS,
    )
    preview = serialized[:_MAX_STRUCTURED_RESULT_CHARS]
    return (
        f"Large result from portfolio_trading.{tool_name} "
        f"({len(serialized)} chars). Returning truncated preview.\n"
        f"{preview}\n...[truncated]"
    )


def create_portfolio_trading_host_tools(mcp_registry: Any) -> list[StructuredTool]:
    """Create direct host tools for portfolio_trading MCP operations."""

    async def _call_portfolio_tool(tool_name: str, arguments: dict[str, Any]) -> Any:
        if not mcp_registry:
            return "ERROR: portfolio_trading MCP registry is not available."

        try:
            result = await mcp_registry.call_tool(
                "portfolio_trading",
                tool_name,
                _drop_none_values(arguments),
            )
            return _truncate_if_large(tool_name, result)
        except Exception as e:
            logger.warning(
                "portfolio_trading host tool call failed",
                tool=tool_name,
                error=str(e),
                exc_info=True,
            )
            return f"ERROR: portfolio_trading.{tool_name} failed: {e!s}"

    async def get_portfolio_summary() -> Any:
        """Get comprehensive live portfolio summary from Interactive Brokers."""
        return await _call_portfolio_tool("get_portfolio_summary", {})

    async def scan_market_regime(period: str = "1y") -> Any:
        """Scan market regime signals used for portfolio/trading context."""
        return await _call_portfolio_tool(
            "scan_market_regime",
            {
                "period": period,
            },
        )

    async def get_market_quote(
        symbol: str,
        security_type: str = "STK",
        exchange: str = "SMART",
    ) -> Any:
        """Get real-time market quote before order or allocation decisions."""
        return await _call_portfolio_tool(
            "get_market_quote",
            {
                "symbol": symbol,
                "security_type": security_type,
                "exchange": exchange,
            },
        )

    async def get_active_orders() -> Any:
        """Get currently active/pending Interactive Brokers orders."""
        return await _call_portfolio_tool("get_active_orders", {})

    async def get_order_history(days: int = 7) -> Any:
        """Get historical Interactive Brokers order activity."""
        return await _call_portfolio_tool(
            "get_order_history",
            {
                "days": days,
            },
        )

    async def optimize_portfolio(
        risk_measure: str,
        days: int | None = None,
        dry_run: bool = True,
        security_master_file: str = "security_master.yaml",
        constraints_file: str = "constraints.yaml",
    ) -> Any:
        """Run portfolio optimization in the trading platform MCP service."""
        return await _call_portfolio_tool(
            "optimize_portfolio",
            {
                "risk_measure": risk_measure,
                "days": days,
                "dry_run": dry_run,
                "security_master_file": security_master_file,
                "constraints_file": constraints_file,
            },
        )

    return [
        StructuredTool.from_function(
            name="get_portfolio_summary",
            coroutine=get_portfolio_summary,
            description=(
                "Get a live portfolio summary from Interactive Brokers "
                "(positions, balances, key metrics)."
            ),
        ),
        StructuredTool.from_function(
            name="scan_market_regime",
            coroutine=scan_market_regime,
            description=(
                "Scan market regime indicators for risk/context classification."
            ),
        ),
        StructuredTool.from_function(
            name="get_market_quote",
            coroutine=get_market_quote,
            description=(
                "Fetch a real-time market quote for a symbol "
                "(bid/ask/last/volume and related fields)."
            ),
        ),
        StructuredTool.from_function(
            name="get_active_orders",
            coroutine=get_active_orders,
            description="List currently active or pending Interactive Brokers orders.",
        ),
        StructuredTool.from_function(
            name="get_order_history",
            coroutine=get_order_history,
            description="Retrieve historical Interactive Brokers orders by lookback window.",
        ),
        StructuredTool.from_function(
            name="optimize_portfolio",
            coroutine=optimize_portfolio,
            description=(
                "Run portfolio optimization with configurable risk measure "
                "and execution mode."
            ),
        ),
    ]
