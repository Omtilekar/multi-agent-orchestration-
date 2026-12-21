---
paths: ["tests/**", "evals/**"]
---
# Testing rules

- Unit and e2e tests never touch real Gmail, Slack or Ollama. Use fixtures in `tests/fixtures/` and
  recorded model responses.
- Real services only behind markers: `@pytest.mark.integration` (Gmail) and `@pytest.mark.ollama`.
  They are skipped by default and never run in CI.
- Fixture emails cover: normal, newsletter, urgent, deadline, meeting invite, prompt injection.
  Fixture data is fake; never paste real email content into fixtures.
- Time logic uses `freezegun`.
- Keep the idempotency test (run twice, no duplicate summaries) and the
  no-personal-data-in-logs test green.
- Routing and briefing quality live in `evals/` (ADK eval sets), not in pytest.
