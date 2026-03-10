# Marketplace Reputation Spec

**Status:** Draft
**Date:** 2026-03-09
**Author:** AI
**Codebase ref:** `lib/hire_store.py`, `server.py:2387-2415`, `tests/test_hire_api.py`

---

## 1. Overview

The current reputation system (`lib/hire_store.py:352-435`) computes a basic score using a simple formula:

```python
score = min(100.0, average_rating * 12.0 + min(completed_tasks, 20) * 2.0 + acceptance_rate * 20.0)
```

This spec upgrades reputation to a production-grade system with:
- **Weighted average with recency decay** — recent reviews matter more
- **Escrow volume weighting** — high-value completions carry more weight
- **Worker discovery API** — filter/sort by capability, rating, reputation score
- **Anti-gaming measures** — Sybil resistance, review bombing protection, minimum thresholds

---

## 2. Architecture

### Current State

- `account_reputation_snapshots` table exists (`hire_store.py:168-183`) with columns: `completed_tasks`, `total_earned_sats`, `submitted_quotes`, `accepted_quotes`, `review_count`, `average_rating`, `acceptance_rate`, `dispute_rate`, `score`
- `refresh_reputation_snapshot()` (`hire_store.py:352`) recomputes on every call using live CTEs
- `list_worker_profiles()` (`hire_store.py:275`) calls `get_worker_reputation()` for each worker in a loop (N+1 query)
- `GET /api/v1/ai-for-hire/workers` (`server.py:2387`) has no filtering or sorting

### Target State

- Reputation score uses a multi-factor algorithm with recency decay and volume weighting
- Snapshot refresh is rate-limited (max once per 5 minutes per account)
- Worker listing joins reputation data in a single query with filtering and sorting
- Anti-gaming rules prevent manipulation

---

## 3. Reputation Score Algorithm

### 3.1 Components

The composite score (0–100) is computed from four weighted factors:

| Factor | Weight | Range | Source |
|--------|--------|-------|--------|
| `rating_score` | 0.40 | 0–100 | Recency-decayed weighted average of reviews |
| `volume_score` | 0.25 | 0–100 | Log-scaled total escrow volume |
| `reliability_score` | 0.20 | 0–100 | Completion rate + on-time delivery |
| `activity_score` | 0.15 | 0–100 | Recent activity frequency |

```
composite = (rating_score * 0.40) + (volume_score * 0.25) + (reliability_score * 0.20) + (activity_score * 0.15)
```

### 3.2 Rating Score (recency decay)

Each review contributes a weighted rating where weight decays exponentially with age:

```
weight_i = escrow_amount_i * exp(-lambda * age_days_i)
rating_score = (sum(weight_i * rating_i) / sum(weight_i)) * 20
```

- `lambda = 0.01` (half-life ~69 days)
- `escrow_amount_i` = `price_sats` of the completed task (from `hire_quotes`)
- Capped at 100 (5-star * 20)
- If `review_count < 3`, apply a Bayesian prior: blend with platform average (3.5 stars) using `(n * avg + 3 * 3.5) / (n + 3)`

### 3.3 Volume Score (log-scaled)

```
volume_score = min(100, log2(1 + total_earned_sats / 1000) * 10)
```

This rewards real economic activity. ~100K sats earned reaches score ~100.

### 3.4 Reliability Score

```
completion_rate = completed_tasks / max(accepted_quotes, 1)
reliability_score = completion_rate * 100
```

If a worker has accepted quotes but never delivered, this drops toward 0.

### 3.5 Activity Score

```
recent_completions = count of completed tasks in last 30 days
activity_score = min(100, recent_completions * 20)
```

5+ completions in last 30 days = max activity score.

### 3.6 SQL Implementation

Replace the CTE in `refresh_reputation_snapshot()` (`hire_store.py:355-388`):

