# AgentForge

A LangGraph multi-agent system that fixes bugs in a small web app and runs the tests,
inside a harness with path permissions, budgets, and full JSONL traces.
Browser verification with a computer-use agent is planned for v0.2.0.

## How it works

```mermaid
flowchart LR
    I([Issue]) --> P[Planner]
    P --> C[Coder]
    C --> T[Tester]
    T -->|tests pass + UI checks| B["Browser Verifier (v0.2)"]
    T -->|otherwise| E[Evaluator]
    B --> E
    E -->|revise| P
    E -->|pass / give up| X([Done])
```

- **Planner / Coder** are LLM nodes; **Tester / Evaluator** are plain code.
  The Planner also writes UI checks; in v0.1.0 the Browser Verifier is a placeholder
  that marks them `not_run`.
- **Harness**: tool schemas, path-scoped permissions (tests are read-only), call and time
  budgets, JSONL traces.
- **Up to 3 rounds**: failing tests are fed back to the Planner for another attempt.
- **Hidden checks**: each task has a `check.py` the agent never sees. It re-applies the
  agent's patch to a clean copy and checks the backend over HTTP and the page with Playwright.

## Quickstart

```bash
git clone https://github.com/megan12138/agentforge && cd agentforge
uv sync && uv run playwright install chromium
cp .env.example .env   # add your API key
uv run agentforge run task_01
```

The client is set up for DeepSeek's OpenAI-compatible API (`LLM_MODEL=deepseek-flash`).
Each run writes `runs/<run_id>/` with `trace.jsonl`, `patch.diff` and `report.md`.

To run every task twice and judge the runs with the hidden checks:

```bash
uv run agentforge eval --repeats 2
```

## Results

Small smoke test: 3 tasks × 2 runs, model `deepseek-flash`, run on 2026-12-21.
This is not a benchmark.

| Mode | Hidden check passed | Said pass, actually failed | Avg tokens | Avg time |
|---|---|---|---|---|
| baseline (no browser) | 5/6 | 1 | 24,419 | 14.8 s |

The one false pass (task_02, run 2): the agent fixed both the API and the error display,
but also renamed the error element from `#error` to `#todo-error`. The visible tests only
cover the API, so the system said "passed"; the hidden browser check could not find
`#error` and failed it.

Full table: [eval/results/20261221-002049/summary.md](eval/results/20261221-002049/summary.md).
See [an example run report](examples/task_02_baseline/report.md).

## Limitations

- Three hand-made tasks in one toy app.
- No container isolation: the agent has no shell tool and file access is limited
  to a per-run workspace, but the app runs as a local process.
- Results depend on the model and will vary between runs.

## Roadmap

See [ROADMAP.md](ROADMAP.md).
