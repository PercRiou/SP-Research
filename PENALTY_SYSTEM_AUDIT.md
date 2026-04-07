# Penalty System Audit & Changes

## Changes Made

### 1. SC2 Overflow Multiplier Fix

**Problem:** The ASP solver stored `total_penalty_points` in `solver_runs` was inflated by +45 compared to the sum of individual stored violations. The LP solver did not have this issue.

**Root cause:** In `manual_upload.py → _build_persisted_upload_violation_report()`, SC2 (room-capacity overflow) applied `penalty_points *= max(1, overflow_count)` — a multiplier that no other path used. The ASP solver's inline penalty summation also applied this multiplier, while the LP solver did not.

**Fix:**
- Added `recount_run_totals()` method to `ScheduleValidator` (validators.py, line 50) that sums stored violations at base penalty — no SC2 multiplier.
- Updated ASP solver, LP solver, and `scheduler.py` inline path to call `recount_run_totals()` for final `solver_runs` totals.
- Removed the SC2 `penalty_points *= max(1, overflow_count)` multiplier from `_build_persisted_upload_violation_report` in `manual_upload.py`.
- Updated `test_sc2_overflow_penalty.py` to expect base penalty (10), not multiplied (20).

**Files changed:**
- `backend/app/validators.py` — added `recount_run_totals()`
- `backend/app/solvers/asp_solver.py` — use `recount_run_totals()`
- `backend/app/solvers/lp_solver.py` — use `recount_run_totals()`
- `backend/app/routers/scheduler.py` — use `recount_run_totals()`
- `backend/app/routers/manual_upload.py` — removed SC2 multiplier
- `backend/tests/test_sc2_overflow_penalty.py` — updated expected values

**Verification:** ASP run 4 shows 393/3950 matching across solver_runs table, stored violations sum, and API endpoint.

---

### 2. NULL-Professor Override Fix (SC1 Detection)

**Problem:** Offerings with `professor_id=NULL` (e.g., CSDC101 N11, MTHE001 N41, NSCS101 GC12) had the solver assign a surrogate professor during solving, but the post-solve `validate_schedule_entry()` call did not receive this override. The validation then saw `professor_id=NULL`, skipped the entire SC1 (professor-preferred-timeslot) check block, and missed real violations.

**Root cause:** Both ASP and LP solvers built a `_prof_overrides` map (via `build_professor_override_map()`) but did not pass `override_professor_id` to `validate_schedule_entry()`.

**Fix:**
- Added `override_professor_id=_prof_overrides.get(int(sched.offering_id))` to the `validate_schedule_entry()` call in both:
  - ASP solver (line ~4270)
  - LP solver (line ~5094)

**Files changed:**
- `backend/app/solvers/asp_solver.py`
- `backend/app/solvers/lp_solver.py`

**Verification:** ASP run 6 now correctly detects 5 SC1 violations on NULL-professor offerings (CSDC101 N11 with Angels, MTHE001 N41 with Delloro). Header 428/4300 matches stored sum exactly.

---

## Penalty Points Audit: ASP vs LP vs DB

### DB `violation_rules` Table (Source of Truth for Post-Solve Storage)

| Rule Code | Name | Type | Penalty | Enabled |
|-----------|------|------|---------|---------|
| HC1 | No double-booking (professor) | hard | 40 | Yes |
| HC2 | No double-booking (room) | hard | 40 | Yes |
| HC3 | Room capacity | hard | 40 | Yes |
| HC4 | Room type match | hard | 35 | Yes |
| HC5 | Lab in lab room | hard | 35 | Yes |
| HC6 | Professor forbidden timeslots | hard | 40 | Yes |
| HC7 | No 3 consecutive classes (prof) | hard | 40 | Yes |
| HC8 | No 3 consecutive classes (section) | hard | 40 | Yes |
| HC9 | No consecutive labs | hard | 35 | Yes |
| HC10 | Department room preference | hard | 30 | Yes |
| HC11 | Oversize splitting | hard | 30 | Yes |
| HC12 | Professor max hours/day | hard | 40 | Yes |
| HC13 | Even workload distribution | hard | 30 | Yes |
| HC14 | Unlocked professor | hard | 30 | Yes |
| HC15 | Locked room/timeslot | hard | 30 | Yes |
| HC16 | Course-allowed timeslots | hard | 30 | Yes |
| HC17 | Lecture day patterns | hard | 30 | Yes |
| HC18 | No section time overlap | hard | 40 | Yes |
| HC20 | No consecutive 3h meetings | hard | 35 | Yes |
| SC1 | Professor preferred timeslots | soft | 10 | Yes |
| SC2 | Room-capacity overflow | soft | 15 | Yes |
| SC3 | Custodian availability | soft | 10 | Yes |
| SC4 | First-year late classes | soft | 10 | Yes |
| SC5 | Professor time gap | soft | 10 | Yes |
| SC6 | Teaching days spread | soft | 10 | Yes |
| SC7 | Saturday avoidance | soft | 10 | Yes |
| CR1 | Curriculum requirement | hard | 35 | Yes |
| CR2 | Curriculum requirement (minor) | soft | 5 | Yes |
| HR001–HR005 | Various hard rules | hard | 50–75 | Yes |
| SR001 | Soft rule | soft | 10 | Yes |

