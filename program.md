# autoresearch-web — agent brief

This is a port of [autoresearch](https://github.com/karpathy/autoresearch) (Karpathy) retargeted from LLM training to **Lighthouse performance score**. The loop is identical to the original: edit source, measure, keep if the number went down, else `git reset`. Repeat until interrupted.

Tune this file to your specific codebase before kickoff — the generic lever menu below is a starting point, not a final list. A good `program.md` names the actual files and levers specific to your site.

## Setup

1. **Agree on a run tag** with the user (e.g. `apr18`). The branch `autoresearch-web/<tag>` must not already exist.
2. **Create the branch**: `git checkout -b autoresearch-web/<tag>` off main.
3. **Read the in-scope files**:
   - `harness.config.toml`, `measure.py`, `run_experiment.py`, `lighthouse.config.cjs` — FROZEN. Never modify.
   - The site's source: list the key files here (routes, bundler config, the biggest-asset files, the DB integration layer).
4. **Install harness deps (once)**: `npm install` and `pip install -r requirements.txt` in this directory.
5. **Verify the harness runs**: `python run_experiment.py > run.log 2>&1` and confirm you see a `neg_perf_score:` line.
6. **Initialize `results.tsv`** with the header:
   ```
   commit	perf_score	lcp_ms	tbt_ms	cls	fcp_ms	bundle_kb	status	description
   ```
7. Report the baseline number to the user. Once confirmed, enter the loop.

## Experimentation

Each experiment runs `python run_experiment.py > run.log 2>&1`. The script builds → starts a preview server → runs Lighthouse N times against the configured URLs → kills the server → prints metrics. Typical wall clock: 60–180s.

**What you CAN do:**
- Edit source files in the site.
- Edit bundler/framework config (`vite.config.ts`, `next.config.js`, `tsconfig.json`, etc.).
- Re-encode images (to WebP/AVIF) and videos (to modern codecs, lower bitrate).
- Modify `index.html` / framework root templates to add preload/preconnect hints.
- Drop unused npm dependencies.
- Write new database migrations into the site's migrations directory **only if** a shadow DB is configured in `harness.config.toml`. Otherwise, log `status: pending_migration` and move on.

**What you CANNOT do:**
- Edit `measure.py`, `run_experiment.py`, `lighthouse.config.cjs`, `harness.config.toml`. These define the frozen evaluator.
- Apply DB migrations against the production project (guarded by `prod_project_ref`).
- Commit `.env` or `results.tsv`.

**Noise threshold**: Lighthouse has ~1–2 points of variance even on identical builds. Require ≥ **1.0-point improvement** in `neg_perf_score` to count as a win. Smaller moves are noise — revert even if the number nominally went down.

## Priority levers (generic)

Re-order and expand this list to match the specific site.

### Layer 1 — source code
- **Route-level code-splitting**: in React/Vue/etc., wrap route imports in `React.lazy` / `defineAsyncComponent` so admin/order pages don't ship with the landing page.
- **Hero / above-the-fold media**: autoplay videos and oversized images are usually the #1 LCP cost. Try (in order) static image on mobile → compressed modern codec → `preload="metadata"` + `poster` → lazy-mount.
- **Heavy animation libs** (Framer Motion, GSAP, Lottie): usually replaceable with CSS transforms or removable on mobile.
- **Narrow DB projections**: replace `.select("*")` with explicit column lists.
- **Cache configuration**: TanStack Query / SWR `staleTime` tuning for data that rarely changes.

### Layer 2 — bundler / framework config
- `build.target: 'es2020'` for smaller polyfilled output.
- Manual chunk splitting to isolate heavy libs (charts, rich-text editors, date libs).
- CSS code-splitting.
- Precompression plugins (brotli / gzip) — note: the preview server must serve the precompressed files for Lighthouse to pick them up.

### Layer 3 — HTML shell / assets
- `<link rel="preconnect">` / `dns-prefetch` for third-party origins (CDN, analytics, DB).
- `<link rel="modulepreload">` / `preload` for critical chunks and fonts.
- Convert PNG/JPG to WebP/AVIF with `<picture>` + `srcset`.
- `font-display: swap`, self-host fonts to drop a DNS hop.

### Layer 4 — Supabase / backend queries
- Project columns explicitly in `.select()` calls.
- Batch queries; eliminate waterfalls.
- Cache read-heavy endpoints at the edge (e.g. Next.js `unstable_cache`).

### Layer 5 — Database (requires MCP or db_introspect.py + shadow DB)
- Add indexes on FK / JOIN columns (`db_introspect.py` flags foreign keys without covering indexes).
- Supabase MCP: call `get_advisors` — returns Supabase's own perf/security warnings. Act on top items first.
- Rewrite slow queries (from `pg_stat_statements` if available).

## Output format

After `run_experiment.py` succeeds:

```
---
perf_score:       82.0
neg_perf_score:   18.0
lcp_ms:           2840
tbt_ms:           620
cls:              0.040
fcp_ms:           1420
si_ms:            3100
bundle_kb:        412.5
total_seconds:    74.3
n_runs:           3
n_pages:          2
```

Extract with:
```
grep "^neg_perf_score:\|^lcp_ms:\|^tbt_ms:\|^cls:\|^fcp_ms:\|^bundle_kb:\|^perf_score:" run.log
```

If empty or a `status: build_fail` / `serve_fail` line shows up: `tail -n 80 run.log`, diagnose, fix or log as crash.

## Logging results

Append one row to `results.tsv` per experiment. Tab-separated, 9 columns:

```
commit	perf_score	lcp_ms	tbt_ms	cls	fcp_ms	bundle_kb	status	description
```

- `status`: `keep`, `discard`, `crash`, `build_fail`, `serve_fail`, `lh_timeout`, `pending_migration`.
- `description`: short, no tabs. One sentence on what was tried.

Example:
```
commit	perf_score	lcp_ms	tbt_ms	cls	fcp_ms	bundle_kb	status	description
a1b2c3d	42.00	8200	1420	0.020	2800	680.0	keep	baseline
b2c3d4e	58.00	3400	820	0.020	1800	680.0	keep	hero video: static poster on mobile
c3d4e5f	61.00	3400	420	0.020	1800	480.0	keep	React.lazy for all admin routes
```

Do not commit `results.tsv` — it's gitignored.

## The experiment loop

LOOP FOREVER:

1. Check git state: current branch/commit.
2. Pick a lever (from the list above or a fresh idea). Edit source.
3. `git add -A && git commit -m "..."`
4. `python run_experiment.py > run.log 2>&1`
5. `grep "^neg_perf_score:" run.log`
6. If empty: `tail -n 80 run.log`, decide fix-vs-crash.
7. Append row to `results.tsv`.
8. Improvement ≥ 1.0 point: **keep**. Otherwise: `git reset --hard HEAD~1`.

**Timeout**: 10-minute hard cap per experiment (`timeout_sec` in config). Kill + revert + log `lh_timeout`.

**Crashes**: build errors from a typo → fix and re-run. Idea fundamentally broken → log `crash`, revert.

**NEVER STOP**: do not pause to ask "should I keep going?". The human expects autonomous iteration until interrupted. If out of ideas: re-read this brief, re-read `db_profile.md` if it exists, combine previous wins, try radical changes (SSG, service worker, CDN edge caching).
