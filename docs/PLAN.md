# ToolsBot — Project Plan

> Working plan for building ToolsBot. The README describes the product; this file describes how we get there.

## 1. Goal

Build an AI teammate that lives in Slack and:

1. **Notices tasks** in team conversations, even when nobody tags it.
2. **Does small tasks itself** (README edits, typo fixes, small code changes, issues, collaborator invites) on a separate branch, then **stops one click before the change is final** so a person checks it.
3. **Recognises big tasks** (a whole new project), drafts a blueprint, and after approval sets up the project: folder tree, dependencies, dev tools and agent skills, inside a sandbox.
4. **Remembers every commit**, so the team can ask why something changed.
5. **Watches for bugs** on every change and reports them in Slack.

Success for the course means a live demo of the full loop plus measured results for the AI parts (Section 6).

## 2. How a message flows through ToolsBot

```
Slack message
  → 1. Detector      Is this a task? (trained classifier)
  → 2. Router        Quick task or project? (rules + LLM)
  → 3. Risk ranker   Tier 0–3 (rule-based expert system)
  → 4. Planner       Ordered steps with preconditions
  → 5. Agent         Claude tool-use loop, works on a branch / in a sandbox
  → 6. Checks        Linters, tests, AI review
  → 7. Approval      Slack buttons: Approve / Show diff / Discard
  → 8. Memory        Commit stored and indexed for later questions
```

Every step posts its status into the Slack thread, so the team can see what the bot is doing.

## 3. Key design decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | Fits the course and the ML libraries |
| Slack connection | Slack Bolt in **Socket Mode** | No public server or URL needed, so it works on a laptop |
| Reading messages | Slack **events** (new messages as they arrive) | Avoids Slack's strict history-reading limits |
| GitHub access | A **GitHub App** with minimal permissions | Short-lived tokens, per-repo install, clear audit trail |
| Agent model | Claude Opus 5.5 (`claude-opus-5-5`) via the Anthropic Python SDK | Strong at code; we write the tool loop ourselves so every risky step can pause for approval |
| Task detector | TF-IDF + Logistic Regression, compared with Naive Bayes and an LLM baseline | Cheap, fast, explainable, and gives us numbers to report |
| Risk ranker | Rule-based expert system (YAML rules) | Every decision can be explained line by line |
| Sandbox | Docker container per project or task | Installing packages runs other people's code; it never touches the host |
| Memory | SQLite with full-text search (BM25); embeddings later | Zero setup, good enough for one team's history |
| Approval | Slack Block Kit buttons, checked against an allowlist | The "one click away" step |

## 4. Risk tiers

| Tier | Examples | What happens |
|---|---|---|
| 0 · Read-only | Summarise a thread, answer "why did X change?" | Answers straight away |
| 1 · Low-risk write | README wording, typo fix, open an issue | Pull request + **Approve & merge** button |
| 2 · Code change | Small bug fix, rename a function | Pull request, checks must pass, then the button |
| 3 · Sensitive | Add a collaborator, change dependencies or CI files | Only a **repo owner** can approve; full details shown first |

Things the bot never does: touch secrets, change branch protection, push straight to `main`, or merge without a click.

## 5. Phases

Week numbers assume about 10 weeks; stretch or squeeze them to fit the deadline.

### Phase 0 · Setup (week 1)
- Free test Slack workspace, test GitHub org and a throwaway repo.
- Repo skeleton, `pyproject.toml`, linting and tests in GitHub Actions.
- Slack app that replies "hello" in a thread (Socket Mode works end to end).

