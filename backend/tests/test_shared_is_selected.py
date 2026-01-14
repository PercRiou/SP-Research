from app.solvers.shared import is_selected


def test_is_selected_handles_numeric_tolerance():
    assert is_selected(1.0)
    assert is_selected(0.999999)
    assert is_selected(0.5000001)

    assert not is_selected(0.5)
    assert not is_selected(0.0)
    assert not is_selected(None)