---

### ASP Solver Penalty System

**Optimization:** Clingo lexicographic optimization with weak constraints (`:~`) at priority levels.

**Priority hierarchy:** `@55` (relax) > `@51` (SC7) > `@50` (primary SC) > `@5` (aesthetics) > `@1` (low-priority/relaxed HC).

**DB read mechanism:** `_rule_cfg(code)` at lines 99–128 reads `violation_rules` from DB, falls back to env var, then hardcoded default.

| Rule | Enforcement | Objective Weight | Source | Multiplier | Priority |
|------|-------------|------------------|--------|------------|----------|
| HC1 | Always hard (structural) | — | — | — | — |
| HC2 | Always hard (structural) | — | — | — | — |
| HC3 | Always hard (structural) | — | — | — | — |
| HC4 | Always hard (structural) | — | — | — | — |
| HC5 | Structural (preprocessing) | — | — | — | — |
| HC6 | Structural (preprocessing) | — | — | — | — |
| HC7 | Configurable hard↔soft | DB penalty (40) | DB via `_rule_cfg` | ×1 | @1 |
| HC8 | Configurable hard↔soft | DB penalty (40) | DB via `_rule_cfg` | ×1 | @1 |
| HC9 | Configurable hard↔soft | DB penalty (35) | DB via `_rule_cfg` | ×1 | @1 |
| HC11 | **Disabled** | — | — | — | — |
| HC18 | Configurable hard↔soft | DB penalty (40) | DB via `_rule_cfg` | ×1 | @1 |
| HC20 | Configurable hard↔soft | DB penalty (35) | DB via `_rule_cfg` | ×1 | @1 |
| SC1 | Soft | DB penalty (10) | DB via `_rule_cfg` | ×1 | @50 |
| SC2 | **Forced soft** | DB penalty (15) | DB via `_rule_cfg` | ×1 | @50 |
| SC3 | Soft | DB penalty (10) | DB via `_rule_cfg` | ×1 | @50 |
| SC4 | Soft | DB penalty (10) | DB via `_rule_cfg` | ×1 | @50 |
| SC5 | Soft | DB penalty (10) | DB via `_rule_cfg` | **×2** | @50 |
| SC6 | **Forced soft** | DB penalty (10) | DB via `_rule_cfg` | **×2** | @50 |
| SC7 | **Forced soft** | DB penalty (10) | DB via `_rule_cfg` | **×3** | @51 |
| CR2 | Soft | Hardcoded 5 | Hardcoded | ×1 | @1 |

**Not implemented in ASP:** HC10, HC12, HC13, HC14, HC15, HC16, HC17, HC19, CR1, HR001–HR005, SR001.

**Note on multipliers:** SC5 (×2), SC6 (×2), SC7 (×3) have amplified weights in the ASP **optimization objective** to prioritize them during solving. The **stored violation records** use base DB penalty_points (no multiplier).

---

### LP Solver Penalty System

**Optimization:** PuLP MIP with single-objective weighted sum + two-phase priority reoptimization (SC4 → SC7 → SC6 → SC3 → SC1).

**DB read mechanism:** Inline `db.query(ViolationRule).filter(...)` calls per constraint code. No centralized `_rule_cfg()`.

| Rule | Enforcement | Objective Weight | Source | Formula/Scaling | Notes |
|------|-------------|------------------|--------|-----------------|-------|
| HC1 | Always hard (`== 1`) | — | — | — | Structural |
| HC2 | Always hard (`<= 1`) | — | — | — | Structural + overlap pairs |
| HC3 | Always hard (`<= 1`) | — | — | — | Structural + overlap pairs |
| HC4 | Pre-filtered (candidates) | — | — | — | Capacity filter during generation |
| HC5 | Pre-filtered (candidates) | — | — | — | Lab room filter |
| HC6 | Pre-filtered (forbidden_set) | — | — | — | Excluded from candidates |
| HC7 | Relaxable → 100,000 | RELAX_PENALTY | Env/hardcoded | Triplet vars `<= 2` | Not from DB |
| HC8 | Relaxable → 100,000 | RELAX_PENALTY | Env/hardcoded | Triplet vars `<= 2` | Not from DB |
| HC9 | Relaxable → 100,000 | RELAX_PENALTY | Env/hardcoded | Lab pair `<= 1` | HC9_SOFT_PENALTY (500) is **dead code** |
| HC11 | **Disabled** | — | — | — | Comment only |
| HC14 | Schema-backed | — | — | — | Offering unlock |
| HC15 | Pre-filtered (candidates) | — | — | — | Locked room/timeslot filter |
| HC16 | Pre-filtered (candidates) | — | — | — | Course-allowed timeslot filter |
| HC17 | Hard (+ exempt dept soft) | 60/80 for exempt depts | Env/hardcoded | Bad-day=60, extra-day=80 | ARCH, CE exemptions |
| HC18 | Always hard | — | — | — | Structural + overlap pairs |
| HC19 | Relaxable → 100,000 | RELAX_PENALTY | Env/hardcoded | `<= 1` | Consecutive 3h (base-slot) |
| HC20 | Relaxable → 100,000 | RELAX_PENALTY | Env/hardcoded | `<= 1` | Consecutive 3h (block-level) |
| SC1 | Soft | DB penalty (10) | **DB** | `penalty × (1 + SC1_COUNT_BASE_POINTS=8)` | Effective: 10 × 9 = 90 per case |
| SC2 | Soft | **Hardcoded 5** | **Not from DB** | Flat 5 per non-preferred room | DB says 15, LP uses 5 |
| SC3 | Soft | DB penalty (10) | **DB** | `(SC3_BASE_MINUTES=60 + minutes_outside) × penalty` | Complex scaling |
| SC4 | Dual (hard+soft) | DB-overridden (50) | **DB** | `late_scale × year_multiplier(3/2) × penalty` | FIRST_YEAR_LATE_PENALTY=50 default |
| SC5 | Soft | DB penalty (10) | **DB** | `(SC5_BASE_MINUTES=60 + excess) × penalty × gap_weight` | Complex scaling |
| SC6 | Soft | DB penalty (10) | **DB** | `SC6_COUNT_BASE_POINTS=5 × penalty × gap_weight` | Complex scaling |
| SC7 | Soft | DB penalty (10) | **DB** | `penalty + sc7_count_base_points=8` per case | Effective: ~18 per case |

