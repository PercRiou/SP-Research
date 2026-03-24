from app.utils.scoring import compute_constraint_satisfaction_rate


def test_compute_constraint_satisfaction_rate_uses_point_formula_when_feasible():
    csr = compute_constraint_satisfaction_rate(
        evaluated_count=4,
        hard_violation_count=0,
        total_penalty_points=20,
        max_penalty_points=80,
    )

    assert csr == 75.0


def test_compute_constraint_satisfaction_rate_is_zero_when_hard_violation_exists():
    csr = compute_constraint_satisfaction_rate(
        evaluated_count=4,
        hard_violation_count=1,
        total_penalty_points=20,
        max_penalty_points=80,
    )

    assert csr == 56.25
