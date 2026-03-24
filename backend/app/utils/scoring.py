def compute_constraint_satisfaction_rate(
    *,
    evaluated_count: int,
    hard_violation_count: int,
    total_penalty_points: int,
    max_penalty_points: int,
) -> float:
    """Compute CSR from point score scaled by hard-violation density.

    The base score remains the existing point formula. Hard violations then
    scale that score down in proportion to how many evaluated items they affect.
    This keeps hard constraints dominant without collapsing mixed schedules to
    an automatic zero unless every evaluated item has a hard violation.
    """

    if int(evaluated_count) <= 0:
        return 0.0

    if int(max_penalty_points) <= 0:
        base_csr = 100.0
    else:
        base_csr = (
            float(int(max_penalty_points) - int(total_penalty_points))
            / float(int(max_penalty_points))
        ) * 100.0
        base_csr = max(0.0, min(100.0, float(base_csr)))

    hard_factor = max(
        0.0,
        min(
            1.0,
            (float(int(evaluated_count)) - float(int(hard_violation_count)))
            / float(int(evaluated_count)),
        ),
    )
    csr = float(base_csr) * float(hard_factor)
    return max(0.0, min(100.0, float(csr)))
