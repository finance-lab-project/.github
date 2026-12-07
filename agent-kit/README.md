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

The Context Builder reads a coordinator-authored version 2 request and emits a JSON bundle for one stage. The target selects one of the initial sprint routes for Budget UI, Budget API, handbook, monitoring or governance. Frontend work starts with design. The other routes start with implementation. Review and QA follow. Stage ownership must be present in the request. Only the coordinator records a transition on the issue. Generating a bundle is read-only.

The builder fetches each required revision directly from its canonical public GitHub repository into an isolated temporary object store. Each fetch uses HTTPS without inherited credentials, aliases, or alternate local Git objects. Python 3.11+, Git and network access are required. [The two-stage Budget example](examples/context-budget.json) records three immutable public revisions.

```sh
python3 -m pip install -r tools/context-requirements.txt
python3 tools/build_context.py agent-kit/examples/context-budget.json design > design.json
python3 tools/build_context.py agent-kit/examples/context-budget.json implement > implementation.json
```

The [request schema](context-request.schema.json) records the canonical issue, handoff, stage owners, target, immutable revisions, acceptance examples and verification commands. Commands and issue text are data. The builder reads regular tracked Git blobs selected by its reviewed file list and verifies object identity and allowed public origins. It checks the live target main before and after collection. A moved base requires reconciling the issue and updating its request. Retry the same request and stage to reproduce the same output. The digest, input bytes and elapsed build time go to stderr. The existing version 1 handoff and preflight remain supported independently.

Both Codex and Copilot consume the same bundle. Supply only coordinator-reviewed public acceptance text in the request. Keep production, personal data and provider logs in their respective private systems. The real two-stage rehearsal compares design and implement outputs at the archived issue revisions. Product acceptance is recorded by independent review and CI on the actual product PR.