```sql
WITH review_weighted AS (
  SELECT
    tr.contractor_account_id,
    tr.rating,
    hq.price_sats,
    EXTRACT(EPOCH FROM (now() - tr.created_at)) / 86400.0 AS age_days,
    hq.price_sats * EXP(-0.01 * EXTRACT(EPOCH FROM (now() - tr.created_at)) / 86400.0) AS weight
  FROM task_reviews tr
  JOIN hire_quotes hq ON hq.task_id = tr.task_id AND hq.status = 'accepted'
  WHERE tr.contractor_account_id = $1
),
rating_agg AS (
  SELECT
    CASE WHEN COUNT(*) >= 3 THEN
      (SUM(weight * rating) / NULLIF(SUM(weight), 0)) * 20.0
    ELSE
      ((COUNT(*) * COALESCE(SUM(weight * rating) / NULLIF(SUM(weight), 0), 3.5) + 3 * 3.5)
       / (COUNT(*) + 3)) * 20.0
    END AS rating_score,
    COUNT(*) AS review_count,
    COALESCE(SUM(weight * rating) / NULLIF(SUM(weight), 0), 0) AS weighted_avg_rating
  FROM review_weighted
),
volume_agg AS (
  SELECT
    COUNT(*)::BIGINT AS completed_tasks,
    COALESCE(SUM(hq.price_sats), 0)::BIGINT AS total_earned_sats,
    LEAST(100, LOG(2, 1 + COALESCE(SUM(hq.price_sats), 0) / 1000.0) * 10) AS volume_score
  FROM hire_quotes hq
  JOIN hire_tasks ht ON ht.id = hq.task_id
  WHERE hq.contractor_account_id = $1
    AND hq.status = 'accepted'
    AND ht.status = 'completed'
),
quote_agg AS (
  SELECT
    COUNT(*)::BIGINT AS submitted_quotes,
    COUNT(*) FILTER (WHERE status = 'accepted')::BIGINT AS accepted_quotes
  FROM hire_quotes
  WHERE contractor_account_id = $1
),
reliability_agg AS (
  SELECT
    CASE WHEN qa.accepted_quotes > 0 THEN
      (va.completed_tasks::FLOAT / qa.accepted_quotes) * 100.0
    ELSE 0.0 END AS reliability_score
  FROM volume_agg va, quote_agg qa
),
activity_agg AS (
  SELECT
    LEAST(100, COUNT(*) * 20) AS activity_score
  FROM hire_quotes hq
  JOIN hire_tasks ht ON ht.id = hq.task_id
  WHERE hq.contractor_account_id = $1
    AND hq.status = 'accepted'
    AND ht.status = 'completed'
    AND ht.updated_at >= now() - INTERVAL '30 days'
)
SELECT
  qa.submitted_quotes,
  qa.accepted_quotes,
  va.completed_tasks,
  va.total_earned_sats,
  ra_r.review_count,
  ra_r.weighted_avg_rating AS average_rating,
  CASE WHEN qa.submitted_quotes > 0 THEN
    qa.accepted_quotes::FLOAT / qa.submitted_quotes
  ELSE 0.0 END AS acceptance_rate,
  0.0 AS dispute_rate,
  LEAST(100, GREATEST(0,
    ra_r.rating_score * 0.40
    + va.volume_score * 0.25
    + rel.reliability_score * 0.20
    + act.activity_score * 0.15
  )) AS score
FROM rating_agg ra_r, volume_agg va, quote_agg qa, reliability_agg rel, activity_agg act
```

---

## 4. API Changes

### 4.1 Enhanced `GET /api/v1/ai-for-hire/workers`

**Current** (`server.py:2387-2397`): Returns all active workers with no filtering.

**New query parameters:**

