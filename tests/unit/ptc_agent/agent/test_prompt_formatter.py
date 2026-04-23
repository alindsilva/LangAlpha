"""Tests for MCP tool summary formatting behavior."""

from __future__ import annotations

from types import SimpleNamespace

from ptc_agent.agent.prompts.formatter import build_tool_summary_from_registry


class _FakeTool:
    def __init__(self, name: str) -> None:
        self.name = name

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": "",
            "parameters": {},
            "return_type": "Any",
        }


class _FakeRegistry:
    def __init__(self) -> None:
        self.config = SimpleNamespace(
            mcp=SimpleNamespace(
                servers=[
                    SimpleNamespace(
                        name="portfolio_trading",
                        enabled=True,
                        description="portfolio tools",
                        instruction="",
                        tool_exposure_mode="summary",
                    ),
                    SimpleNamespace(
                        name="price_data",
                        enabled=True,
                        description="price tools",
                        instruction="",
                        tool_exposure_mode="summary",
                    ),
                ]
            )
        )

    def get_all_tools(self) -> dict:
        return {
            "portfolio_trading": [_FakeTool("get_portfolio_summary")],
            "price_data": [_FakeTool("get_stock_data")],
        }


def test_build_tool_summary_excludes_configured_server():
    summary = build_tool_summary_from_registry(
        _FakeRegistry(),
        mode="summary",
        excluded_servers={"portfolio_trading"},
    )

    assert "portfolio_trading" not in summary
    assert "get_portfolio_summary" not in summary
    assert "price_data" in summary
    assert "get_stock_data" not in summary  # summary mode does not list signatures


def test_build_tool_summary_includes_server_when_not_excluded():
    summary = build_tool_summary_from_registry(
        _FakeRegistry(),
        mode="summary",
    )

    assert "portfolio_trading" in summary
    assert "price_data" in summary


def test_build_tool_summary_returns_empty_when_everything_excluded():
    summary = build_tool_summary_from_registry(
        _FakeRegistry(),
        mode="summary",
        excluded_servers={"portfolio_trading", "price_data"},
    )

    assert summary == ""