**LP-only constraints (not in ASP):**

| Constraint | Enforcement | Penalty |
|------------|-------------|---------|
| 6-unit lect-lab pairing | Relaxable → 100,000 | RELAX_PENALTY |
| Lab pair-by-count | Relaxable → 100,000 | RELAX_PENALTY |
| Lecture same room/time | Always hard | — |
| Prof daily hour limit | Relaxable → 100,000 | RELAX_PENALTY |
| Pairing standalone | Soft shaping | 12 |
| Lecture distinct start | Soft shaping | 8 |
| Lab compact days | Soft shaping | 3 |
| Night class | Soft | 4 |

---

### Key Differences: ASP vs LP

| Aspect | ASP Solver | LP Solver |
|--------|-----------|-----------|
| **SC2 objective weight** | DB penalty (15) | Hardcoded (5) — **does not read DB** |
| **SC5/SC6 multiplier** | ×2 in objective | Complex formula (base minutes × penalty × weight) |
| **SC7 multiplier** | ×3 in objective, priority @51 | Penalty + count base (8) |
| **HC relaxation penalty** | DB penalty at priority @1 | 100,000 (RELAX_PENALTY) |
| **HC9_SOFT_PENALTY** | N/A | Defined (500) but **never used** — dead code |
| **HC17** | Not implemented | Implemented (pattern enforcement + exempt depts) |
| **HC15/HC16** | Not implemented | Pre-filtered in candidate generation |
| **HC19** | Not implemented | Relaxable constraint |
| **SC4 dual-mode** | Purely soft | Can be hard + soft simultaneously |
| **Two-phase reoptimization** | Not applicable (lexicographic priorities) | Yes: SC4 → SC7 → SC6 → SC3 → SC1 |
| **DB read mechanism** | Centralized `_rule_cfg()` | Inline `db.query(ViolationRule)` |

### Post-Solve Validation (Both Solvers)

Both solvers use `ScheduleValidator.validate_schedule_entry()` for post-solve violation detection and `recount_run_totals()` for final penalty summation. The stored violations always use the DB `violation_rules.penalty_points` values — **not** the solver objective weights. This means:

- The objective weights guide the solver's optimization (what it tries to minimize)
- The stored penalty_points reflect the DB violation_rules values (what gets recorded)
- These can diverge: e.g., ASP amplifies SC5 by ×2 in the objective, but stores violations at the DB base penalty (10)

### Findings / Potential Issues

1. **SC2 LP objective vs DB:** LP hardcodes SC2 room-preference at 5 in the objective, but the DB has SC2 at 15. The post-solve storage uses the DB value (15). This means LP under-prioritizes SC2 relative to what the violation_rules page shows.

2. **HC9_SOFT_PENALTY dead code:** LP defines `HC9_SOFT_PENALTY = 500` but never uses it. All HC9 slack variables use `RELAX_PENALTY = 100,000`.

3. **ASP objective multipliers (SC5 ×2, SC6 ×2, SC7 ×3):** These amplify the solver's priority for minimizing these violations beyond what the DB penalty_points indicate. The violation_rules page shows SC5/SC6/SC7 all at 10, but ASP treats SC7 as 3× more important than SC1 during optimization.

4. **LP complex formulas:** LP's SC1/SC3/SC4/SC5/SC6/SC7 objective penalties involve base-minutes, count-base-points, year-multipliers, and gap-weights on top of the DB penalty. The effective objective weight is much higher than the raw DB penalty_points.

5. **Constraint coverage gap:** ASP does not implement HC10, HC12–HC17, HC19, CR1, HR001–HR005, SR001. LP implements HC15–HC17, HC19 but also misses HC10, HC12–HC13, CR1, HR001–HR005, SR001.