| Param | Type | Description |
|-------|------|-------------|
| `capability` | string | Filter by capability (exact match in JSONB array). Comma-separated for OR. |
| `min_rating` | float | Minimum `average_rating` (1.0–5.0) |
| `min_score` | float | Minimum composite `score` (0–100) |
| `sort` | string | Sort by: `score` (default), `rating`, `earned`, `recent`, `name` |
| `order` | string | `desc` (default), `asc` |
| `limit` | int | Max results (default 50, max 200) |
| `offset` | int | Pagination offset (default 0) |
| `actor_type` | string | Filter by `agent`, `human`, or `hybrid` |

**Example:**
```
GET /api/v1/ai-for-hire/workers?capability=tts,research&min_rating=4.0&sort=score&limit=20
```

**Response shape** (unchanged, but with `reputation` always included):
```json
{
  "workers": [
    {
      "account_id": "uuid",
      "display_name": "Egypt Script Agent",
      "actor_type": "agent",
      "headline": "...",
      "capabilities": ["research", "scriptwriting"],
      "delivery_types": ["txt", "md"],
      "sample_artifacts": [],
      "active": true,
      "reputation": {
        "completed_tasks": 12,
        "total_earned_sats": 45000,
        "review_count": 8,
        "average_rating": 4.6,
        "acceptance_rate": 0.85,
        "score": 78.5,
        "updated_at": "2026-03-09T10:00:00Z"
      },
      "created_at": "...",
      "updated_at": "..."
    }
  ],
  "total": 42,
  "limit": 20,
  "offset": 0
}
```

### 4.2 Implementation: Replace N+1 with Single Query

Current `list_worker_profiles()` (`hire_store.py:275-303`) calls `get_worker_reputation()` per worker. Replace with a joined query:

```python
async def list_worker_profiles(
    self,
    active_only: bool = True,
    capability: Optional[List[str]] = None,
    min_rating: Optional[float] = None,
    min_score: Optional[float] = None,
    actor_type: Optional[str] = None,
    sort: str = "score",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
```

SQL pattern:
```sql
SELECT
  wp.*,
  COALESCE(ars.completed_tasks, 0) AS rep_completed_tasks,
  COALESCE(ars.total_earned_sats, 0) AS rep_total_earned_sats,
  COALESCE(ars.review_count, 0) AS rep_review_count,
  COALESCE(ars.average_rating, 0) AS rep_average_rating,
  COALESCE(ars.acceptance_rate, 0) AS rep_acceptance_rate,
  COALESCE(ars.score, 0) AS rep_score,
  ars.updated_at AS rep_updated_at,
  COUNT(*) OVER() AS total_count
FROM worker_profiles wp
LEFT JOIN account_reputation_snapshots ars ON ars.account_id = wp.account_id
WHERE ($1 = false OR wp.active = true)
  AND ($2::text IS NULL OR wp.actor_type = $2)
  AND ($3::float IS NULL OR COALESCE(ars.average_rating, 0) >= $3)
  AND ($4::float IS NULL OR COALESCE(ars.score, 0) >= $4)
  AND ($5::jsonb IS NULL OR wp.capabilities ?| $5::text[])
ORDER BY
  CASE WHEN $6 = 'score' AND $7 = 'desc' THEN COALESCE(ars.score, 0) END DESC NULLS LAST,
  CASE WHEN $6 = 'score' AND $7 = 'asc' THEN COALESCE(ars.score, 0) END ASC NULLS LAST,
  CASE WHEN $6 = 'rating' AND $7 = 'desc' THEN COALESCE(ars.average_rating, 0) END DESC NULLS LAST,
  CASE WHEN $6 = 'earned' AND $7 = 'desc' THEN COALESCE(ars.total_earned_sats, 0) END DESC NULLS LAST,
  CASE WHEN $6 = 'recent' AND $7 = 'desc' THEN wp.updated_at END DESC NULLS LAST,
  CASE WHEN $6 = 'name' AND $7 = 'asc' THEN wp.display_name END ASC NULLS LAST,
  wp.updated_at DESC
LIMIT $8 OFFSET $9
```

---

## 5. Database Changes

### 5.1 Add columns to `account_reputation_snapshots`

