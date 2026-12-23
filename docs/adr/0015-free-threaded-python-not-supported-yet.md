# ADR-0015: Free-threaded Python (3.14t) is not supported yet

- **Status**: accepted
- **Date**: 2026-12-06
- **Decided in**: [#1131](https://github.com/msqd/harp/issues/1131)
- **Note**: orjson is no longer a dependency ([#1849](https://github.com/msqd/harp/issues/1849), [#1895](https://github.com/msqd/harp/issues/1895)); the orjson findings below are historical.

HARP does not support the free-threaded build (`python3.14t`) in 0.14. Three runtime dependencies
block it, none of which HARP controls. We revisit when they are resolved; the table below is the
re-run checklist.

## Survey

Done on `uv.lock` at `6254e8a6` (SQLAlchemy 2.0.58, pydantic-core 2.50.5, aiohttp 3.14.5, uvloop 0.22.1,
asyncpg 0.32.0). Wheel data comes from the PyPI JSON `urls` of each locked version: `cp314t` wheels for
linux x86_64, linux aarch64 and macOS were all present or all absent for every package. The GIL column
is `sys._is_gil_enabled()` after `import <module>` on `python3.14t` (3.14.6) with the lock installed,
each module in its own process.

Runtime dependencies without a `cp314t` wheel (the other compiled runtime packages ship one on the three
platforms and keep the GIL off: aiohttp, frozenlist, multidict, propcache, yarl, markupsafe, msgpack,
pydantic-core, pyyaml, uvloop and SQLAlchemy, whose compiled wheels were measured with the GIL off, except that importing SQLAlchemy loads greenlet 3.2.4 and enables it; asyncpg is a `postgresql` extra and cffi an `argon2` extra, both with `cp314t` wheels):

| Package | Locked | Latest | `cp314t` wheel | Source build | GIL after import |
|---|---|---|---|---|---|
| orjson | 3.11.9 | 3.13.0 | no | needs Rust (`cargo`); not tried, none on the test machine | not measured |
| pyheck | 0.1.5 | 0.1.5 | no | needs Rust (maturin); fails without `cargo` | not measured |
| http-router | 10.1.0 | 10.1.0 | no | works (gcc) | **enabled** (`http_router.router` does not declare GIL safety) |
| greenlet | 3.2.4 | 3.5.6 | no (latest: yes, 3 platforms) | works | **enabled** at 3.2.4, disabled at 3.5.6 |
| svix-ksuid | 0.6.2 | 0.7.0 (pure wheel) | no | works | disabled |
| python-baseconv | 1.2.2 | 1.2.2 | no (sdist only, pure Python) | works | n/a |

Dev and extra only: asgi-tools 1.4.0 (no wheel, builds, GIL enabled via http-router), psycopg2-binary
2.9.11 (no wheel, latest neither; build needs `pg_config`), sentry-sdk (GIL enabled through greenlet
3.2.4 when imported). `asyncpg` 0.32.0 (extra `postgresql`), `cffi` and `argon2-cffi-bindings` (extra `argon2`) ship `cp314t` wheels.

`uv sync --python 3.14t --all-extras --frozen` fails on pyheck and, without the Rust toolchain, would
on orjson. With pyheck, orjson and psycopg2-binary excluded, everything else installs. `import harp`
cannot succeed without orjson and pyheck, so **the test suite was not run under 3.14t**.

## Decision

Not supported in 0.14; no 3.14t job in CI, no free-threaded Docker image (the official `python` image
publishes no `3.14t` tag, so it would also mean building the interpreter).

The blockers, in order of cost:

1. **orjson and pyheck**: Rust extensions without a `cp314t` wheel, so every install builds from
   source and needs a Rust toolchain. Nothing to do but wait, or replace them (`json`, a small
   case-conversion helper in place of pyheck).
2. **http-router**: re-enables the GIL on import, so free threading would silently be off. Needs an
   upstream release that declares GIL safety, or a replacement of the routing dependency.
3. **greenlet**: fixed by bumping to 3.5.6 (SQLAlchemy asyncio needs it). The dependency constraints already allow it.
4. svix-ksuid and python-baseconv are harmless (source builds work, GIL stays off).

Follow-ups: [#1849](https://github.com/msqd/harp/issues/1849) (orjson and pyheck wheels),
[#1850](https://github.com/msqd/harp/issues/1850) (http-router GIL),
[#1851](https://github.com/msqd/harp/issues/1851) (greenlet bump),
[#1852](https://github.com/msqd/harp/issues/1852) (re-survey).

Even with these gone, running on 3.14t is only useful once HARP's own shared state is reviewed for
thread safety; today the proxy relies on a single event loop and does not need it.

## Revisit when

`orjson` and `pyheck` publish `cp314t` wheels (or are dropped) and `http-router` stops enabling the GIL.
Re-check with, for each package of `uv.lock`, the `cp314t` filenames in `https://pypi.org/pypi/<name>/<version>/json`,
then `uv sync --python 3.14t --frozen` and `python -X gil=0 -c "import harp"`.
