# 0003. SQLite behind a repository layer

- Status: Accepted
- Date: 2026-12-21

## Context
We need a task board, job queue, audit log, briefing history and vector memory with one-click setup.

## Decision
Use SQLite (with sqlite-vec for embeddings) for everything, accessed only through repositories in
`harness.storage`. No Redis or Celery.

## Consequences
- Zero-install storage; easy backups (copy `data/`).
- A swap to another store stays possible because nothing else writes SQL.
