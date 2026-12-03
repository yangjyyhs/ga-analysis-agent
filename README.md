# GA Analysis Agent

**English** · [繁體中文](README.zh-TW.md)

An AI agent for e-commerce analytics. Ask a business question in plain language. The agent writes and runs BigQuery SQL against GA4 event data, checks its own work, and answers with the numbers, its reasoning, and the exact SQL it used.

```
You: Where do we lose the most people in the December purchase flow, and who are they?

Agent: The biggest drop is view_item → add_to_cart (31.1%). No country or traffic
       medium is more than 2 pt below average, so the loss is site-wide rather than
       concentrated in one segment …
       [funnel table · segment table · hypothesis + verification query · actions · SQL]
```

## Why this agent

General-purpose LLMs can write SQL, but on analytics data they tend to make the same mistakes. They define metrics differently from one question to the next, miss known tracking gaps, and report findings that come from noise. This agent puts domain knowledge around the model so that its answers are consistent and can be checked.

| | What it does |
|---|---|
| **Analysis Skills** | Step-by-step playbooks for an analysis type, loaded only when a question needs one. The *purchase funnel* Skill finds the step where users drop off most and splits it by country and traffic medium. It ignores unknown values, small segments and gaps under 2 pt, tests one hypothesis with a separate query, and ties each recommendation to a number it found. |
| **Metric definitions** | One shared definition for users, buyers, orders, revenue, AOV, purchase rate, 30-day first-purchase and repeat rates, funnel steps, RFM and order-ID loss rate. Each one has reference SQL, so the same question always gets the same number. |
| **Data-quality awareness** | The agent knows the dataset's tracking gaps (missing transaction IDs, missing `add_to_cart` events, orders with zero revenue) and says so in the answer when a question's date range is affected. |
| **SQL guardrails** | Every query is parsed locally (only a single `SELECT` is allowed) and dry-run on BigQuery before it executes. If a query would scan more than 2 GB, the agent pauses and asks you first. Invalid SQL goes back to the model, which fixes it. |
| **Clarifying questions** | When the population, period, ranking or metric is ambiguous, the agent asks you instead of guessing. |
| **Observability** | Each step goes to a local log file. Optionally, LLM calls, tool calls and token usage are traced in [Langfuse](https://langfuse.com). |

## How it works

```mermaid
flowchart LR
    Q([Question]) --> LLM
    LLM -- answer --> A([Answer])
    LLM -- load_skill / read_reference --> T[tools]
    LLM -- run_sql --> C{check_sql}
    C -- "SELECT only, valid, ≤ 2 GB<br/>(or you approve)" --> T
    C -- "blocked / SQL error / declined" --> LLM
    T --> LLM
```

The agent is built on [LangGraph](https://langchain-ai.github.io/langgraph/). The `check_sql` gate is an ordinary graph node, not a tool, so the model cannot skip it. Approval uses LangGraph's `interrupt()`, and conversation memory uses a checkpointer.

Skills use **progressive disclosure**:

1. At startup, every `skills/*/SKILL.md` is scanned. Each Skill's name and description go into the system prompt, so adding a Skill needs no code change.
2. When a question matches a Skill, the model calls `load_skill` to read the full playbook.
3. The playbook tells the model which reference files (metric definitions, SQL) to read with `read_reference`.

The model only reads what the question needs. Each load is logged, so you can see which Skill and which references were used for each answer.

## Quick start

**Requirements:** [uv](https://docs.astral.sh/uv/getting-started/installation/), [gcloud CLI](https://cloud.google.com/sdk/docs/install), a Google Cloud project (BigQuery sandbox works, no credit card needed), and an API key for Claude or Gemini.

```bash
git clone https://github.com/yangjyyhs/ga-analysis-agent.git
cd ga-analysis-agent
make start
```

The first time you run it, a setup wizard asks for each value and checks it right away:

```
━━━ Step 1/5  Choose an LLM ━━━          Claude or Gemini
━━━ Step 2/5  API key ━━━                checked against the provider's API (no cost)
━━━ Step 3/5  Google sign-in ━━━         opens your browser (gcloud ADC)
━━━ Step 4/5  GCP project ━━━            BigQuery dry run on the dataset (no cost)
━━━ Step 5/5  Langfuse (optional) ━━━    tracing
```

Keys are typed hidden. They are saved only to `.env`, which is git-ignored and readable only by you.

The terminal UI and the agent's answers are in Traditional Chinese.

| Command | Without `make` | What it does |
|---|---|---|
| `make start` | `uv run ga-agent` | Start chatting; runs the setup wizard if anything is missing |
| `make setup` | `uv run ga-agent setup` | Run the setup wizard again |
| `make check` | | Check the configuration |
| `make studio` | `uv run langgraph dev` | Open the graph in LangGraph Studio |

> On macOS, `make` comes with the Xcode Command Line Tools (`xcode-select --install`). If you don't have them, use the `uv run` commands.

In the chat, type `/new` to start a new conversation and `/exit` to quit. Press Ctrl+C while the agent is working to cancel the current question.

## Data

[GA4 obfuscated sample e-commerce dataset](https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset): real GA4 event data from the Google Merchandise Store, 2020-11-01 to 2021-01-31.

```
bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*
```

Queries run in your own GCP project. A typical question scans 70–100 MB, well inside BigQuery's free tier of 1 TiB per month.

## Project structure

```
src/ga_analysis_agent/
├── graph.py, nodes.py, state.py   LangGraph flow: llm → check_sql → tools
├── tools.py                       run_sql, load_skill, read_reference
├── prompts.py, ga4_rules.md       System prompt and dataset query rules
├── skill_loader.py                Scans Skills and builds the catalog
├── skills/
│   ├── purchase-funnel/SKILL.md   Funnel drop-off analysis playbook
│   └── references/                Metric definitions and reference SQL
├── setup_wizard.py, preflight.py  Interactive setup and startup checks
└── __main__.py                    Terminal chat
Doc/
├── SPEC-v1.md                     Specification and design decisions
└── notes/                         Design notes (metric decisions, prompt design, …)
```

## Adding a Skill

Create `src/ga_analysis_agent/skills/<name>/SKILL.md` with `name` and `description` front matter, then restart the agent. Write the description as a routing rule: which questions the Skill covers and which it doesn't. That description is all the model sees when it decides whether to load the Skill. See [skills/README.md](src/ga_analysis_agent/skills/README.md).

## Roadmap

- More Skills: period-over-period comparison, retention, RFM segmentation
- Evaluation set with hand-verified answers, tracked in Langfuse Datasets
- BigQuery access through MCP
- Web chat UI with chart and dashboard generation

## References

The agent's design (the *Agent = LLM + Context + Tools* framing, the harness of constraints, verification and correction around the model, progressive disclosure of Skills, and keeping the prompt prefix stable for KV-cache reuse) draws on:

- Bojie Li, *AI Agents in Depth: Design Principles and Engineering Practice* (《深入理解 AI Agent：設計原理與工程實踐》). [github.com/bojieli/ai-agent-book](https://github.com/bojieli/ai-agent-book)

## License

[MIT](LICENSE)

## Tech stack

Python 3.12 · LangGraph · LangChain · Claude / Gemini · BigQuery · Langfuse · sqlglot · uv
