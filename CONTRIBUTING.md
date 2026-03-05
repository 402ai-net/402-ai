# Contributing

## Development Setup

1. Create virtualenv and install deps:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```
2. Copy `.env.example` to `.env` and fill required values.
3. Run backend + frontend locally.

## Code Standards

- No secrets in git. Keep all credentials in `.env` / `.env.secrets`.
- Add tests for behavioral changes (`pytest tests -v`).
- Keep provider/pricing changes synchronized between `config.yaml` and `pricing.yaml`.
- Update docs (`README.md`, `/doc`, `llms.txt`) when user-visible behavior changes.

## Test Matrix

- Mock-heavy CI tests: `pytest tests -v`
- Optional live paid smoke:
  - `./scripts/test.sh <base_url>`
  - `./scripts/test_topup.sh <base_url>`
  - `./e2e-test-all.sh <base_url>`
  - `./e2e-test-hire.sh <base_url>`

## Pull Requests

- Keep PR scope focused.
- Include a short summary, test evidence, and any migration/deploy notes.
- If you touch billing/payment paths, include explicit regression coverage.