### Phase 1 · Task detector (weeks 2–3)
- Build a labelled dataset of **400–600 messages**: `task` / `not_task`, plus a task type (`readme`, `code`, `issue`, `access`, `project`). Mix our own team chat (with everyone's consent) and written examples.
- Train TF-IDF + Logistic Regression and Naive Bayes; compare with an LLM zero-shot baseline.
- Report precision, recall and F1 on a held-out test set.
- **Done when:** the detector runs inside the bot and the metrics table is filled in.

### Phase 2 · Quick tasks with one-click approval (weeks 3–5)
- Risk rules (YAML) and the planner.
- Actions: edit README, fix a typo, small code change, create an issue.
- Branch → commit → pull request → Slack card with **Approve & merge / Show diff / Discard**.
- Only allowlisted users can approve; Tier 3 only by owners.
- Stretch: collaborator invites (Tier 3).
- **Done when:** a Slack message turns into a merged pull request after one click.

### Phase 3 · Commit memory (weeks 5–6)
- Index every commit: message, files, diff summary, linked Slack thread.
- `/toolsbot why <file or topic>` answers with links to the commits.
- **Done when:** questions about past changes are answered with correct links.

### Phase 4 · Bug watch (weeks 6–7)
- On each pull request: run linters (ruff), tests (pytest) and Semgrep, then an AI review of the diff.
- Post a short summary in the thread; block the Approve button on failing checks for Tier 2+.
- **Done when:** a bug planted in a test PR is caught and reported.

### Phase 5 · Project mode (weeks 7–9)
- Router flags "build a whole project" requests.
- Claude drafts a **blueprint**: goal, stack, folder tree, dependencies, dev tools, agent skills, first milestones.
- The team approves the blueprint in Slack (the same one-click rule).
- Inside Docker: create the folder tree, install pinned dependencies from official registries only, set up linters, tests, a `CLAUDE.md` and project skills, and a minimal working prototype.
- **Tree guard:** on later pull requests, flag files placed outside the agreed layout and suggest where they belong.
- **Done when:** "build a todo API with FastAPI" ends as a new repo with a running prototype and passing tests.

### Phase 6 · Evaluation, report, demo (weeks 9–10)
- Run the full evaluation (Section 6), record the demo video, write the report.

## 6. Evaluation

| What | Metric | How |
|---|---|---|
| Task detector | Precision, recall, F1 | Held-out labelled messages; compare 3 models |
| Router (quick vs project) | Accuracy | Labelled subset |
| Risk ranker | Agreement with human labels | 100 labelled tasks |
| Quick tasks | Success rate (PR correct with no edits) | 30 scripted requests |
| Human approval | % approved vs discarded | Logged during testing |
| Bug watch | Planted bugs caught | 10 PRs with known bugs |
| Speed | Median time from message to PR | Logged |

Precision matters most for the detector: a bot that jumps on casual chat gets muted.

## 7. Risks and how we handle them

| Risk | Mitigation |
|---|---|
| Bot acts on casual chat | Confidence threshold; it **asks** before working ("Looks like you want X. Do it?") |
| Someone tricks it through a message (prompt injection) | Message text is treated as data; fixed tool list; Tier 3 needs an owner; nothing merges without a click |
| Installing a malicious package | Docker sandbox, official registries only, pinned versions, dependency list shown for approval first |
| Wrong code change | Every change is a pull request; checks run; the human reviews before merge; `/toolsbot undo` opens a revert PR |
| Slack API limits | Use events, not history scraping; Socket Mode for local runs |
| API cost | Detector runs locally; Claude is called only for real tasks; effort is lowered for simple steps |
| Scope creep | Phases 0–4 are the must-have; Phase 5 is cut down if time runs short |

## 8. Team roles (for 3–4 people)

| Role | Owns |
|---|---|
| ML lead | Dataset, detector, evaluation |
| Agent lead | Planner, Claude tool loop, actions, project mode |
| Integrations lead | Slack app, GitHub App, approval flow, memory |
| Quality lead (or shared) | Sandbox, bug watch, tests, demo and report |

## 9. Demo script (5 minutes)

1. Someone writes "the README says recieve, can someone fix it" in `#dev`.
2. ToolsBot replies with the task, opens a PR, shows **Approve & merge**. Click → merged.
3. "Can you add @alex as a collaborator?" → Tier 3 card that only the owner can approve.
4. `/toolsbot why README.md` → answer with commit links.
5. A PR with a planted bug → bug watch flags it and blocks approval.
6. "Let's build a todo API with FastAPI" → blueprint card → approve → new repo with a running prototype.
7. Close with the evaluation table.
