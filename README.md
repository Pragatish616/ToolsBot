<div align="center">

# 🛠️ ToolsBot

### The AI teammate that lives in your Slack, ships your code, and never merges without your click.

[![GitHub stars](https://img.shields.io/github/stars/Pragatish616/ToolsBot?style=for-the-badge&logo=github&color=FFD43B)](https://github.com/Pragatish616/ToolsBot/stargazers)
[![License: MIT](https://img.shields.io/github/license/Pragatish616/ToolsBot?style=for-the-badge&color=2EA44F)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Slack](https://img.shields.io/badge/Slack-app-4A154B?style=for-the-badge&logo=slack&logoColor=white)](#-quickstart)
[![Powered by Claude](https://img.shields.io/badge/powered%20by-Claude-D97757?style=for-the-badge&logo=anthropic&logoColor=white)](https://www.anthropic.com/claude)
[![Status: alpha](https://img.shields.io/badge/status-alpha-orange?style=for-the-badge)](#-roadmap)

**[Quickstart](#-quickstart)** · **[How it works](#-how-it-works)** · **[Safety](#-safety-first)** · **[Commands](#-commands)** · **[Roadmap](#-roadmap)** · **[Plan](docs/PLAN.md)**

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
- **📚 It remembers.** Every commit is indexed, so *"why did we change the login timeout?"* gets a real answer with links.
- **🐛 It watches your back.** Linters, tests and an AI review run on every change before you are asked to approve.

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
| Agent | Edits code, runs tools, opens PRs | LLM tool-use loop with Claude |
| Commit memory | Answers questions about history | Information retrieval (BM25) |
| Bug watch | Finds problems before you approve | Static analysis + LLM review |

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

**You need:** Python 3.11+, Docker (for project mode), a Slack workspace where you can install apps, and a GitHub account.

```bash
git clone https://github.com/Pragatish616/ToolsBot.git
cd ToolsBot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
cp .env.example .env
```

1. **Create the Slack app** from `slack/manifest.yml` at [api.slack.com/apps](https://api.slack.com/apps) and turn on Socket Mode. No public URL needed.
2. **Create a GitHub App** with *Contents*, *Pull requests*, *Issues* and *Administration (read)* permissions, and install it on your repo.
3. **Fill in `.env`:**

   ```ini
   SLACK_BOT_TOKEN=xoxb-...
   SLACK_APP_TOKEN=xapp-...
   GITHUB_APP_ID=123456
   GITHUB_PRIVATE_KEY_PATH=./toolsbot.private-key.pem
   ANTHROPIC_API_KEY=...        # or sign in once with: ant auth login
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
| `/toolsbot why <file or topic>` | Explain past changes from commit memory |
| `/toolsbot status` | Show open tasks and pending approvals |
| `/toolsbot undo` | Open a revert PR for the last merged ToolsBot change |
| `/toolsbot quiet <channel>` | Stop listening to a channel |

## ⚙️ Configuration

Everything lives in `toolsbot.yaml`:

```yaml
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
│   │   └── agent.py    # Claude tool-use loop
│   ├── actions/        # GitHub: branches, PRs, issues, invites
│   ├── project_mode/   # blueprint, sandbox setup, tree guard
│   ├── memory/         # commit index and search
│   ├── bugwatch/       # linters, tests, AI review
│   └── sandbox/        # Docker runner
├── data/               # labelled Slack messages
├── eval/               # benchmarks and reports
├── slack/manifest.yml
├── tests/
├── docs/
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

Method and datasets: [docs/PLAN.md](docs/PLAN.md#6-evaluation).

## 🗺️ Roadmap

- [ ] **v0.1 · Listen.** Slack app, task detector, suggestions in threads
- [ ] **v0.2 · Act.** Quick tasks, pull requests, one-click approval, risk tiers
- [ ] **v0.3 · Remember.** Commit memory and `/toolsbot why`
- [ ] **v0.4 · Protect.** Bug watch on every PR
- [ ] **v0.5 · Build.** Project mode: blueprint, sandbox setup, tree guard
- [ ] **v1.0 · Team-ready.** Multi-repo support, dashboard, GitLab support

Full plan: [docs/PLAN.md](docs/PLAN.md).

## ❓ FAQ

**Will it spam my channels?**
No. It only speaks when it is confident a message is a task, and in `suggest` mode it asks before doing anything. You can quiet any channel.

**Can it break my code?**
It can propose a bad change, like any teammate. It cannot merge one: every change is a pull request with checks, and a person decides.

**Does it read all our messages?**
Only in channels you invite it to. A small local model filters out ordinary chatter first, so only messages that look like tasks are sent to the LLM.

**Which AI does it use?**
Claude (`claude-opus-5-5`) for planning and coding, plus a lightweight task detector trained on labelled Slack messages.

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
