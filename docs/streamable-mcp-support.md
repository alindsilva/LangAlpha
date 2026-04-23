# Add streamable-http MCP transport + integrate portfolio_trading server (via Cloudflare tunnel)
## Problem
LangAlpha needs to consume the `portfolio_trading_platform` FastMCP server as an MCP client, routed through the user's Cloudflare tunnel `https://mcp-ibkr.casadsilva.com/mcp`. Three blockers:
1. `MCPServerConfig` has no `headers` field — cannot send the Cloudflare Access headers required by the tunnel (`CF-Access-Client-Id` and `CF-Access-Client-Secret`). Note: `Authorization: Bearer ${SUPABASE_SERVICE_ROLE_KEY}` is only used when hitting the server directly at `http://localhost:8001/mcp`; the Cloudflare tunnel uses CF Access auth instead.
2. Current `transport: "http"` is a home-rolled JSON-RPC POST implementation that doesn't speak the MCP streamable-HTTP protocol (no session handshake, no `Mcp-Session-Id`, no SSE response stream). FastMCP on the remote won't complete initialization.
3. LangAlpha exposes every tool a server publishes to the LLM — user wants only the 6 tools that the cagent `root` agent uses.
## Current state
* `mcp.client.streamable_http.streamablehttp_client` is available in the resolved `mcp==1.27.0` (see `uv.lock:2359-2380`). No dependency bump needed.
* `src/ptc_agent/config/core.py:64-76` — `MCPServerConfig` accepts `transport: Literal["stdio", "sse", "http"]`, plus `command`, `args`, `env`, `url`. No headers, no tool allowlist.
* `src/ptc_agent/core/mcp_registry.py:265-297` — `http` branch uses bare `httpx.AsyncClient` and sends only `Content-Type: application/json`. No Authorization support.
* `src/ptc_agent/core/mcp_registry.py:299-328` — `sse` branch uses `sse_client(url)` without headers (SDK helpers support a `headers=` kwarg we're ignoring today).
* `src/ptc_agent/core/mcp_registry.py:381-412, 414-463` — tool discovery (`_discover_tools` for session-based, `_discover_tools_http` for HTTP) stores every tool returned by the server; no filtering.
* `agent_config.yaml:57-179` — `mcp.servers` list already wires several stdio servers.
## Proposed changes
### 1. Extend `MCPServerConfig` — `src/ptc_agent/config/core.py`
Add two optional fields and widen `transport`:
* `transport: Literal["stdio", "sse", "http", "streamable_http"] = "stdio"`
* `headers: dict[str, str] = Field(default_factory=dict)` — arbitrary header map, env-var placeholders like `"${IBKR_CF_CLIENT_ID}"` supported.
* `tools: list[str] | None = None` — optional allowlist; when set, only these tool names are exposed to the LLM.
### 2. Implement streamable-http transport + header support — `src/ptc_agent/core/mcp_registry.py`
* Add `from mcp.client.streamable_http import streamablehttp_client` to imports.
* New helper `_expand_headers(self) -> dict[str, str]` mirroring `_expand_url` (core.py:201-227): expand `${VAR}` placeholders via `os.path.expandvars`, warn if any remain unexpanded.
* Add a `transport == "streamable_http"` branch in `_run_connection` (near ptc_agent/core/mcp_registry.py:299):
```python
elif self.config.transport == "streamable_http":
    # NOTE (mcp 1.x): streamablehttp_client accepts headers/timeout/auth directly
    # and returns a 3-tuple (read, write, get_session_id). If we bump to mcp 2.x,
    # migrate to streamable_http_client + httpx.AsyncClient (2-tuple return).
    url = self._expand_url()
    if not url:
        raise ValueError(f"URL required for streamable_http transport: {self.config.name}")
    headers = self._expand_headers() or None
    async with streamablehttp_client(
        url,
        headers=headers,
        timeout=30,
        sse_read_timeout=300,
    ) as (read_stream, write_stream, _get_session_id):
        async with ClientSession(read_stream, write_stream) as session:
            self.session = session
            await self.session.initialize()
            await self._discover_tools_with_retry()
            self._ready.set()
            await self._disconnect_event.wait()
```
* Call paths for tool invocation already go through `session.call_tool` (mcp_registry.py:577) — streamable-http uses the same `ClientSession`, so no changes to `call_tool`.
* In `_discover_tools` and `_discover_tools_http`, after building `self.tools`, apply allowlist filter:
```python
if self.config.tools:
    allowlist = set(self.config.tools)
    before = len(self.tools)
    self.tools = [t for t in self.tools if t.name in allowlist]
    if missing := allowlist - {t.name for t in self.tools}:
        logger.warning("Allowlisted tools not found on server", server=self.config.name, missing=list(missing))
```
* (Stretch) Also pass headers into existing `sse_client(url, headers=...)` and `httpx` calls so the legacy transports benefit — bounded scope, only if trivial.
### 3. Wire the portfolio_trading server — `agent_config.yaml`
Append under `mcp.servers:` (after the existing `scrapling` entry near line 170):
```yaml
- name: "portfolio_trading"
  enabled: true
  description: "Interactive Brokers portfolio, trading, market regime, and order management (via Cloudflare tunnel)"
  instruction: |
    Use for IBKR-backed portfolio and trading workflows: fetch current positions/balances, scan macro market regime, get real-time quotes,
    review active/historical orders, and run portfolio optimization. NEVER execute live trades without explicit user approval.
  tool_exposure_mode: "detailed"
  transport: "streamable_http"
  url: "https://mcp-ibkr.casadsilva.com/mcp"
  headers:
    CF-Access-Client-Id: "${IBKR_CF_CLIENT_ID}"
    CF-Access-Client-Secret: "${IBKR_CF_CLIENT_SECRET}"
  tools:
    - get_portfolio_summary
    - scan_market_regime
    - get_market_quote
    - get_active_orders
    - get_order_history
    - optimize_portfolio
```
### 4. Document the new env vars
Add to `.env.example` (and have the user add real values to `.env`). These are the Cloudflare Access service-token credentials for the tunnel in front of the MCP server:
```warp-runnable-command
# Portfolio Trading Platform MCP (Cloudflare tunnel access)
IBKR_CF_CLIENT_ID=
IBKR_CF_CLIENT_SECRET=
```
### 5. Tests + verification
* Update `tests/unit/config/test_loaders.py` if the MCPServerConfig test asserts exact field set (line 252 reference). Otherwise, add a minimal unit test for new fields + allowlist filtering.
* Run: `uv run ruff check src/` and `uv run pytest tests/unit/config -v`.
* Restart stack: `make down && make up`; tail `docker logs -f langalpha-backend-1 | grep -iE "mcp|portfolio_trading"` and confirm `Connected to MCP server server=portfolio_trading` + exactly 6 tools.
* Smoke test in the chat UI: ask the agent to "show me my portfolio summary" — it should invoke the `get_portfolio_summary` tool via the streamable-http client.
## Out of scope
* No changes to `portfolio_trading_platform` (it already serves streamable-http at `/mcp` in production).
* No changes to the stdio path or existing MCP servers. Existing `tavily`, `yf_*`, `price_data`, etc. continue to work unchanged.
* Existing `transport: "http"` branch is left intact for backward compatibility; new integrations should use `streamable_http` instead.
## Risks / edge cases
* Unexpanded `${VAR}` in headers silently becomes a literal string and the server returns 401/403 — `_expand_headers` warns if placeholders remain, matching `_expand_url`'s pattern.
* Cloudflare Access intercepts with its own auth flow if CF-Access headers are wrong — server returns HTML login page, MCP client sees invalid JSON-RPC. Log enough to diagnose.
* If `mcp.client.streamable_http.streamablehttp_client` returns a 3-tuple or 2-tuple depending on SDK version, we'll unpack defensively in the implementation (`1.27.0` returns 3-tuple with `get_session_id` callable, which we ignore).
