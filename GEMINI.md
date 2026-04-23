# LangAlpha Project Context

LangAlpha is a "vibe investing agent harness" designed to interpret financial markets and support investment decisions. It builds persistent research workspaces where an agent (powered by LangGraph) compounds research across sessions using Programmatic Tool Calling (PTC), specialized financial skills, and a multi-tier data ecosystem.

## Project Overview

- **Core Mission:** Move from one-shot financial queries to Bayesian, iterative research where an agent maintains a persistent workspace and compounds its findings.
- **Agent Architecture:**
    - **Main Agent:** A LangGraph-based orchestrator with a 24-layer middleware stack (steering, context compaction, tool discovery).
    - **PTC (Programmatic Tool Calling):** The agent writes and executes Python code in sandboxed environments (Daytona cloud or local Docker) to process raw financial data, reducing token waste and enabling complex analysis.
    - **Subagents:** Parallel async agents dispatched for specialized tasks (e.g., `research`, `equity-analyst`, `data-prep`).
- **Data Ecosystem:**
    - **MCP Servers:** Provide raw data for code execution (Price, Fundamentals, Macro, Options, etc.).
    - **Native Tools:** Fast lookups for company overviews, SEC filings, and web searches.
    - **Providers:** Multi-tier fallback (ginlix-data → FMP → Yahoo Finance).
- **Tech Stack:**
    - **Backend:** Python 3.12+, FastAPI, PostgreSQL (SQLAlchemy Core + Alembic), Redis.
    - **Frontend:** React 19, Vite, Tailwind CSS, pnpm, Shadcn/UI.
    - **Environment:** `uv` for Python package management, `daytona` or `docker` for sandboxing.

## Building and Running

Key commands are managed via the `Makefile`:

- **Initial Setup:**
    - `make config`: Interactive setup wizard for LLM, data sources, and sandbox providers.
    - `make install`: Install all backend (uv) and frontend (pnpm) dependencies.
- **Docker Stack (Recommended):**
    - `make up`: Start the full stack (PostgreSQL, Redis, Backend, Frontend).
    - `make down`: Stop all services.
- **Local Development:**
    - `make setup-db`: Start PostgreSQL + Redis in Docker and initialize tables.
    - `make dev`: Start the FastAPI backend with hot-reload (default: port 8000).
    - `make dev-web`: Start the frontend dev server (default: port 5173).
    - `make migrate`: Run database migrations.
- **Testing:**
    - `make test`: Run backend unit tests (`pytest tests/unit/`).
    - `make test-web`: Run frontend unit tests (`pnpm vitest`).
    - `make test-sandbox PROVIDER=docker`: Run sandbox integration tests.
    - `make test-all`: Run all test suites.
- **Linting:**
    - `make lint`: Run Ruff (Python) and ESLint (Frontend) checks.

## Development Conventions

- **Python Standards:**
    - **Async-First:** Use `async def` for handlers, services, and tool implementations.
    - **Dependency Management:** Use `uv` for all Python operations (`uv sync`, `uv run`).
    - **No ORM:** Use raw SQL via `psycopg3` or SQLAlchemy Core; avoid high-level ORM patterns to maintain performance and control.
    - **Linting:** Strict adherence to Ruff rules (configured in `pyproject.toml`).
- **Frontend Standards:**
    - **Package Manager:** Use `pnpm`.
    - **Component Library:** `shadcn/ui` + `Tailwind CSS`.
    - **State Management:** `@tanstack/react-query` for data fetching.
- **Agent Development:**
    - **Middleware:** New agent capabilities should ideally be implemented as middleware layers in `src/ptc_agent/agent/middleware/`.
    - **MCP Servers:** New data sources should be added as MCP servers in `mcp_servers/` and configured in `agent_config.yaml`.
    - **Skills:** Specialized research workflows are defined in `skills/` using `SKILL.md` files.
- **Security:**
    - **Secrets:** Never log or commit credentials. Use the Workspace Vault (`vault` module in sandboxes) for agent-accessible secrets.
    - **Redaction:** The `CredentialRedactorMiddleware` automatically scrubs known secrets from tool outputs.

## Key Directory Structure

- `src/ptc_agent/`: Core agent logic, middleware, and LangGraph workflow.
- `src/server/`: FastAPI backend implementation.
- `web/`: React frontend application.
- `mcp_servers/`: MCP server implementations for financial data.
- `skills/`: Pre-built financial research workflows and document generation scripts.
- `migrations/`: Alembic database migration scripts.
- `docs/`: Architectural documentation and API references.
- `libs/ptc-cli/`: Terminal User Interface (TUI) implementation.
