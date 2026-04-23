# Problem statement
Route the six `portfolio_trading` operations through host-side MCP calls so PTC can execute them reliably without depending on sandbox MCP transport limitations.
## Current state (verified)
* `portfolio_trading` is already configured as `streamable_http` with Cloudflare headers and a six-tool allowlist in `agent_config.yaml:172-189`.
* Host MCP plumbing already supports `streamable_http`, header expansion, and direct tool invocation via `MCPRegistry.call_tool(...)` in `src/ptc_agent/core/mcp_registry.py:393-463` and `src/ptc_agent/core/mcp_registry.py:910-929`.
* PTC currently has no direct host wrappers for these operations; finance tool wiring is hardcoded to existing local tools in `src/ptc_agent/agent/agent.py:337-346` and subagent finance tool-set wiring in `src/ptc_agent/agent/agent.py:472-484`.
* Prompt guidance currently tells the model to access MCP capabilities through `ExecuteCode` imports in `src/ptc_agent/agent/prompts/templates/components/tool_guide.md.j2:48-56`.
* Sandbox internals still skip non-stdio servers and sandbox-generated MCP client routing remains `sse/http` vs stdio fallback, which is why this server path is fragile there (`src/ptc_agent/core/sandbox/ptc_sandbox.py:2274-2290`, `src/ptc_agent/core/tool_generator.py:880-902`).
* Flash mode remains intentionally no-sandbox/no-MCP (`src/ptc_agent/agent/flash/agent.py:1-5`, `src/server/handlers/chat/flash_workflow.py:7-9`).
## Proposed changes
### 1) Add host-side `portfolio_trading` tool factory
Create `src/ptc_agent/agent/tools/portfolio_trading_host.py` with six async tools named to match user intent and existing MCP tool names:
* `get_portfolio_summary`
* `scan_market_regime`
* `get_market_quote`
* `get_active_orders`
* `get_order_history`
* `optimize_portfolio`
Each wrapper will call `await mcp_registry.call_tool("portfolio_trading", <tool_name>, arguments)` and return normalized results (pass through structured values; convert registry exceptions into explicit tool error strings so failures are visible but non-crashing).
### 2) Wire host tools into PTC runtime toolsets
Update `src/ptc_agent/agent/agent.py` to instantiate these host tools once and include them in:
* main `tools` list (main agent can call directly)
* `finance_tools` and finance subagent tool-set wiring (specialist subagents can call directly)
Keep `ExecuteCode` and sandbox MCP flow unchanged for all other MCP servers.
### 3) Update tool guidance so IBKR requests prefer direct host tools
Update `src/ptc_agent/agent/prompts/templates/components/tool_guide.md.j2` with a short IBKR-specific subsection instructing that the six `portfolio_trading` operations should be called directly (host tools), while preserving current `ExecuteCode` guidance for other MCP servers.
### 4) Add focused tests for wrapper behavior
Add `tests/unit/ptc_agent/agent/tools/test_portfolio_trading_host.py` to verify:
* each wrapper forwards args to `mcp_registry.call_tool` with the correct server/tool identifiers
* optional arguments are passed correctly (e.g., `days`, `dry_run`, `risk_measure`)
* registry failures are surfaced as tool errors without crashing agent execution
Adjust `src/ptc_agent/agent/tools/__init__.py` exports and related import tests only as needed.
## Validation strategy
Run targeted quality checks:
* `uv run pytest tests/unit/ptc_agent/agent/tools/test_portfolio_trading_host.py -v`
* `uv run ruff check src/ tests/unit/ptc_agent/agent/tools/`
Manual smoke in PTC mode: issue a portfolio-summary request and confirm direct host tool invocation is used (not sandbox `from tools.portfolio_trading import ...` execution path).
## Out of scope for this change set
* Flash direct MCP integration (Flash continues to use the existing `ptc_agent` dispatch path).
* Sandbox `streamable_http` generator/runtime changes.
