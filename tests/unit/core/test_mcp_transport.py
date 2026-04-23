"""Unit tests for MCP transport logic in MCPServerConnector."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from mcp import ClientSession

from ptc_agent.config.core import MCPServerConfig
from ptc_agent.core.mcp_registry import MCPServerConnector


@pytest.mark.asyncio
async def test_streamable_http_transport_wires_headers_and_timeouts():
    """Verify that streamable_http transport branch calls the SDK client with correct args."""
    config = MCPServerConfig(
        name="test-server",
        transport="streamable_http",
        url="https://example.com/mcp",
        headers={"X-Test": "${TEST_VAR}"},
        timeout=42,
        sse_read_timeout=100,
    )

    connector = MCPServerConnector(config)

    # Mock dependencies
    mock_read = AsyncMock()
    mock_write = AsyncMock()
    mock_get_id = MagicMock()

    # Mock streamablehttp_client context manager
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = (mock_read, mock_write, mock_get_id)
    mock_cm.__aexit__.return_value = False  # Do not suppress exceptions

    # Mock ClientSession
    mock_session = AsyncMock(spec=ClientSession)
    mock_session.list_tools.return_value = MagicMock(tools=[])

    with (
        patch.dict("os.environ", {"TEST_VAR": "expanded-value"}),
        patch(
            "ptc_agent.core.mcp_registry.streamablehttp_client", return_value=mock_cm
        ) as mock_client,
        patch("ptc_agent.core.mcp_registry.ClientSession", return_value=mock_session),
    ):
        # Trigger disconnect after one loop iteration
        connector._disconnect_event.set()

        # Run the connection logic
        await connector._run_connection()

        mock_client.assert_called_once_with(
            "https://example.com/mcp",
            headers={"X-Test": "expanded-value"},
            timeout=42,
            sse_read_timeout=100,
        )
        # Ensure we actually entered the context and didn't just timeout
        assert mock_cm.__aenter__.called


@pytest.mark.asyncio
async def test_apply_tool_allowlist_filters_correctly():
    """Verify that _apply_tool_allowlist correctly filters the tools list."""
    from ptc_agent.core.mcp_registry import MCPToolInfo

    config = MCPServerConfig(name="test-server", tools=["wanted_tool"])
    connector = MCPServerConnector(config)

    # Manually populate tools as if discovered
    connector.tools = [
        MCPToolInfo(
            name="wanted_tool", description="", input_schema={}, server_name="test"
        ),
        MCPToolInfo(
            name="unwanted_tool", description="", input_schema={}, server_name="test"
        ),
    ]

    connector._apply_tool_allowlist()

    assert len(connector.tools) == 1
    assert connector.tools[0].name == "wanted_tool"


@pytest.mark.asyncio
async def test_apply_tool_allowlist_reports_missing_tools():
    """Verify that _apply_tool_allowlist logs a warning for missing tools."""
    from ptc_agent.core.mcp_registry import MCPToolInfo, logger

    config = MCPServerConfig(name="test-server", tools=["wanted_tool", "missing_tool"])
    connector = MCPServerConnector(config)

    connector.tools = [
        MCPToolInfo(
            name="wanted_tool", description="", input_schema={}, server_name="test"
        )
    ]

    with patch.object(logger, "warning") as mock_warning:
        connector._apply_tool_allowlist()

        mock_warning.assert_called_once()
        args, kwargs = mock_warning.call_args
        assert args[0] == "Allowlisted tools not found on server"
        assert "missing_tool" in str(kwargs["missing"])

    assert len(connector.tools) == 1
