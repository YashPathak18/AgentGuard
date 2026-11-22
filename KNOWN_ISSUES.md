# Known Issues & Workarounds — AgentGuard AI

Last updated: 2026-11-22

This document tracks known runtime limitations and verified workarounds.

---

### KI-001: Windows App Control Blocks Unsigned Cython Binaries

- **Symptom:** `ImportError: DLL load failed while importing ...: An Application Control policy has blocked this file` when importing `sqlalchemy.cimmutabledict` or other `.pyd` extensions in `.venv`.
- **Root Cause:** Windows Application Control policy forbids loading dynamically loaded native libraries (.pyd) without an enterprise catalog certificate in user profile directories.
- **Workaround:**
  1. For SQLAlchemy: Rename all `*.pyd` files in `.venv/Lib/site-packages/sqlalchemy/` to `*.pyd.disabled`. SQLAlchemy transparently falls back to pure Python without loss of functionality.
  2. For asyncpg: Unblock the files using PowerShell `Get-ChildItem -Recurse .\.venv\Lib\site-packages\asyncpg -Filter "*.pyd" | ForEach-Object { Unblock-File $_.FullName }` if downloaded or synchronized with alternate data streams.
- **Status:** Handled and documented in ADR-001.

---

### KI-002: PostgreSQL Direct Daemon vs pg_ctl Recovery Wait

- **Symptom:** Client connections (e.g. `asyncpg.connect()` or `psql`) hang or time out immediately after starting `postgres.exe -D ./pgdata` in the background after an unclean shutdown.
- **Root Cause:** Direct invocation of `postgres.exe` opens the listening port while database recovery (WAL replay) is still underway. Incoming TCP connections are accepted but stalled until checkpoint and recovery complete.
- **Workaround:** Always use `pg_ctl start -D ./pgdata -w -t 60`. The `-w` flag blocks until PostgreSQL writes the log message `database system is ready to accept connections`.
- **Status:** Handled and documented in ADR-006.

---

### KI-003: Next.js Windows Readlink Symlink Lock

- **Symptom:** `[Error: EINVAL: invalid argument, readlink '...\.next\diagnostics\framework.json']` when running `npm run build` after an earlier compilation.
- **Root Cause:** On Windows filesystems without developer mode enabled, Next.js incremental diagnostic symlinks can trigger `EINVAL` during readlink.
- **Workaround:** Clean the `.next` directory before production builds (`shutil.rmtree(".next", ignore_errors=True)`). Handled automatically in `tasks.py package` and `verify_all.py`.
- **Status:** Resolved in verification suite.