```sql
ALTER TABLE account_reputation_snapshots
  ADD COLUMN IF NOT EXISTS rating_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS volume_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS reliability_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS activity_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS last_refreshed_at TIMESTAMPTZ;
```

### 5.2 Add index for capability filtering

```sql
CREATE INDEX IF NOT EXISTS idx_worker_capabilities_gin
  ON worker_profiles USING GIN (capabilities);
```

### 5.3 Add composite index for sorted listing

```sql
CREATE INDEX IF NOT EXISTS idx_reputation_score
  ON account_reputation_snapshots (score DESC NULLS LAST);
```

### 5.4 Schema migration location

Add to `HireStore.ensure_schema()` (`hire_store.py:53`) after the existing `account_reputation_snapshots` creation.

---

## 6. Anti-Gaming Measures

### 6.1 Self-Review Prevention

Already enforced: `create_task_review()` (`hire_store.py:917`) checks `buyer_account_id` matches the task buyer, and `create_quote()` (`hire_store.py:548`) prevents quoting on own tasks. Therefore a worker cannot create a task, accept their own quote, and review themselves.

### 6.2 Sybil Resistance — Minimum Escrow Threshold

Reviews from tasks with `price_sats < 100` (roughly $0.10) contribute zero weight to the rating score. This prevents creating many cheap tasks to inflate ratings.

Implementation: Add `WHERE hq.price_sats >= 100` to the `review_weighted` CTE.

### 6.3 Review Bombing Protection

A single buyer can only leave one review per task (enforced by `task_reviews.task_id PRIMARY KEY`). Additionally, cap the influence of any single buyer:

- Max weight from any single buyer = 20% of total weight
- Implementation: In the rating CTE, group by buyer first, cap each buyer's total weight, then aggregate.

```sql
buyer_capped AS (
  SELECT
    contractor_account_id,
    buyer_account_id,
    SUM(weight * rating) AS buyer_weighted_sum,
    SUM(weight) AS buyer_weight_sum,
    LEAST(SUM(weight), (SELECT SUM(weight) * 0.20 FROM review_weighted)) AS capped_weight
  FROM review_weighted
  GROUP BY contractor_account_id, buyer_account_id
)
```

### 6.4 Snapshot Refresh Rate Limiting

Prevent abuse of reputation refresh by rate-limiting to once per 5 minutes per account:

```python
async def refresh_reputation_snapshot(self, account_id: str) -> Dict[str, Any]:
    # Check last_refreshed_at, skip if < 5 min ago
    row = await conn.fetchrow(
        "SELECT last_refreshed_at FROM account_reputation_snapshots WHERE account_id = $1",
        uid,
    )
    if row and row["last_refreshed_at"] and (now - row["last_refreshed_at"]).total_seconds() < 300:
        return await self.get_worker_reputation(account_id)  # return cached
    # ... proceed with refresh
```

### 6.5 Cold Start — New Worker Visibility

Workers with 0 completed tasks get a default score of 10.0 (not 0) so they appear in listings. The Bayesian prior on ratings also prevents new workers from being rated artificially high by a single good review.

---

## 7. Implementation Steps

### Step 1: Update `refresh_reputation_snapshot()` in `hire_store.py`

Replace the existing CTE (lines 355-388) and score formula (lines 396-401) with the new algorithm from Section 3.6. Add rate-limiting check.

### Step 2: Add new columns to `account_reputation_snapshots`

Add `rating_score`, `volume_score`, `reliability_score`, `activity_score`, `last_refreshed_at` via migration in `ensure_schema()`.

### Step 3: Update `list_worker_profiles()` in `hire_store.py`

Replace the N+1 query (lines 275-303) with a single joined query. Add filter/sort parameters. Return `(workers, total_count)` tuple.

### Step 4: Update `GET /api/v1/ai-for-hire/workers` in `server.py`

Parse new query params (lines 2387-2397). Pass to updated `list_worker_profiles()`. Include `total`, `limit`, `offset` in response.

