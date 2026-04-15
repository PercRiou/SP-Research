from app.utils.scoring import compute_constraint_satisfaction_rate, sum_thesis_rule_penalty_points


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


def test_sum_thesis_rule_penalty_points_ignores_non_thesis_rules():
    total = sum_thesis_rule_penalty_points([
        {'rule_code': 'HC4', 'penalty_points': 10},
        {'rule_code': 'SC1', 'penalty_points': 15},
        {'rule_code': 'CR2', 'penalty_points': 200},
        {'rule_code': 'OTHER', 'penalty_points': 300},
    ])

    assert total == 25
