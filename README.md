# autoresearch-web

A self-improving research loop for **website performance**, modeled on [karpathy/autoresearch](https://github.com/karpathy/autoresearch).

## The idea

Autoresearch gives an AI agent a neural-net training script, a frozen evaluator (validation bits-per-byte), and a git loop: edit code, train for 5 minutes, keep the commit if the number went down, else reset. Repeat overnight.

autoresearch-web is the same loop, retargeted. The thing being optimized is a website's **Lighthouse Performance Score** (0–100, Google's standard composite of LCP / TBT / CLS / SI / FCP). The frozen evaluator is Lighthouse CLI running with a locked mobile + simulated 1.6 Mbps + 4× CPU throttle config. The agent edits source, bundler config, assets, and (optionally) database migrations; the harness measures; the git loop keeps wins.

Polarity is flipped to match autoresearch: the agent optimizes `neg_perf_score = 100 - perf_score`, so **lower is always better**.

## When this fits

You need all of these:
- One thing to measure (a website's page load)
- Experiments finish in < 10 minutes (Lighthouse runs are ~20s each, N=3 runs × a few pages fits easily)
- Many experiments are cheap (git reset costs nothing)
- A frozen evaluator is possible (Lighthouse with pinned throttling)
- A single numerical metric (Performance Score)

This mirrors Karpathy's [preconditions for autoresearch-style loops](https://github.com/karpathy/autoresearch#design-choices).

## Quick start

```bash
# 1. Clone this repo into your site repo (or alongside it).
git clone https://github.com/jatindangi1206/autoresearch-web.git
cd autoresearch-web

# 2. Install harness deps (one-time).
npm install
pip install -r requirements.txt

# 3. Configure for your site.
cp harness.config.toml.example harness.config.toml
$EDITOR harness.config.toml
#   - site_path: path to your site repo
#   - build_cmd / serve_cmd: how to produce + preview a production build
#   - urls: which routes to measure
#   - [database]: optional — Supabase / Postgres integration

# 4. Smoke test end-to-end.
python run_experiment.py > run.log 2>&1
grep "^neg_perf_score:" run.log    # → a number means you're ready

# 5. Point your agent at program.md.
#    Claude Code / Codex / Cursor — any of them work; program.md is the brief.
```

## Files

| File | Edited by | What it does |
|---|---|---|
| `measure.py` | **Frozen** | Runs Lighthouse N times, prints scalar metrics. |
| `run_experiment.py` | **Frozen** | build → start preview → measure → teardown. |
| `lighthouse.config.cjs` | **Frozen** | Locked throttling + form factor. |
| `harness.config.toml` | Human, once at setup | URLs, build/serve commands, DB options. |
| `program.md` | Human, iterated over time | The agent's instruction brief. Rewrite for each new site. |
| `db_introspect.py` | Run on demand | Dumps schema + FK-without-index + slow queries to `db_profile.md`. |
| `results.tsv` | Agent appends | Experiment log (gitignored). |
| `.env` | Human, once | Supabase / Postgres credentials (see `.env.example`). |

## Metric

`neg_perf_score = 100 − lighthouse_performance_score`. Lower is better.

Lighthouse has ~1–2 points of variance even on identical builds. The harness runs `n_runs=3` by default and takes the median. `program.md` instructs the agent to require ≥ 1.0-point improvement to count as a win — smaller moves are noise.

## Database integration

Optional. Two paths:

1. **Supabase MCP (preferred).** Install [`@supabase/mcp-server-supabase`](https://supabase.com/docs/guides/getting-started/mcp) and wire it into your agent frontend. The agent gets `list_tables`, `execute_sql`, `get_advisors` (Supabase's own perf/security warnings) as first-class tools.
2. **`db_introspect.py` fallback.** Set `DATABASE_URL` in `.env`, run `python db_introspect.py`. Produces `db_profile.md` — schema, indexes, foreign keys with no covering index, and (if `pg_stat_statements` is enabled) top 20 slow queries. The agent reads this between experiments.

**Safety rails for autonomous DB work**:
- `harness.config.toml` `[database] prod_project_ref` is a string the harness compares against any DB URL before applying a migration. If it matches, the migration is refused.
- `shadow_project_ref` is where the agent *is* allowed to apply + measure migrations. Leave empty to force all DB suggestions to `status: pending_migration` (a human applies them).
- The service-role key / `DATABASE_URL` live only in `.env` (gitignored). Never logged to `results.tsv`, never echoed in agent output.

## Prior art

- [karpathy/autoresearch](https://github.com/karpathy/autoresearch) — the template this is built from.
- Lighthouse itself uses a pinned simulated-throttling config; this is what lets us treat it as a frozen evaluator across a long iteration run.

## License

MIT (matching autoresearch).
