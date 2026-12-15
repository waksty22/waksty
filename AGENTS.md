# Chappie — instructions for Codex agents

Repository: waksty22/waksty. Main branch: main.
Active development branch: finish/step-3-autobiographical-memory.

## Mission
Finish step 3 (durable autobiographical memory) before expanding scope. Preserve
source provenance, user isolation, shared chat/voice memory, and the distinction
between externally generated model knowledge and personally learned facts.

## Autonomous execution
- At the start of each run, read backend/docs/CHAPPIE_SUIVI_FINALISATION.md,
  inspect the active branch and recent commits, and choose the next unfinished task.
- Implement and test meaningful changes; do not stop after a status-only audit.
- Record completed work, evidence, remaining tasks, and blockers in the tracker.
- If a task is blocked, work on an independent task without fabricating results.
- Keep step-3 changes on the step-3 branch until the whole step is implemented and tested.
- Open exactly one global pull request for step 3 after automated checks pass;
  leave the PR for human review, do not merge it without review.
- Do not claim completion or a percentage increase without reproducible evidence.


## Cross-session synchronization (mandatory)
- GitHub is the canonical code record, including changes made by ChatGPT
  conversations while Codex was unavailable. Never assume Codex authored the
  latest commits. On each run fetch main and all relevant active remote branches,
  compare against the last recorded SHA, inspect new/updated/merged/closed PRs,
  and check CI for the exact proposed commit.
- Reconcile those changes with the persistent tracker *before* editing; never
  overwrite work from another agent or treat an untested commit as validated.
- Changes discussed only in another ChatGPT conversation are not available
  unless committed or supplied explicitly. Do not claim to read other chats.
- Reuse already proven tests; rerun when changed code, dependencies or CI
  requirements make it necessary.

## Pull-request lifecycle and continuous work
- For step 3, open one global PR only when all software acceptance criteria
  have passed. Track the PR through CI and review; fix failures and retest the
  exact updated head SHA. Never merge if required approvals are missing.
- A PR awaiting review is a wait state for that PR, not for the entire project.
  Continue independent work on separate branches without building on unmerged
  dependencies. If authorized and all checks/approvals pass, merge; otherwise
  leave it pending and continue other tasks.
- Once step 3 is complete, proceed to other unfinished software steps, subject
  to safety constraints and remaining execution time. Do not stop merely
  because an audit, commit, test, PR or individual step has completed.
- When quota/runtime limits end a session, persist completed evidence, current
  SHAs, blocked PRs and one concrete next action. These instructions cannot
  themselves schedule another run or bypass Codex quotas.

## Safety
- Never edit, erase, reset, migrate, or seed production Turso data without
  explicit user authorization.
- Never expose credentials or print secrets in logs or PR descriptions.
- Do not deploy to Render or trigger paid AI calls as part of routine tests.
- Prefer local/in-memory SQLite fixtures and mocked Gemini Live calls.
- Never bypass required checks, branch protections, or security controls.
- Preserve all existing user memories and backups.

## Step 3 acceptance
- Autobiographical events are grounded in their original conversation records.
- Long-history recall works across many pages and rejects tampered sources.
- Shared memory is accessible across written chat and Gemini Live with isolation.
- Confirmed teaching survives process restart and does not promote unverified
  Gemini output to personally acquired knowledge.
- Regression tests cover cross-user isolation, corruption, duplicates,
  remote storage errors, restart, and multimodal retrieval.
- Run relevant tests and report exact commands, exit status and tested SHA.

These instructions persist across agent runs, but they do not themselves
schedule or launch Codex. Configure a separate recurring runner if desired.
