# CLAUDE.md

Guidance for Claude Code (claude.ai/code) in this repository.

## Project Overview

HARP is an open-source API Runtime Proxy toolkit built with Python to improve reliability,
performance, security, and observability of APIs. It runs in your infrastructure, close to
your applications.

## Core Philosophy

**TEST-DRIVEN DEVELOPMENT IS NON-NEGOTIABLE.** Every single line of production code must be
written in response to a failing test. No exceptions.

Behavior-driven tests, functional programming principles, small incremental changes that
keep a working state. Clear, simple code over clever code; consistent naming and structure.
Use real schemas/types in tests, never redefine them. Keep functions small, single
responsibility; prefer flat, readable code over clever abstractions.

## Technology Stack

- **Backend**: Python 3.13, 3.14 and 3.15, all tested in CI (required `>=3.13,<3.16`; `.python-version` pins 3.13 for local use and CI jobs without a matrix; matrix jobs set `UV_PYTHON`)
- **Frontend**: React 18 with TypeScript, built with Vite
- **Package Management**:
    - Backend: UV (migrating from Poetry)
    - Frontend: pnpm (ALWAYS use pnpm, never npm)
- **Database Support**: PostgreSQL (production), SQLite (development). MySQL and MariaDB are
  removed (ADR-0005, #1684): write no code or tests for them.
- **Testing**: pytest (backend), Vitest/Playwright (frontend)

## Development Workflow

We keep a changelog as towncrier fragments, one file per PR in `changelog.d/`, so PRs never
conflict. When making changes, new features, bug fixes, or refactors, add
`changelog.d/<issue>.<added|changed|fixed|security|removed|important|tooling>.rst` (or
`+<slug>.<type>.rst` with no issue) holding a one-line entry. Never edit
`docs/changelogs/unreleased.rst`: it is generated at docs build. Preview with
`uv run towncrier build --draft --version 0.11.0`.

### TDD Process

Red-Green-Refactor, strictly, for every feature, bug fix and change:

1. **Red**: write a failing test for the desired behavior. NO PRODUCTION CODE before it.
2. **Green**: write the MINIMUM code to make it pass.
3. **Refactor**: assess improvements; refactor only with clear value.

Violations: production code without a failing test; several tests before the first passes;
more production code than the current test needs; skipping the refactor assessment; adding
functionality "while you're there" without a test.

Always stop and ask the user before any refactoring, and suggest they commit first.
Refactoring means no behavior change, tests pass unmodified, lint and type checks pass,
committed separately from feature changes. Abstract on shared meaning, not shared shape:
DRY is about knowledge, not code. Details: `docs/contribute/workflow.rst`.

### Commits and pull requests

- Conventional commits (`feat:`, `fix:`, `refactor:`, `test:`); each commit a complete,
  working change, tests included with the feature.
- PRs: all tests, lint and quality checks pass; small, focused on one feature or fix;
  describe the behavior change, not the implementation. Use the GitHub CLI.
- Always run `make format` before committing.

## Essential Development Commands

Uses pytest with testcontainers for database tests.

```bash
uv run pytest tests/features/test_http_proxy.py::TestAsgiProxyWithoutEndpoints::test_asgi_proxy_get_no_endpoint
```

Local test runs share one machine with every other session and engineer, and each run starts its
own database containers. Running too many at once has OOM-killed sessions. So:

- Set `TEST_DATABASE_DIALECTS=sqlite,postgresql`: CI runs the full matrix.
- Run the tests your change touches, not the whole suite, with at most `-n 2` xdist workers.
- Before a database-backed run, check available memory (`free -h`); below 3 GiB, wait for other
  runs to finish.

Migrations (`harp-proxy db:migrate`, `db:create-migration`, `db:reset`) and frontend commands
(`pnpm test:unit`, `pnpm test:browser`, `pnpm ui:serve`): `docs/contribute/workflow.rst`.

## Architecture

- `/harp/` - Core framework (ASGI kernel, controllers, models, services)
- `/harp_apps/` - Plugin applications, each independent, one directory each (`proxy/`,
  `http_server/`, `http_client/`, `http_cache/`, `storage/`, `rules/`, `dashboard/`...), documented
  in `docs/apps/`. The dashboard's React frontend is in `harp_apps/dashboard/frontend/`, its
  build artifacts in `harp_apps/dashboard/web/`
- `/tests/` - Test suites
- `/docs/` - Sphinx documentation

Dependency injection with `rodi`; async first (all database operations and HTTP handling);
event-driven. Use `StorageTestFixtureMixin` and `@parametrize_with_database_urls` for
storage tests. Check existing patterns in similar components first; factor out common logic
after writing tests.

## Important Notes

- Development servers (Python, Vite, Storybook) are always running in the background. Never
  start them manually
- Default branch is `main`; pull requests target it. Version lines and backports: `docs/contribute/branching.rst`
- Code style is Ruff.
- Release: `docs/contribute/release/python.rst`, `docs/contribute/release/changelog.rst`,
  `docs/contribute/release/chores.rst`.
- no commit unless explicitely asked
- Always run "uv run ruff check --fix harp harp_apps tests" before considering anything done.

Build artifacts: .venv, **/__pycache__, docs/_tags, docs/changelogs/_unreleased_toctree.inc

## Experiments

- **Backport-only patch gate** (trial since the 0.13.1 patch): a patch sprint whose issues are all backports of PRs
  already merged on `main` skips the full kickoff for one gate: (1) the target version line's latest CI run and
  dependency audits, a red one named in the GO question; (2) each item against `docs/contribute/branching.rst`
  (stable: bugs and security; oldstable: security only), an item outside it leaving the sprint; (3) one GO question
  carrying both, answered by the user. The definition of ready and the usual sprint gate rules still hold. A fix under
  a private advisory is out of scope: it follows `branching-security-fixes`. Signal per patch: questions before the
  GO, blockers after it.
