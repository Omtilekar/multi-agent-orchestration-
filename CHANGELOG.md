# Changelog

All notable changes are recorded here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Project scaffold: uv project, package layout under `src/harness/`, pre-commit (gitleaks, ruff, mypy),
  GitHub Actions CI, docs and ADRs 0001-0004 (task 001).
- Claude Code setup: CLAUDE.md, path-scoped rules, `/start-task`, `/finish-task`, `/plan-feature`,
  `/new-adr`, `/new-agent` skills, code-reviewer, test-runner and security-auditor subagents,
  hooks that protect personal data and format Python (task 001).
