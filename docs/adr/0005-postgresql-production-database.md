# ADR-0005: PostgreSQL is the production database; MySQL and MariaDB are removed

- **Status**: accepted, implemented in 0.14 (MySQL and MariaDB removed, [#1684](https://github.com/msqd/harp/issues/1684))
- **Date**: 2026-10-19
- **Decided in**: [#1383](https://github.com/msqd/harp/issues/1383)

PostgreSQL is the only database supported in production. SQLite is for development. MySQL and MariaDB were
deprecated in 0.12 (a one-line warning at boot, no production support), unsupported in 0.13, and removed in
0.14: a MySQL or MariaDB `storage.url` is refused at startup, naming PostgreSQL.

## What was actually being decided

The docs presented SQLite, PostgreSQL and MySQL/MariaDB side by side, as equals. They are not. PostgreSQL
is the database we benchmark and run. SQLite is convenient for development. MySQL and MariaDB cost a CI
job, dialect-specific code (text search, migrations) and support effort, for no production commitment on
our side.

## Rejected

- **Remove MySQL and MariaDB at once.** Breaks existing deployments in a minor release. Deprecating
  first (0.12, then unsupported in 0.13) gave operators releases to move.
- **Keep all three as equals.** Promises behaviour and performance we do not measure.
- **Document it without a boot warning.** Operators do not re-read the storage page; the log line is
  where they see it.

## Consequences

- Benchmarks and behaviour guarantees target PostgreSQL.
- MySQL and MariaDB are removed in 0.14: a MySQL or MariaDB `storage.url` is refused at startup, naming
  PostgreSQL.
- The boot warning never printed the URL: it may carry a password. The refusal does not echo it either.
