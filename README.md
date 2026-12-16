<div align="center">

# 🛠️ ToolsBot

### The AI teammate that lives in your Slack, ships your code, and never merges without your click.

[![GitHub stars](https://img.shields.io/github/stars/Pragatish616/ToolsBot?style=for-the-badge&logo=github&color=FFD43B)](https://github.com/Pragatish616/ToolsBot/stargazers)
[![License: MIT](https://img.shields.io/github/license/Pragatish616/ToolsBot?style=for-the-badge&color=2EA44F)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Slack](https://img.shields.io/badge/Slack-app-4A154B?style=for-the-badge&logo=slack&logoColor=white)](#-quickstart)
[![Runs locally with Ollama](https://img.shields.io/badge/runs%20locally-Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white)](#-local-ai-that-keeps-your-laptop-cool)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange?style=for-the-badge)](#-roadmap)

**[Quickstart](#-quickstart)** · **[How it works](#-how-it-works)** · **[RAG + MAG](#-knowledge-and-memory-rag--mag)** · **[Local AI](#-local-ai-that-keeps-your-laptop-cool)** · **[Safety](#-safety-first)** · **[Commands](#-commands)** · **[Roadmap](#-roadmap)**

</div>

---

Your team already decides what to build in Slack. Then someone has to remember it, open the repo, make the change, push it and tell everyone. **ToolsBot closes that gap.** It reads the conversation, spots the work, does it on a safe branch, and waits one click away for your approval.

```text
#dev-team
────────────────────────────────────────────────────────────────────
 Priya      10:42   the README still says "recieve" lol, someone fix pls

 ToolsBot   10:42   🔍 Task spotted · Tier 1 · README edit
                    Fix spelling "recieve" → "receive" (2 places)

                    ✅ Branch   toolsbot/fix-readme-spelling
                    ✅ PR #42   opened · all checks passed

                    [ ✅ Approve & merge ]  [ 👀 Show diff ]  [ 🗑️ Discard ]

 Priya      10:43   ✅ approved
 ToolsBot   10:43   🚀 Merged into main · remembered as commit a1b2c3d
────────────────────────────────────────────────────────────────────
```

## ✨ Why ToolsBot

- **👂 It listens.** Most coding bots wait to be tagged. ToolsBot also notices the tasks nobody assigned and asks if you want them done.
- **🖱️ You stay in control.** Every change lands on a branch as a pull request. Nothing reaches `main` until a person clicks **Approve**.
- **🧠 It knows small from big.** A typo gets fixed in seconds. A whole new project gets a blueprint, a clean folder tree and a working first version.
- **📚 It knows your project.** Graph-based RAG over your project, team and institution documents, so answers fit *your* deadlines and rules, with the source named.
- **🗃️ It remembers your work.** Memory-augmented generation (MAG) recalls past tasks, decisions and preferences before every response, so *"do it like last time"* just works.
- **🐛 It watches your back.** Linters, tests and an AI review run on every change before you are asked to approve.
- **💻 It runs on your laptop.** A local open model does the thinking, and a built-in thermal guard slows down or pauses work before your hardware gets too hot.

## ⚡ Two modes, one bot

### Quick tasks: done for you, one click from final

| You say in Slack | ToolsBot does | Tier |
|---|---|---|
| "fix the typo in the README" | Edits the file, opens a PR | 1 |
| "can we change the install section to use pip?" | Rewrites the section, opens a PR | 1 |
| "open an issue for the broken login button" | Creates a labelled GitHub issue | 1 |
| "rename `get_usr` to `get_user` everywhere" | Refactors, runs tests, opens a PR | 2 |
| "add @alex as a collaborator" | Prepares the invite, owner-only approval | 3 |

### Project mode: from idea to running prototype

When a message describes something big, such as *"let's build a todo API with FastAPI and Postgres"*, ToolsBot switches gears:

1. **📝 Blueprint.** It drafts the goal, tech stack, folder tree, dependencies, dev tools and first milestones, and posts it in the thread.
2. **✅ Approval.** Your team edits or approves the blueprint with one click.
3. **📦 Setup in a sandbox.** Inside a throwaway Docker container it creates the project tree, installs **only** the pinned dependencies and dev tools from the blueprint, and adds linters, tests, a `CLAUDE.md` and agent skills.
4. **🧪 Prototype.** It builds a minimal working version and proves it with passing tests.
5. **🌳 Tidy tree.** On every later PR, the tree guard flags files outside the agreed layout and suggests where they belong.
6. **🤝 Ongoing help.** Bug watch, commit memory and quick tasks keep working on the new project.

## 🔍 How it works

```mermaid
flowchart LR
    A[💬 Slack message] --> B{🔍 Task detector}
    B -- chatter --> Z[🙈 Ignore]
    B -- task --> R{🧭 Router}
    R -- small --> C[⚖️ Risk ranker]
    R -- big --> P[📝 Blueprint]
    P --> PA{{🖱️ Approve blueprint}}
    PA --> S[📦 Sandbox setup]
    S --> F
    C --> D[🗺️ Planner]
    D --> E[🤖 Agent works on a branch]
    E --> F[🧪 PR + checks + AI review]
    F --> G{{🖱️ Approve & merge}}
    G -- approve --> H[🚀 Merge + 📚 remember]
    G -- discard --> I[🗑️ Branch deleted]
```

| Stage | What runs | AI technique |
|---|---|---|
| Task detector | Decides if a message is a task, and what kind | Supervised classification (TF-IDF + Logistic Regression) |
| Router | Small task or whole project? | Rules + LLM judgement |
| Risk ranker | Assigns Tier 0–3 | Rule-based expert system |
| Planner | Ordered steps with preconditions | Classical planning |
| Agent | Edits code, runs tools, opens PRs | LLM tool-use loop (local model by default) |
| Knowledge (RAG) | Answers from project and institution documents | Graph-based RAG: knowledge graph + vector search |
| Memory (MAG) | Recalls past tasks, decisions and preferences | Memory-augmented generation: relevance + recency + importance |
| Bug watch | Finds problems before you approve | Static analysis + LLM review |

## 🧠 Knowledge and memory: RAG + MAG

ToolsBot grounds every answer in two kinds of retrieved context:

| | **RAG** · Retrieval-augmented generation | **MAG** · Memory-augmented generation |
|---|---|---|
| Looks up | What was written **before**: documents | What the agent **experienced**: its own history |
| Sources | Course or company brief, rubric, deadlines, team details, coding rules, the project's README and code | Every task it did, who asked, what you approved, and your saved preferences |
| Written by | You, by dropping files into `knowledge/` | ToolsBot, automatically after each task |
| Example | *"When is our submission due?"* → answer + source document | *"What did we finish last time?"* → summary + PR links |

```mermaid
flowchart LR
    Q[💬 Request] --> K[📚 RAG<br/>search documents]
    Q --> M[🗃️ MAG<br/>recall memories]
    K --> L[🤖 LLM]
    M --> L
    L --> A[✅ Answer or action<br/>with sources]
    A --> W[📝 Write new memory]
    W -.-> M
```

### 📚 RAG: graph-based knowledge

- Built on **[LightRAG](https://github.com/HKUDS/LightRAG)** (MIT): documents become a **knowledge graph** of people, deadlines, components and their links, plus vector search over the text.
- Questions about one thing (*"who reviews our project?"*) search the graph's entities; broad questions (*"what are the main requirements?"*) search its themes.
- Every answer names its source. When nothing relevant is found, ToolsBot says so instead of guessing.
- Re-indexes automatically when files in `knowledge/` change.

### 🗃️ MAG: long-term memory

- **Episodic memory:** every task is logged: the request, who asked, what was done, the approval, and links.
- **Semantic memory:** facts and preferences such as *"only run-required files go on GitHub"*. New facts arrive as a **"Remember this?"** card and are saved only after the owner taps **Remember**, so nobody can plant false memories through chat.
- **Reflection:** each day's episodes are condensed into a short summary memory, so old detail doesn't crowd out what matters.
- **Smart recall:** memories are ranked by **relevance + recency + importance**, following the memory-stream design from *Generative Agents* (Park et al., 2023), and the best few are added to the prompt.
- **You stay in control:** newer facts replace older conflicting ones, `/toolsbot memory` shows everything it remembers, and `/toolsbot forget` removes an item.

🔐 **Everything stays on your machine.** Documents, the knowledge graph, embeddings and memories are stored and searched locally.

## 💻 Local AI that keeps your laptop cool

ToolsBot runs its AI on your own machine through [Ollama](https://ollama.com). No cloud account is needed, and your code and conversations stay on your laptop.

### Models

| Role | Model | Size | Why this one |
|---|---|---|---|
| 🤖 Main model | [`qwen3.5:9b`](https://ollama.com/library/qwen3.5) | ~7.6 GB | Tool calling and an optional thinking mode, small enough to leave room for search |
| 🔎 Search for RAG + MAG | [`bge-m3`](https://ollama.com/library/bge-m3) | 1.2 GB | Multilingual embeddings, recommended by LightRAG |
| 🧪 Comparison | [`gemma4:12b`](https://ollama.com/library/gemma4) | ~8 GB | Second local model, used in evaluation |
| 🔍 Task detector | Our own trained classifier | Tiny, runs on CPU | Filters chatter so most messages never touch the GPU |

**Built for a 12 GB laptop GPU.** The main model, the search model and a 16K-token working context use about **11 GB**, so everything stays on the graphics card with room to spare.

**Prefer a cloud model?** Set `llm.provider` to `claude` or `openai` and ToolsBot uses Claude or Codex for the same tasks. Its tools are also exposed as an MCP server, so coding agents such as Claude Code or Codex can use them directly.

### 🌡️ Thermal guard

ToolsBot checks the GPU temperature every 5 seconds and adjusts its own workload before your hardware gets too hot.

| GPU temperature | Mode | What ToolsBot does |
|---|---|---|
| Below **80 °C** | 🟢 Normal | Full speed |
| **80–83 °C** | 🟡 Cool-down | Turns thinking off, trims the context, works one step at a time with short pauses, and posts *"Running in cool-down mode"* in Slack |
| **83 °C** and above | 🔴 Pause | Finishes the current step safely (never mid-commit), pauses everything else, and posts *"Paused to cool down"* in Slack |
| Back below **75 °C** | 🟢 Resume | Picks up the paused tasks automatically and tells you in Slack |

- **Fail-safe:** if the temperature can't be read, ToolsBot assumes it is hot and runs in cool-down mode.
- **Approvals still work:** you can tap **Approve** at any time; the task runs once the GPU has cooled.
- **Always visible:** `/toolsbot status` shows the current temperature and mode.

### Less heat by design

- **One request at a time:** the model never runs several jobs in parallel.
- **At most two models loaded:** the main model and the search model, nothing else.
- **Unloads when idle:** models leave GPU memory after 10 idle minutes, so the card can cool.
- **Thinking only when it helps:** off for Slack replies, routing and short text; on only for planning and code.
- **Capped context:** 16K tokens for everyday work, 32K only when building the knowledge graph.
- **Lighter memory use:** flash attention and a compressed context cache mean less work per word.
- **Heavy jobs ahead of time:** the knowledge graph is built once in advance, not during live work.

## 🛡️ Safety first

ToolsBot is built around one rule: **an AI may prepare a change, but only a human can make it final.**

| Tier | Examples | What happens |
|---|---|---|
| 0 · Read-only | Summaries, "why did X change?" | Answers right away |
| 1 · Low-risk write | Docs, typos, issues | PR + one-click approval |
| 2 · Code change | Small fixes, refactors | PR, checks must pass, then one click |
| 3 · Sensitive | Collaborators, dependencies, CI files | Repo **owner** only, full details shown first |

- 🔒 **No direct pushes to `main`.** Everything is a pull request you can review, approve or discard.
- 🧱 **Sandboxed installs.** Project setup runs in a disposable Docker container, never on your machine. Packages come from official registries with pinned versions.
- 🪪 **Least privilege.** A GitHub App with only the permissions it needs, and short-lived tokens.
- 🧾 **Full audit trail.** Every action is posted in the Slack thread and logged.
- 🧠 **Injection-aware.** Message text is treated as data, not commands. The agent has a fixed tool list and can never touch secrets or branch protection.
- ↩️ **Easy undo.** `/toolsbot undo` opens a revert PR for the last change ToolsBot merged.

## 🚀 Quickstart

**You need:** Python 3.11+, Docker (for project mode), [Ollama](https://ollama.com), an NVIDIA GPU with 12 GB of memory (recommended), a Slack workspace where you can install apps, and a GitHub account.

```bash
git clone https://github.com/Pragatish616/ToolsBot.git
cd ToolsBot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
cp .env.example .env

ollama pull qwen3.5:9b
ollama pull bge-m3
```

**Ollama settings for low heat** (set as environment variables, then restart Ollama):

```ini
OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=2
OLLAMA_KEEP_ALIVE=10m
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
```

1. **Create the Slack app** from `slack/manifest.yml` at [api.slack.com/apps](https://api.slack.com/apps) and turn on Socket Mode. No public URL needed.
2. **Create a GitHub App** with *Contents*, *Pull requests*, *Issues* and *Administration (read)* permissions, and install it on your repo.
3. **Fill in `.env`:**

   ```ini
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   GITHUB_APP_ID=123456
   GITHUB_PRIVATE_KEY_PATH=./toolsbot.private-key.pem
   # Optional, only if you switch to a cloud model:
   ANTHROPIC_API_KEY=...        # or sign in once with: ant auth login
   OPENAI_API_KEY=...
   ```

4. **Run it:**

   ```bash
   python -m toolsbot
   ```

5. Invite `@ToolsBot` to a channel and say *"fix the typo in the README"*.

## 💬 Commands

| Command | What it does |
|---|---|
| `@ToolsBot <request>` | Ask for something directly |
| `/toolsbot plan <idea>` | Start project mode with a blueprint |
| `/toolsbot ask <question>` | Answer from project and institution knowledge (RAG), with sources |
| `/toolsbot why <file or topic>` | Explain past changes from memory (MAG) |
| `/toolsbot memory` | List what ToolsBot remembers |
| `/toolsbot forget <item>` | Delete a memory |
| `/toolsbot status` | Show open tasks, pending approvals, GPU temperature and thermal mode |
| `/toolsbot undo` | Open a revert PR for the last merged ToolsBot change |
| `/toolsbot quiet <channel>` | Stop listening to a channel |

## ⚙️ Configuration

Everything lives in `toolsbot.yaml`:

```yaml
llm:
  provider: ollama       # ollama · claude · openai
  model: qwen3.5:9b
  context_tokens: 16384
  thinking: auto         # on for planning and code, off for simple replies

thermal:
  check_every_seconds: 5
  cooldown_at_c: 80      # 80–83 °C: slow down
  pause_at_c: 83         # 83 °C+: pause the queue
  resume_below_c: 75
  if_unreadable: cooldown

repos:
  - name: my-org/my-app
    channels: ["#dev", "#product"]

listening:
  mode: suggest          # suggest = ask first · mention = only when tagged
  min_confidence: 0.80

approvals:
  approvers: ["@priya", "@alex"]
  tier3_owners: ["@priya"]
  require_checks: true   # tier 2+ cannot be approved with failing checks

project_mode:
  sandbox: docker
  registries: [pypi, npm]
  pin_versions: true

knowledge:               # RAG
  folder: ./knowledge
  embedding_model: bge-m3
  include_slack_threads: true

memory:                  # MAG
  recall_top_k: 5
  weights: {relevance: 1.0, recency: 0.5, importance: 0.8}
  facts_need_approval: true
  daily_reflection: true
```

## 🗂️ Project structure

```text
ToolsBot/
├── src/toolsbot/
│   ├── slack/          # Slack Bolt app, events, approval buttons
│   ├── brain/
│   │   ├── detector.py # is this message a task?
│   │   ├── router.py   # quick task or whole project?
│   │   ├── risk.py     # rule-based risk tiers
│   │   ├── planner.py  # turns a task into ordered steps
│   │   └── agent.py    # tool-use loop
│   ├── llm/            # Ollama, Claude and OpenAI providers
│   ├── thermal/        # GPU temperature guard
│   ├── actions/        # GitHub: branches, PRs, issues, invites
│   ├── project_mode/   # blueprint, sandbox setup, tree guard
│   ├── knowledge/      # RAG: indexing and graph search
│   ├── memory/         # MAG: store, recall scoring, reflection
│   ├── bugwatch/       # linters, tests, AI review
│   └── sandbox/        # Docker runner
├── knowledge/          # your documents (local only, never committed)
├── data/               # labelled Slack messages
├── eval/               # benchmarks and reports
├── slack/manifest.yml
├── tests/
└── toolsbot.yaml
```

## 📊 Evaluation

We measure the AI, not just the demo. Results are filled in as each part ships.

| Component | Metric | Result |
|---|---|---|
| Task detector | Precision / Recall / F1 | — |
| Router | Accuracy (quick vs project) | — |
| Risk ranker | Agreement with human labels | — |
| Quick tasks | PRs correct with no edits | — |
| Bug watch | Planted bugs caught | — |
| Speed | Median time from message to PR | — |
| RAG | Correct answers on project questions, with vs without RAG | — |
| RAG | Right source document in the top 3 results | — |
| MAG | Correct recall of past tasks and preferences | — |
| MAG | Saved preferences followed without being reminded | — |
| Local models | Task success: `qwen3.5:9b` vs `gemma4:12b` | — |
| Thermal guard | Peak GPU temperature over a full demo run | — |

**Ablation:** the same tasks run four ways (model alone · + RAG · + MAG · + both) to show what each part adds.

| Setup | Task success | Answer accuracy |
|---|---|---|
| Model alone | — | — |
| + RAG | — | — |
| + MAG | — | — |
| + RAG + MAG | — | — |

## 🗺️ Roadmap

- [ ] **v0.1 · Listen.** Slack app, task detector, suggestions in threads
- [ ] **v0.2 · Act.** Quick tasks, pull requests, one-click approval, risk tiers
- [ ] **v0.3 · Know & remember.** Graph-based RAG over project documents, MAG long-term memory, `/toolsbot ask` and `/toolsbot why`
- [ ] **v0.4 · Protect.** Bug watch on every PR
- [ ] **v0.5 · Build.** Project mode: blueprint, sandbox setup, tree guard
- [ ] **v1.0 · Team-ready.** Multi-repo support, dashboard, GitLab support

## ❓ FAQ

**Will it spam my channels?**
No. It only speaks when it is confident a message is a task, and in `suggest` mode it asks before doing anything. You can quiet any channel.

**Can it break my code?**
It can propose a bad change, like any teammate. It cannot merge one: every change is a pull request with checks, and a person decides.

**Does it read all our messages?**
Only in channels you invite it to. A small local model filters out ordinary chatter first, so only messages that look like tasks are sent to the LLM.

**Which AI does it use?**
A local open model through Ollama by default, switchable to Claude or Codex with one setting. It also uses a lightweight task detector trained on labelled Slack messages, and local embeddings for knowledge and memory.

**Will it overheat my laptop?**
It is designed not to. Above 80 °C it slows down, at 83 °C it pauses, and it resumes once the GPU is back below 75 °C. Keep the laptop plugged in, on a balanced power mode, with its vents clear.

**Does it remember everything forever?**
It remembers what matters, ranked by relevance, recency and importance, and you can see or delete any memory. Retrieval can still miss things, so we measure recall accuracy instead of promising perfection.

## 🤝 Contributing

Pull requests are welcome. Open an issue first for big changes, then:

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## 📄 License

[MIT](LICENSE) © 2026 Pragatish616

<div align="center">

**If ToolsBot saves you a context switch, give it a ⭐**

</div>
