# Contributing

Thanks for helping. This project indexes people's private documents, so correctness, privacy and clear failure messages matter more than features.

## Setup

1. Follow the [quick start](README.md#quick-start).
2. Install [ripgrep](https://github.com/BurntSushi/ripgrep) (`rg`). The git hooks use it to scan for secrets and leftover debug statements.
3. `make install` also installs the hooks, through `npm ci` in `frontend/`. Don't bypass them with `--no-verify`. They are:
   - **Pre-commit:** ESLint and Prettier on the staged frontend files.
   - **Pre-push:** the secret scan, the debug-statement scan, and then the same checks as CI: `make lint format-check typecheck test build`.

To read the code, start with [docs/architecture.md](docs/architecture.md).

## Making a change

- **Keep each change small and reviewable.** Send one feature or fix per pull request, and split bigger work into steps that can be reverted on their own.
- **Use [Conventional Commits](https://www.conventionalcommits.org/):** `feat(sync): …`, `fix(chat): …`, `docs: …`, `test(auth): …`, `build(hooks): …`. Write the subject as what the change does, not how.
- **Update the docs** in `README.md` or `docs/` when you change behaviour, commands or settings.
- **For a schema change,** follow [docs/migrations.md](docs/migrations.md).
- **For a change to retrieval, chunking or the answer prompt,** run an evaluation before and after ([docs/evaluations.md](docs/evaluations.md)) and put the scores in the pull request. Prompt changes need real model runs: unit tests can't show whether a model follows a rule.

## Tests

Before pushing, run `make lint format-check typecheck test build`. The pre-push hook runs the same checks.

What we expect from tests:

- **Cover the failure paths, not only the happy path.** For example: Google or OpenAI outages, rate limits, revoked access, malformed responses, partial syncs, and refused destructive actions.
- **Prefer stable tests of behaviour that matters** over many small tests of internals. Don't add flaky tests, or tests that call real Google or OpenAI APIs.
- **For a bug fix, add a test that fails without the fix.**
- **Database tests need the test database:** `make db-up`, then `make migrate-test`. Locally they're skipped when it isn't reachable. In CI they fail.

## Privacy and security rules

These are hard rules. Reviews will block on them.

- **Never print secrets.** Keys, tokens, passwords, OAuth codes and cookies must never appear in logs, error messages, test output, commits or docs. Use placeholders like `change-me`.
- **Never log Doc titles or Doc text.** Log ids, counts, timings and safe reason codes. Use the stored failure reasons for user-facing messages, not exception text.
- **Don't commit private data.** `.env`, `personal_docs/` and everything under `backend/evals/` except `sample.jsonl` are gitignored. Keep it that way. Examples and screenshots must use made-up content.
- **Keep Google access read-only.** Don't add scopes or Drive writes without discussing it first in an issue.
- **Use the ORM or bound parameters for SQL.** Never build queries with string formatting.
- **Leave no debug statements.** Remove `print(` in backend code, and `console.*` and `debugger` in frontend code. The pre-push hook rejects them.

## Reporting problems

- **Bugs:** open an issue with steps to reproduce, the expected and actual behaviour, and the relevant log lines. Logs shouldn't contain private text; check before pasting anyway.
- **Security problems** (token exposure, access to another user's data, injection): don't open a public issue. Contact the maintainer privately through their GitHub profile.
