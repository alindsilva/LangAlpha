# Agent Architecture

This document describes the three-layer subagent management system used by `PTCAgent`, and how the layers combine for full agent team orchestration.

---

## Layer 1 — Definition Pipeline

Build-time process inside `PTCAgent.create_agent()`. The registry merges built-in and user-defined subagent definitions, and the compiler resolves prompts, tools, and skills into `SubAgent` TypedDicts.

```mermaid
flowchart TD
    B["BUILTIN_SUBAGENTS
    research · general-purpose
    data-prep · equity-analyst · report-builder"]
    Y["agent_config.yaml
    user subagent definitions"]

    B --> Reg
    Y -->|"user overrides built-ins by name"| Reg

    Reg["SubagentRegistry
    merge built-ins + user YAML"]

    Reg -->|"get_enabled(names)"| Comp

    Comp["SubagentCompiler
    holds: sandbox · mcp_registry
    tool_sets · user_profile · time"]

    Comp --> P["① Prompt Resolution
    custom_prompt → raw string, no rendering
    custom_prompt_template → standalone Jinja2
    role_prompt_template + subagent_base.md.j2
    with per-section toggles"]

    Comp --> T["② Tool Resolution
    string IDs → tool objects
    execute_code · bash · filesystem
    web_search · finance · think · todo"]

    Comp --> S["③ Skill Integration
    preload_skills → baked into prompt at compile time
    skills → injected at runtime via SkillsMiddleware"]

    P --> Out
    T --> Out
    S --> Out

    Out["SubAgent TypedDict
    name · description · system_prompt · tools · model?"]

    Out -->|"list passed to"| SAM["SubAgentMiddleware → Layer 2"]
```

---

## Layer 2 — Task Tool Invocation

The `SubAgentMiddleware` exposes a `Task` tool to the main LLM. The LLM only sees this single interface; the three actions cover the full lifecycle of a subagent.

```mermaid
flowchart TD
    MA["Main Agent
    calls Task tool"]

    MA --> Router{"action?"}

    Router -->|"init"| Init["New subagent
    Build subagent_state with HumanMessage prompt
    Set checkpoint_ns = task:{task_id}
    subagent.ainvoke(state, config)
    Returns final ToolMessage to main agent"]

    Router -->|"update"| Upd["Steer a running subagent
    Push follow-up to Redis key
    subagent:steering:{task_id}
    SubagentSteeringMiddleware reads it
    before next LLM call inside subagent"]

    Router -->|"resume"| Res["Resume completed subagent
    checkpointer.aget_tuple
    checkpoint_ns = task:{task_id}
    Reset task state in registry
    subagent.ainvoke(resume_state, config)"]

    Init --> SubInst
    Res --> SubInst

    SubInst["Each subagent is its own create_agent instance
    model + tools from SubAgent TypedDict
    middleware = shared stack only
    no BackgroundSubagentMiddleware
    no SteeringMiddleware · no HITL
    recursion_limit = 2000"]

    SubInst --> NS["LangGraph namespace isolation
    parent thread_id preserved
    checkpoint_ns scopes subagent state
    prevents state bleed between tasks"]
```

---

## Layer 3 — Background Execution

`BackgroundSubagentMiddleware` intercepts `Task` tool calls before the synchronous handler fires, spawns them as `asyncio.Task` objects, and returns an immediate pseudo-result. `BackgroundSubagentOrchestrator` drives the re-invocation loop after each main agent turn.

