# Agent roles, instructions and skills

Edit shared profiles in `agents/`, the working agreement in `agent-kit/instructions.md`, and reusable procedures in `skills/<name>/SKILL.md`. A repository owns its root and nested `AGENTS.md`, path-specific Copilot instructions, domain skills and product fixtures. Use a pull request in the repository that owns the material.

| Stage | Profile or skill | Handoff |
| --- | --- | --- |
| Product decision | Product owner | Priorities, acceptance or a decision on an unresolved tradeoff |
| Coordination and context | `finance-coordinator`, `finance-handoff` | Issue selected by Anton, one owner, scoped inputs and pinned revisions |
| Environment | `finance-preflight` | Available checks, fixture revision and any missing prerequisite |
| Analysis and UI design | `finance-analyst`, `finance-designer` | Synthetic acceptance examples and accepted UI references when applicable |
| Implementation | `finance-implementer` | Tested draft PR and exact head |
| Independent review and QA | `finance-reviewer`, `finance-review`, `finance-qa` | One Codex or Copilot review of the latest commit after draft removal, with test results for Anton’s merge decision |
| Release and observability | `finance-devops` and the named operator | Build, artifact, operator handoff and release evidence |

## Using the files

Codex starts from the consumer's `AGENTS.md`. It links to the shared working agreement at `.github/copilot-instructions.md`, which is also the repository-wide entry point for Copilot. Read the relevant local profile for the assigned role. Copilot custom profiles live in `agents/` here and `.github/agents/` in a consumer. The local copies pin the same version for both providers. This setup supplies role instructions to Codex and leaves its model and delegation settings with the executor.

Both providers can discover the checked-in skills under `.agents/skills/` in each consumer. Agents can read the entire kit without network access or a special checkout step. For a Budget UI task, the handoff supplies its source SHA and fixture, the frontend instructions supply its viewport and localization evidence, and the shared review skill checks the PR head.

## Updating a consumer

Use a normal clone of this governance repository, including prior pins, alongside the consumer checkout. Run these commands from the governance root. Use the reviewed governance commit for the change.

```sh
revision=$(git rev-parse HEAD)
python3 tools/sync_agents.py ../frontend --revision "$revision"
python3 tools/sync_agents.py ../frontend --revision "$revision" --check
git -C ../frontend diff
git -C ../frontend status --short
```

Open a consumer PR with the generated files and `.github/finance-lab-agents.rev`. On first adoption, add a link to `.github/copilot-instructions.md` in the consumer's root `AGENTS.md`. Keep local role and skill names distinct from the shared catalog. A local file at a managed path is adopted only if it already matches the shared version. Reconcile any conflicting edits in the appropriate source before retrying.

To audit an existing checkout, run `python3 tools/sync_agents.py ../frontend --revision "$(cat ../frontend/.github/finance-lab-agents.rev)" --check`. Exit 0 means the checkout matches, 1 means an update is needed, and 2 means the input or local content needs attention. To roll back, regenerate using the previously accepted SHA or revert the consumer PR. Update each consumer through its normal review and CI gates. The active legacy repository uses the same contract during the split.

## Building a task context

The Context Builder emits a JSON bundle for one stage of an owner-selected issue. Frontend work starts with design. The other routes start with implementation. Review and QA follow. The caller supplies the stage and its assignment. Generating a bundle is read-only and never claims work, updates status or merges a PR.

### Product backlog

Use the [version 3 example](examples/context-product.json) and the [request schema](context-request.schema.json). Install the validator with Python 3.11+ in a virtual environment. Git and public GitHub access are required.

```sh
python3 -m pip install -r tools/context-requirements.txt
python3 tools/build_context.py agent-kit/examples/context-product.json implement > context.json
```

The example records the intake revisions of [product #86](https://github.com/finance-lab-project/product/issues/86). For live work, reconcile the handoff with current `product/main` and the target before running it. Supply the reviewed product and governance commits. The builder reads all four gitlinks from the product commit. Any supplied component SHA must match. A component target must also pin the supplied governance commit in `.github/finance-lab-agents.rev`. The current Budget UI route uses the pinned backend category contract and frontend fixture.

Use the issue URL for a handoff in its description or append `#issuecomment-N` for a comment. A transferred link such as [frontend #1](https://github.com/finance-lab-project/frontend/issues/1) resolves to [product #64](https://github.com/finance-lab-project/product/issues/64). The builder checks the target against component labels and records the milestone number and title, or null for unscheduled work. It combines native blockers with the backlog's explicit “Continue after #N” and “Use the design decision from finance-lab-project/repo#N” references. List other prerequisites as public issue URLs in `dependencies`. Use an empty list when there are none. Each prerequisite must resolve to a completed issue.

The builder rechecks the public metadata and both main revisions after reading. Reconcile stale inputs before retrying. Only the routing fields enter the bundle from GitHub Issues. Keep the request's assignments, acceptance examples and commands public. Git and issue requests use no credentials. An unavailable public API stops the build.

Run `python3 tools/preflight_product.py NEW_DIRECTORY` to reproduce both component contexts from the recorded heads and synthetic issue metadata. It tests a missing Git object, retries clean checkouts and compares the complete encoded bundles. The [hosted job](../.github/workflows/agent-kit.yml) also runs synthetic API tests and verifies recovery from missing frontend dependencies using the lockfile. This replay stays reproducible when live revisions move.

### Historical Budget handoff

Version 2 preserves the [two-stage Budget example](examples/context-budget.json) at three immutable public revisions. Replay it with the original intake heads.

```sh
python3 tools/replay_context_example.py
```

The [accepted Context Builder evidence](https://github.com/finance-lab-project/finance-lab/issues/236) and [hosted preflight results](https://github.com/finance-lab-project/finance-lab/issues/237) remain with the original issues. The version 1 handoff and preflight remain supported independently.

Both Codex and Copilot consume the same bundle. The builder verifies the origin and object identity of regular files on its reviewed list. It treats commands as data. The CLI writes the digest, input bytes and elapsed build time to stderr. Keep production data, personal data and provider logs private. Product acceptance requires independent review and CI on the actual PR.
