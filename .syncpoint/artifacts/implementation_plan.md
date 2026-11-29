# Update AI Agent `--self-learn` Instructions for Status Lifecycle Tracking

## Goal
Update iTrack's AI agent `--self-learn` prompt, structured `--self-learn --json` rules, [INSTALLATION-INSTRUCTIONS.md](file:///home/dastoor/Projects/itrack/INSTALLATION-INSTRUCTIONS.md), and unit tests so AI agents are explicitly instructed that on **every** user request (starting a new change or continuing an existing change), they must first update the issue tracker status lifecycle (`open` on initial creation -> `in_progress` when starting work, then keeping both lifecycle status and progress comments synchronized throughout execution).

## Proposed Changes

### 1. AI Agent `--self-learn` Prompt & Rules
#### [MODIFY] [discovery.py](file:///home/dastoor/Projects/itrack/itrack_core/discovery.py)
- **`build_self_learn_payload()` (`rules`):**
  - Update `change_first_check_existing` to state explicitly that whenever the user asks for any change (new or continuing), the agent must check existing issues first and **first update the issue tracker status lifecycle**:
    - If no connected issue exists, create a new issue of an appropriate type (`bug | feature | task | improvement | todo`) in the initial `open` lifecycle state (`DEFAULT_STATUS = "open"`), then immediately transition it to `in_progress` (`itrack.py status <N> in_progress --json` or `comment add ... --status in_progress`) when starting work.
    - If a connected issue already exists, load it (`context <N>` / `show <N>`) and transition/ensure its status is `in_progress` (`itrack.py status <N> in_progress --json`, or `reopen <N>` + `status <N> in_progress`, or `comment add|append ... --status in_progress`) before performing the work.
  - Add a dedicated `status_lifecycle_first` rule in `payload["rules"]` specifying the full canonical lifecycle (`open` -> `in_progress` -> `blocked` / `resolved` / `closed`) and requiring agents to keep both progress comments (`comment add`, `comment edit`, `comment append`, `comment sync`) and the ticket's lifecycle status (`status`, `edit --status`, `close`, `reopen`, or `--status` on comment commands) up to date as user requests progress or finish.
- **`render_self_learn_prompt()` (`## 7. AI Agent Change-Tracking, Progress & Sync-Point Protocol` and `## 8. Multi-Step Autonomous Agent Workflows`):**
  - Keep existing heading `"## 7. AI Agent Change-Tracking, Progress & Sync-Point Protocol"` and all required phrases verbatim so existing contracts stay intact.
  - Add an explicit **First-Step Status Lifecycle Rule** requiring:
    1. Search/list existing issues first (`find`, `list`, `todo list`).
    2. For a **new change**: create the issue in `open` (`create ... --status open` / default `open` or `todo add ...`), then transition to `in_progress` (`itrack.py status <N> in_progress --json` or combined with a starting comment) as soon as work begins.
    3. For a **continuing change**: load the existing issue (`context <N>` / `show <N>`) and first move its lifecycle status to `in_progress` before resuming work.
    4. **Continuous status & comment updates**: throughout any work the user asks for, update status appropriately (`open`, `in_progress`, `blocked`, `resolved`, `closed`) alongside concise progress comments and `[SYNC-POINT]` handoffs.
  - Update Section 8 workflows to demonstrate `create` (`open`) -> `status <N> in_progress` -> `comment add/append` -> `comment sync ... --status resolved` / `close <N>`.

### 2. Agent Bootstrap Documentation
#### [MODIFY] [INSTALLATION-INSTRUCTIONS.md](file:///home/dastoor/Projects/itrack/INSTALLATION-INSTRUCTIONS.md)
- Update `### AI Agent Operating Protocol` to match `--self-learn`: explicitly instruct AI agents to create new issues in `open`, move tickets to `in_progress` first when starting or continuing work, and update both lifecycle statuses (`open`, `in_progress`, `blocked`, `resolved`, `closed`) and comments as work progresses.

### 3. Tests
#### [MODIFY] [test_self_discovery_and_init.py](file:///home/dastoor/Projects/itrack/tests/unit_and_cli/test_self_discovery_and_init.py)
- Strengthen `test_self_learn_agent_prompt_and_json_contract` and `test_installation_instructions_documents_todo_commands_and_agent_protocol` to assert the new lifecycle guidance in `--self-learn`, `--self-learn --json` (`status_lifecycle_first` rule + `open` / `in_progress`), and `INSTALLATION-INSTRUCTIONS.md`.

## Verification Plan
- Run `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli/test_self_discovery_and_init.py -v`
- Run `/home/dastoor/.venvs/itrack/bin/python -B -m pytest -p no:cacheprovider tests/unit_and_cli -v`
- Verify `itrack.py --self-learn` and `itrack.py --self-learn --json` output cleanly.
