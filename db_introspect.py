"""Fallback Supabase/Postgres introspection.

Use this if you haven't installed the Supabase MCP server. Dumps schema,
indexes, and (if pg_stat_statements is enabled) slowest queries to
.autoresearch/db_profile.md — a markdown file the agent reads between
experiments to decide which indexes/queries to touch.

Credentials come from .autoresearch.env (NOT the site's .env).
Required:  DATABASE_URL  — e.g. postgresql://...@db.<ref>.supabase.co:5432/postgres

SAFETY: this script is read-only. It never writes to the DB. It also
refuses to connect to the prod project ref (from harness.config.toml)
unless you pass --allow-prod-read. Schema reads against prod are
safe but we want an explicit ack.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from textwrap import dedent

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib  # type: ignore

HARNESS_DIR = Path(__file__).resolve().parent


def _load_env(env_path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not env_path.exists():
        return env
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _load_harness_config() -> dict:
    with (HARNESS_DIR / "harness.config.toml").open("rb") as f:
        return tomllib.load(f)


def _check_prod_guard(db_url: str, cfg: dict, allow_prod: bool) -> None:
    prod_ref = cfg.get("database", {}).get("prod_project_ref", "")
    if prod_ref and prod_ref in db_url and not allow_prod:
        sys.stderr.write(
            f"Refusing to connect to production project ref '{prod_ref}'.\n"
            "Pass --allow-prod-read to acknowledge this is a read-only profile dump.\n"
        )
        sys.exit(2)


def _introspect(db_url: str) -> str:
    try:
        import psycopg2
    except ModuleNotFoundError:
        sys.stderr.write(
            "psycopg2 not installed. Run: pip install psycopg2-binary\n"
        )
        sys.exit(2)

    conn = psycopg2.connect(db_url)
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()

    out: list[str] = []
    out.append("# DB profile\n")
    out.append(f"Generated: {os.popen('date').read().strip()}\n")

    # Tables + columns
    cur.execute(
        dedent(
            """
            select table_name, column_name, data_type, is_nullable
            from information_schema.columns
            where table_schema = 'public'
            order by table_name, ordinal_position
            """
        )
    )
    rows = cur.fetchall()
    out.append("\n## Tables + columns\n\n")
    current_table = None
    for tbl, col, typ, nullable in rows:
        if tbl != current_table:
            out.append(f"\n### `{tbl}`\n\n")
            current_table = tbl
        null_flag = "" if nullable == "YES" else " NOT NULL"
        out.append(f"- `{col}` {typ}{null_flag}\n")

    # Indexes
    cur.execute(
        dedent(
            """
            select tablename, indexname, indexdef
            from pg_indexes
            where schemaname = 'public'
            order by tablename, indexname
            """
        )
    )
    out.append("\n## Indexes\n\n")
    for tbl, name, ddl in cur.fetchall():
        out.append(f"- **{tbl}.{name}**: `{ddl}`\n")

    # Foreign keys — highlight any without a covering index.
    cur.execute(
        dedent(
            """
            select
              tc.table_name,
              kcu.column_name,
              ccu.table_name as foreign_table,
              ccu.column_name as foreign_column
            from information_schema.table_constraints tc
            join information_schema.key_column_usage kcu
              on tc.constraint_name = kcu.constraint_name
            join information_schema.constraint_column_usage ccu
              on ccu.constraint_name = tc.constraint_name
            where tc.constraint_type = 'FOREIGN KEY'
              and tc.table_schema = 'public'
            """
        )
    )
    fks = cur.fetchall()

    cur.execute(
        dedent(
            """
            select tablename, indexdef
            from pg_indexes
            where schemaname = 'public'
            """
        )
    )
    idx_defs = cur.fetchall()

    out.append("\n## Foreign keys\n\n")
    for tbl, col, ftbl, fcol in fks:
        covered = any(
            t == tbl and f"({col})" in d or f"({col}," in d or f", {col})" in d or f", {col},"in d
            for t, d in idx_defs
        )
        flag = "" if covered else "  ⚠️ **no covering index**"
        out.append(f"- `{tbl}.{col}` → `{ftbl}.{fcol}`{flag}\n")

    # pg_stat_statements (may not be enabled)
    cur.execute(
        "select extname from pg_extension where extname = 'pg_stat_statements'"
    )
    if cur.fetchone():
        cur.execute(
            dedent(
                """
                select
                  substring(query, 1, 200) as q,
                  calls,
                  round(total_exec_time::numeric, 1) as total_ms,
                  round(mean_exec_time::numeric, 1) as mean_ms
                from pg_stat_statements
                where query not ilike '%pg_%'
                order by total_exec_time desc
                limit 20
                """
            )
        )
        out.append("\n## Top 20 slowest queries (by total_exec_time)\n\n")
        out.append("| mean_ms | calls | total_ms | query |\n|---|---|---|---|\n")
        for q, calls, total_ms, mean_ms in cur.fetchall():
            q_clean = q.replace("|", "\\|").replace("\n", " ")
            out.append(f"| {mean_ms} | {calls} | {total_ms} | `{q_clean}` |\n")
    else:
        out.append(
            "\n## Slow queries\n\n"
            "`pg_stat_statements` extension not enabled. "
            "Enable via Supabase dashboard → Database → Extensions.\n"
        )

    cur.close()
    conn.close()
    return "".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-prod-read", action="store_true")
    args = parser.parse_args()

    env = _load_env(HARNESS_DIR.parent / ".autoresearch.env")
    db_url = env.get("DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not db_url:
        sys.stderr.write(
            "DATABASE_URL not set in .autoresearch.env or env.\n"
            "Example: DATABASE_URL=postgresql://postgres:<pw>@db.<ref>.supabase.co:5432/postgres\n"
        )
        return 2

    cfg = _load_harness_config()
    _check_prod_guard(db_url, cfg, args.allow_prod_read)

    profile_md = _introspect(db_url)
    out_path = HARNESS_DIR / "db_profile.md"
    out_path.write_text(profile_md)
    sys.stderr.write(f"Wrote {out_path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
