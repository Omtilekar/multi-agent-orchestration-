---
name: plan-feature
description: Plan a feature before any code. Interviews Om, reads the relevant code, and writes docs/plans/<name>.md, then stops for approval. Use when a change touches more than two files, adds an agent or connector, or Om asks for a plan.
argument-hint: "[feature-name]"
---

Plan: $ARGUMENTS

1. Read `progress.md`, `docs/architecture.md` and the code the feature touches. Use the Explore
   subagent for wide searches so this context stays clean.
2. Ask Om up to 5 short questions about goals, edge cases and constraints. Wait for answers.
3. Write `docs/plans/<feature-name>.md`:
   - Goal (2-3 sentences) and what is out of scope
   - Design: modules touched, new Pydantic schemas, data flow; say where data stays local
   - Steps, each small enough to be one numbered task
   - Tests: which fixtures, which markers
   - Risks and open questions
4. If the plan makes a lasting decision, propose an ADR (`/new-adr`).
5. Stop. No code until Om approves the plan.
