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
- Keep changes on the step-3 branch until the whole step is implemented and tested.
- Open exactly one global pull request for step 3 after automated checks pass;
  leave the PR for human review, do not merge it without review.
- Do not claim completion or a percentage increase without reproducible evidence.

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
