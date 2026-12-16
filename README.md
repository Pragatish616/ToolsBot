<div align="center">

# 🛠️ ToolsBot

### The AI teammate that lives in your Slack, ships your code, and never merges without your tap.

[![GitHub stars](https://img.shields.io/github/stars/Pragatish616/ToolsBot?style=for-the-badge&logo=github&color=FFD43B)](https://github.com/Pragatish616/ToolsBot/stargazers)
[![License: MIT](https://img.shields.io/github/license/Pragatish616/ToolsBot?style=for-the-badge&color=2EA44F)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Slack](https://img.shields.io/badge/Slack-app-4A154B?style=for-the-badge&logo=slack&logoColor=white)](#-quickstart)
[![LangGraph](https://img.shields.io/badge/agent-LangGraph-1C3C3C?style=for-the-badge)](#-how-it-works)
[![Runs locally with Ollama](https://img.shields.io/badge/runs%20locally-Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white)](#-local-ai-that-keeps-your-laptop-cool)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange?style=for-the-badge)](#-roadmap)

**[Quickstart](#-quickstart)** · **[How it works](#-how-it-works)** · **[RAG + MAG](#-knowledge-and-memory-rag--mag)** · **[Local AI](#-local-ai-that-keeps-your-laptop-cool)** · **[Safety](#-safety-first)** · **[Commands](#-commands)** · **[Evaluation](#-evaluation)**

</div>

---

Your team already decides what to build in Slack. Then someone has to remember it, open GitHub, set up the
environment, install everything and tell the others. **ToolsBot closes that gap.** It notices the task in the
conversation, does the work, and waits one tap away, on your phone, before anything becomes final.

```text
#campus-events
────────────────────────────────────────────────────────────────────────
 Vijay      10:42   Hey Pragatish, can you create a repo called campus-events
                    with a proper README for our college events app?
 ToolsBot   10:42   👀 That sounds like a task for me: a new repo with a README.
                    ✅ Created Pragatish616/campus-events and opened PR #1
                    ✋ Merge README into campus-events     @Pragatish
                    Risk: Normal (reversible) · Brain: ollama · qwen3.5:9b
                    [ Approve & merge ]  [ Reject ]
 Pragatish  10:43   (taps Approve on the phone)
 ToolsBot   10:43   Merged PR #1 into main (commit 3f9c2a1)
────────────────────────────────────────────────────────────────────────
```

## ✨ Why ToolsBot

- **👂 It listens.** Most coding bots wait to be tagged. A trained task detector also notices requests nobody tagged it in, and ignores ordinary chatter.
- **📱 You approve from your phone.** Every change waits on a Slack card. One tap merges, invites or builds; only the approvers' taps count.
- **🧠 It knows small from big.** A README fix becomes a pull request. *"Set up a Docker environment and a base prototype"* becomes a planned project: files, dependencies, tests, a running container and a Dev Container for VS Code.
- **📚 It knows your project.** RAG over your project and institution documents, with every answer citing its source.
- **🗃️ It remembers your work.** Memory-augmented generation (MAG) recalls past tasks, commits and approved facts, so *"now set it up in Docker"* knows which repo you mean.
- **💻 It runs on your laptop.** A local model does the thinking, and a thermal guard slows down or pauses work before the GPU gets too hot. Claude or OpenAI can be switched in with one command.

## ⚡ What it can do

| Someone says in Slack | ToolsBot prepares | Your tap does |
|---|---|---|
| "create a repo called campus-events with a README" | Private repo, README written from project knowledge, PR | Merges the README |
| "add a setup section to the README" | README rewrite on a branch, PR with diff preview | Merges it |
| "change the default port to 9000 in main.py" | Code edit (syntax-checked), PR with diff preview | Merges it (with an "Are you sure?" step) |
| "add vijay-k to campus-events" | Checks the user and repo exist | Sends the GitHub invite |
| "set up a docker environment and a base prototype" | A plan: files, stack, data model, dependency list | Writes the project, builds the image with live install logs, runs tests and lint, starts the container, opens VS Code; then a second tap pushes it to GitHub |
| "remember that the final review is on 22 December" | A "Remember this?" card | Saves it to long-term memory |
| "email the mentor the repo link" | A full draft written from memory | Sends it through Gmail |
| "what fields does an event have?" | An answer from knowledge and memory, with sources | (no tap needed: read-only) |

### Project mode: from a sentence to a running prototype

1. **📝 Plan.** The model chooses the data model (entity, fields, sample rows) for a fixed, tested FastAPI + SQLite template, so a small local model can't produce a broken project.
2. **✅ Approve.** The card lists the folder, stack, data model and every dependency with the reason it's needed.
3. **📦 Build.** Files are written to `~/ToolsBot/projects/<name>`, a Docker image is built and dependencies install with live progress in the Slack thread. Versions are pinned, and Linux wheels are kept in a wheelhouse on the laptop after the first download, so later builds install all 29 packages offline in seconds.
4. **🐛 Check.** pytest and ruff run inside the container; results are posted.
5. **🚀 Run.** The container starts, the health check passes, and you get a localhost link, a link for your phone on the same Wi-Fi, and the project opened in VS Code.
6. **🤝 Hand-off.** The project includes `AGENTS.md`, a Claude Code skill, a Dev Container and a REST client file, so people and coding agents can keep building.

## 🔍 How it works

The agent is a [LangGraph](https://github.com/langchain-ai/langgraph) state machine. The approval step is a LangGraph `interrupt`: the graph's state is saved to SQLite and resumes when the approver taps, even if the request came from another process.

```mermaid
flowchart LR
    A[💬 Slack message] --> D{🔍 Task detector}
    D -- chatter --> Z[🙈 Ignore]
    D -- task or question --> R[📚 RAG + 🗃️ MAG recall]
    R --> P[🛠️ Prepare<br/>tools do the safe work]
    P -- question --> Q[💬 Answer with sources]
    P -- change --> AP{{📱 Approval card<br/>LangGraph interrupt}}
    AP -- approve --> X[⚙️ Execute]
    AP -- reject --> N[↩️ Undo prepared work]
    X -- next step --> AP
    X --> M[📝 Write memory]
    N --> M
    Q --> M
```

| Stage | What runs | AI technique |
|---|---|---|
| Task detector | Is this message a task, and which kind (9 classes)? | Supervised classification: TF-IDF (word + character n-grams) + Logistic Regression, compared against Naive Bayes |
| Recall | Relevant documents and memories | Dense retrieval with `bge-m3` embeddings, TF-IDF fallback |
| Prepare | Extracts parameters (repo, user, fields) and writes content | LLM with JSON-schema constrained output |
| Approval | Waits for a human | Human-in-the-loop interrupt with persisted state |
| Execute | GitHub, Docker, Gmail, memory | Deterministic tools: the model never runs commands directly |
| Memory | Ranks what to remember | Relevance + recency + importance scoring (Generative Agents) |

## 🧠 Knowledge and memory: RAG + MAG

| | **RAG** · Retrieval-augmented generation | **MAG** · Memory-augmented generation |
|---|---|---|
| Looks up | What was written **before**: documents | What the agent **experienced**: its own history |
| Sources | Project brief, course details, team roles, deadlines, rubric | Every task, commit, merge, invite and build; approved facts; daily reflections |
| Written by | You, by dropping files into `knowledge/` | ToolsBot, after each task (facts only after a tap) |
| Example | *"What fields does an event have?"* → answer + `[K1] project-brief.md` | *"What did we finish today?"* → summary citing `[E4]` |

### 📚 RAG

- Markdown, text and PDF files in `knowledge/` are split by heading and paragraph, embedded with `bge-m3`, and searched by cosine similarity.
- The index rebuilds itself when a file changes. If the embedding model is down, search falls back to TF-IDF so answers still have sources.
- Answers cite their sources (`[K1]`), and the model is told to say "I don't know" when the documents don't say.

### 🗃️ MAG

- **Episodic memory:** every task is logged with its repo, commit, PR or port.
- **Semantic memory:** facts arrive as a **"Remember this?"** card and are saved only after the approver taps, so nobody can plant false memories through chat.
- **Reflection:** each evening the day's episodes are condensed into a short summary memory (`/toolsbot reflect` runs it now).
- **Recall:** memories are ranked by **relevance + recency + importance** (weights in `toolsbot.yaml`), following the memory stream in *Generative Agents* (Park et al., 2023). The top five go into the prompt.
- **Control:** `/toolsbot memory` lists everything, `/toolsbot forget F3` deletes a fact, `/toolsbot commits` lists every commit it made.

🔐 Documents, embeddings and memories are stored and searched on your machine.

## 💻 Local AI that keeps your laptop cool

| Role | Model | Size | Why this one |
|---|---|---|---|
| 🤖 Main model | [`qwen3.5:9b`](https://ollama.com/library/qwen3.5) | ~6.6 GB | Structured output and an optional thinking mode, small enough to leave room for embeddings |
| 🔎 Embeddings for RAG + MAG | [`bge-m3`](https://ollama.com/library/bge-m3) | 1.2 GB | Strong multilingual retrieval |
| 🔍 Task detector | Our trained classifier | < 5 MB, CPU | Filters chatter so most messages never touch the GPU |

**Built for a 12 GB laptop GPU.** Both models and a 16K-token context fit on the card.

**Switch the brain live:** `/toolsbot brain claude` (Claude Opus 5.5, with server-side refusal fallback) or `/toolsbot brain openai`. ToolsBot is also an **MCP server**, so Claude Code or Codex can send it requests; those still need your tap.

### 🌡️ Thermal guard

ToolsBot reads the GPU temperature with `nvidia-smi` every 5 seconds and adjusts its own workload.

| GPU temperature | Mode | What ToolsBot does |
|---|---|---|
| Below **80 °C** | 🟢 Normal | Full speed |
| **80–83 °C** | 🟡 Cool-down | Thinking off, context trimmed to 8K, a short rest before each model call, DM to the approver |
| **83 °C** and above | 🔴 Pause | Finishes the current step, holds every new model call, DM to the approver |
| Back below **75 °C** | 🟢 Resume | Continues automatically and says so |

- **Fail-safe:** if the temperature can't be read, it runs in cool-down mode.
- **One model call at a time**, enforced by a lock, so jobs never pile up on the GPU.
- **Visible:** `/toolsbot status` shows temperature, load, memory, peak temperature and mode.

Recommended Ollama settings (set as environment variables, then restart Ollama):

```ini
OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=2
OLLAMA_KEEP_ALIVE=10m
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
```

## 🛡️ Safety first

**An AI may prepare a change, but only a human can make it final.**

| Risk | Examples | What happens |
|---|---|---|
| 0 · Notes | Saving a fact to memory | One tap |
| 1 · Reversible | Merging a README PR, pushing a prototype | One tap |
| 2 · Elevated | Code changes, collaborator invites, emails, building on your laptop | Tap, then an **"Are you sure?"** dialog |
| — · Read-only | Questions, status, memory lists | No tap needed |

- 👤 **Only approvers count.** Approver Slack IDs are set in `.env`; anyone else who taps gets a private "only @you can approve" note.
- 🔒 **Pull requests, not pushes.** Changes reach `main` only by merging a PR after approval. Rejecting closes the PR and deletes the branch.
- ✋ **What runs before the tap:** creating a new private repo and opening a PR on a branch. Everything else (merging, invites, emails, writing files and installing on your laptop, saving memories) runs only after it.
- 🧱 **Installs stay in Docker.** Project dependencies install inside the container, not on your machine.
- 🧠 **Injection-aware.** Message text only fills parameters for a fixed set of tools; the model never runs shell commands.
- 🧾 **Audit trail.** Every step is posted in the thread and logged; `/toolsbot why <task>` replays it.

## 🚀 Quickstart

**You need:** Windows, macOS or Linux, Python 3.11+, Docker Desktop, [Ollama](https://ollama.com), the [GitHub CLI](https://cli.github.com) (signed in), a Slack workspace where you can install apps. An NVIDIA GPU with 12 GB is recommended for the local model.

```bash
git clone https://github.com/Pragatish616/ToolsBot.git
cd ToolsBot
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env

ollama pull qwen3.5:9b
ollama pull bge-m3
```

1. **Create the Slack app:** [api.slack.com/apps](https://api.slack.com/apps) → *Create New App* → *From a manifest* → paste [`slack-manifest.yaml`](slack-manifest.yaml). Socket Mode is on, so no public URL is needed.
2. **Tokens:** *Basic Information → App-Level Tokens* → create one with `connections:write` (`xapp-…`). *Install App* → copy the bot token (`xoxb-…`). Put both in `.env`.
3. **Approver:** in Slack, your profile → ⋯ → *Copy member ID* → `APPROVER_SLACK_IDS` in `.env`.
4. **GitHub:** run `gh auth login` once (or set `GITHUB_TOKEN` in `.env`).
5. **Knowledge:** drop your project brief and course documents into `knowledge/`.
6. **Check and run:**

   ```bash
   python -m toolsbot doctor     # every required line should say OK
   python -m toolsbot run
   ```

7. Invite `@ToolsBot` to a channel and say *"create a repo called demo-app with a README"*.

**No Slack yet?** Try the agent in the terminal: `python -m toolsbot try "create a repo called demo-app with a README"`, then `python -m toolsbot approve <task id>`.

**Use it from Claude Code:** `claude mcp add toolsbot -- <path-to>/.venv/Scripts/python.exe -m toolsbot mcp` (set `TOOLSBOT_MCP_CHANNEL` in `.env` to where the approval cards should go).

## 💬 Commands

| Command | What it does |
|---|---|
| `@ToolsBot <request>` or a DM | Ask for something directly |
| *(just talk)* | Untagged messages that look like tasks get picked up |
| `/toolsbot status` | Brain, GPU temperature, thermal mode, knowledge and memory size, waiting approvals |
| `/toolsbot ask <question>` | Answer from knowledge and memory, with sources |
| `/toolsbot do <request>` | Run a request as if you had mentioned the bot |
| `/toolsbot tasks` · `/toolsbot why <task>` | Recent tasks · the steps of one task |
| `/toolsbot memory` · `remember <fact>` · `forget <F id or text>` | See, add (with a tap) or delete memories |
| `/toolsbot commits` | Every commit and merge ToolsBot made |
| `/toolsbot reflect` | Write today's reflection now |
| `/toolsbot brain ollama\|claude\|openai` | Switch the model (approver only) |
| `/toolsbot reindex` | Rebuild the knowledge index (approver only) |
| `/toolsbot detector` | Task detector scores |

## ⚙️ Configuration

Secrets live in `.env` ([`.env.example`](.env.example)); behaviour lives in an optional `toolsbot.yaml` ([`toolsbot.example.yaml`](toolsbot.example.yaml)):

```yaml
llm:
  provider: ollama          # ollama | claude | openai
  model: qwen3.5:9b
  context_tokens: 16384
thermal:
  cooldown_at_c: 80
  pause_at_c: 83
  resume_below_c: 75
github:
  private_repos: true
  reviewers: []             # teammates to request PR reviews from
listening:
  notice_untagged_tasks: true
  min_confidence: 0.55
project_mode:
  projects_dir: ~/ToolsBot/projects
memory:
  weights: { relevance: 1.0, recency: 0.5, importance: 0.8 }
  facts_need_approval: true
```

## 🗂️ Project structure

```text
ToolsBot/
├── toolsbot/
│   ├── agent/
│   │   ├── graph.py       # LangGraph: detect → recall → prepare → approval → execute → memory
│   │   ├── skills.py      # what the agent can do: prepare + execute for each task type
│   │   └── runner.py      # starts tasks, posts approval cards, resumes on a tap
│   ├── detector/          # training data, held-out test set, classifier
│   ├── knowledge/rag.py   # RAG: chunking, embeddings, retrieval
│   ├── memory/mag.py      # MAG: episodes, facts, reflections, recall scoring
│   ├── llm/providers.py   # Ollama, Claude and OpenAI behind one interface
│   ├── thermal/guard.py   # GPU temperature guard
│   ├── tools/             # github.py, docker.py, project.py (prototype generator), gmail.py
│   ├── slack_app.py       # Slack Bolt app (Socket Mode), buttons, /toolsbot
│   ├── mcp_server.py      # MCP server for Claude Code / Codex
│   └── doctor.py          # setup checks
├── knowledge/             # your documents (local only, never committed)
├── tests/
├── slack-manifest.yaml
└── requirements.txt
```

## 📊 Evaluation

| Component | Metric | Result |
|---|---|---|
| Task detector (TF-IDF + Logistic Regression, selected) | Macro-F1 / accuracy on 36 hand-written messages it never saw | **0.978 / 0.972** |
| Task detector (TF-IDF + Naive Bayes, baseline) | Same test set | 0.918 / 0.917 |
| Task detector | Macro-F1 on a held-back 20% of the generated data | 1.000 |
| Agent loop | Offline tests: approval required, non-approver blocked, reject path, double-tap ignored | passing (`pytest`) |
| Generated prototype | Its own API tests, run by our `pytest` suite and inside Docker on every build | 6 / 6 passing |
| Local model (`qwen3.5:9b`) | Time to extract parameters / write a README / plan a prototype | ~1 s / ~5 s / ~14 s |
| Project mode | Approval tap to running container (offline build, tests, lint, health check) | ~36 s |

Run `python -m toolsbot train --llm` to also score a zero-shot LLM baseline on the same messages.

## 🗺️ Roadmap

- [x] **v0.1 · Listen.** Slack app, trained task detector, untagged task pickup
- [x] **v0.2 · Act.** README and code PRs, collaborator invites, email, phone approvals with risk levels
- [x] **v0.3 · Know & remember.** RAG over project documents, MAG long-term memory with reflection
- [x] **v0.4 · Build.** Project mode: Docker environment, base prototype, tests and lint in the container
- [x] **v0.5 · Stay cool.** Thermal guard, local model by default, live brain switching, MCP server
- [ ] **v0.6 · Graph knowledge.** [LightRAG](https://github.com/HKUDS/LightRAG) engine for entity-level questions
- [ ] **v0.7 · Undo.** One-tap revert PR for the last merged change
- [ ] **v1.0 · Team-ready.** GitHub App identity, multi-repo routing, dashboard

## ❓ FAQ

**Will it spam my channels?**
No. Untagged messages only get a reply when the detector is confident they are a task (`min_confidence`, default 0.55). Chatter is ignored without touching the model.

**Can it break my code?**
It can propose a bad change, like any teammate. It can't merge one: changes are pull requests with a diff preview, and only an approver's tap merges them.

**Does it read all our messages?**
Only in channels it's invited to. The detector runs on your laptop's CPU, and only task-like messages reach the model, which also runs on your laptop unless you switch to a cloud brain.

**Will it overheat my laptop?**
It is designed not to: cool-down at 80 °C, pause at 83 °C, resume below 75 °C. Keep the laptop plugged in with its vents clear.

**Does it remember everything forever?**
It remembers what it did and what you approved, ranked by relevance, recency and importance. You can list and delete any memory.

## 🤝 Contributing

```bash
pip install -r requirements.txt
pytest
```

## 📄 License

[MIT](LICENSE) © 2026 Pragatish616

<div align="center">

**If ToolsBot saves you a context switch, give it a ⭐**

</div>