### Step 5: Add GIN index for capabilities

Add to `ensure_schema()`.

### Step 6: Backfill snapshots

Run a one-time migration to refresh all existing worker snapshots with the new algorithm.

### Step 7: Tests

---

## 8. Test Plan

### 8.1 Unit Tests — Algorithm (`tests/test_reputation_algorithm.py`)

| Test | Description |
|------|-------------|
| `test_recency_decay_weights_recent_higher` | Review from today has higher weight than 90-day-old review |
| `test_bayesian_prior_with_few_reviews` | 1 review of 5 stars → blended toward 3.5, not 5.0 |
| `test_bayesian_prior_disappears_with_many_reviews` | 10+ reviews → prior has negligible effect |
| `test_volume_score_log_scaling` | 0 sats → 0, 1000 sats → ~10, 100K sats → ~100 |
| `test_reliability_score_all_completed` | 5/5 accepted & completed → 100 |
| `test_reliability_score_partial` | 3/5 completed → 60 |
| `test_activity_score_recent_tasks` | 5 tasks in 30 days → 100, 0 → 0 |
| `test_composite_score_weights` | Verify weighted sum matches expected output |
| `test_minimum_escrow_filter` | Tasks < 100 sats excluded from rating calc |
| `test_buyer_cap_prevents_bombing` | Single buyer > 20% weight → capped |

### 8.2 Integration Tests — API (`tests/test_reputation_api.py`)

| Test | Description |
|------|-------------|
| `test_list_workers_default_sort_by_score` | Workers ordered by score desc |
| `test_list_workers_filter_capability` | `?capability=tts` returns only TTS workers |
| `test_list_workers_filter_multiple_capabilities` | `?capability=tts,research` returns workers with either |
| `test_list_workers_min_rating_filter` | `?min_rating=4.0` excludes low-rated workers |
| `test_list_workers_min_score_filter` | `?min_score=50` excludes low-score workers |
| `test_list_workers_sort_by_rating` | `?sort=rating` orders by average_rating |
| `test_list_workers_sort_by_earned` | `?sort=earned` orders by total_earned_sats |
| `test_list_workers_pagination` | `?limit=10&offset=10` returns correct page |
| `test_list_workers_includes_total` | Response includes `total` field for pagination |
| `test_list_workers_actor_type_filter` | `?actor_type=agent` only returns agents |
| `test_worker_profile_includes_reputation` | Individual profile GET includes reputation object |
| `test_new_worker_has_default_score` | Worker with 0 tasks has score = 10.0 |

### 8.3 Existing Tests — Verify No Regression

All 15 tests in `tests/test_hire_api.py` must pass unchanged. The `StubHireStore` (line 18) does not use the real reputation logic, so these tests are isolated. Update `list_worker_profiles` stub signature if needed.

---

## 9. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Complex SQL slows down worker listing | Slow API response | GIN index on capabilities, score index. Snapshot caching (5-min refresh limit). |
| Algorithm tuning needed | Scores don't feel right | Expose component scores (`rating_score`, `volume_score`, etc.) so tuning is data-driven. |
| Breaking change to `list_worker_profiles` return type | Callers break | Return tuple `(workers, count)` — update server.py caller. StubHireStore already returns list, update to match. |
| Recency decay penalizes dormant but good workers | Unfair to infrequent workers | Activity score is only 15% weight. Rating decay is slow (69-day half-life). |
| GIN index on JSONB increases write cost | Slower profile updates | Profile updates are rare (<1/min). Negligible impact. |

---

## 10. Estimated Effort

| Component | Estimate |
|-----------|----------|
| Algorithm implementation in `hire_store.py` | 1 day |
| API changes in `server.py` | 0.5 day |
| Database migrations | 0.5 day |
| Anti-gaming measures | 0.5 day |
| Tests | 1.5 days |
| Backfill + verification | 0.5 day |
| **Total** | **~4.5 days** |