```mermaid
sequenceDiagram
    participant MA as Main Agent
    participant BM as BackgroundSubagentMiddleware
    participant Reg as BackgroundTaskRegistry
    participant SA as Subagent asyncio.Task
    participant Orch as BackgroundSubagentOrchestrator

    MA->>BM: Task(action=init, subagent_type=equity-analyst, ...)
    BM->>Reg: register(tool_call_id, description, subagent_type)
    Reg-->>BM: BackgroundTask(task_id=k7Xm2p, agent_id=equity-analyst:uuid)
    BM->>SA: asyncio.create_task(_run_background_task)
    Note over BM: sets ContextVar current_background_tool_call_id
    BM-->>MA: pseudo-result "Task-k7Xm2p deployed in background"

    Note over MA,SA: Main agent continues other work while subagent runs concurrently

    MA-->>Orch: turn ends, stream exhausted

    Orch->>Reg: check_and_get_notification()
    Reg-->>Orch: no unseen results yet

    alt tasks still running
        Orch->>Reg: wait_for_all(timeout=300s)
        loop poll every 2s
            Reg->>Reg: asyncio.wait(tasks, timeout=2s)
            Reg->>Reg: check message_checker() for user steering
        end
        SA-->>Reg: asyncio task done
        Reg->>Reg: task.completed=True, task.result=...
    end

    Orch->>Reg: check_and_get_notification()
    Reg->>Reg: sync done asyncio tasks, mark result_seen=True
    Reg-->>Orch: "Task-k7Xm2p completed. Call TaskOutput(task_id=...)"

    Orch->>MA: agent.aupdate_state HumanMessage notification as_node=__start__
    Note over Orch: current_state=None, resume from checkpoint
    Orch->>MA: astream(None, config)

    MA->>MA: calls TaskOutput(task_id=k7Xm2p)
    MA->>MA: synthesizes results, responds
    MA-->>Orch: turn ends

    Orch->>Reg: check_and_get_notification()
    Reg-->>Orch: no new results
    Orch-->>Orch: return final result
```

---

## Combined — Full Agent Team Orchestration

Shows how all three layers compose for a realistic parallel subagent run from client request to final response.

```mermaid
sequenceDiagram
    participant C as Client
    participant Srv as Server POST /threads/id/messages
    participant Orch as BackgroundSubagentOrchestrator
    participant MA as Main Agent + Full Middleware Stack
    participant BM as BackgroundSubagentMiddleware
    participant Reg as BackgroundTaskRegistry
    participant SA1 as equity-analyst subagent
    participant SA2 as data-prep subagent

    Note over C,SA2: LAYER 1 — Build time: SubagentRegistry + SubagentCompiler run inside PTCAgent.create_agent()
    Note over C,SA2: Produces SubAgent TypedDicts embedded in the Task tool via SubAgentMiddleware

    C->>Srv: POST /api/v1/threads/{id}/messages
    Srv->>Orch: astream(input_state, config)

    loop Orchestrator loop, max 3 iterations

        Orch->>MA: astream(current_state, config)

        Note over MA: LAYER 2 — SubAgentMiddleware exposes Task tool to LLM

        MA->>MA: LLM reasons, dispatches 2 parallel Task calls
        MA->>BM: Task(init, equity-analyst, "analyze AAPL earnings")

        Note over BM: LAYER 3 — BackgroundSubagentMiddleware intercepts before handler fires

        BM->>Reg: register task → task_id=abc123
        BM->>SA1: asyncio.create_task (non-blocking)
        BM-->>MA: "Task-abc123 deployed"

        MA->>BM: Task(init, data-prep, "fetch 5yr OHLCV for AAPL")
        BM->>Reg: register task → task_id=def456
        BM->>SA2: asyncio.create_task (non-blocking)
        BM-->>MA: "Task-def456 deployed"

        MA->>C: SSE events streamed, main agent turn ends

        par SA1 runs concurrently
            SA1->>SA1: execute_code, web_search, finance tools
            SA1-->>Reg: asyncio task done
        and SA2 runs concurrently
            SA2->>SA2: execute_code, fetch price data, write CSV
            SA2-->>Reg: asyncio task done
        end

        Orch->>Reg: check_and_get_notification()
        Reg-->>Orch: both tasks complete and unseen

        Orch->>MA: aupdate_state HumanMessage "Task-abc123 and Task-def456 complete"
        Note over Orch: current_state=None, resume from checkpoint
        Orch->>MA: astream(None, config)

        MA->>MA: TaskOutput() retrieves both results
        MA->>MA: synthesizes final analysis report
        MA->>C: SSE final response streamed

        Orch->>Reg: check_and_get_notification()
        Reg-->>Orch: no new results
        Orch-->>Orch: exit loop

    end

    Srv->>C: stream complete
```

---

## Key relationships

- **Layer 1** is purely build-time — zero runtime overhead, produces static `SubAgent` TypedDicts
- **Layer 2** is the LLM-facing contract — the main model only knows about `Task(init|update|resume)`
- **Layer 3** wraps Layer 2 transparently — `BackgroundSubagentMiddleware` sits *outside* `SubAgentMiddleware` in the middleware stack and intercepts `Task` calls before the actual handler fires, replacing blocking invocation with fire-and-notify; `BackgroundSubagentOrchestrator` drives the outer re-invocation loop
