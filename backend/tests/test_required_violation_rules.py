from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app import main as app_main
from app.database import Base
from ensure_violation_rules import REQUIRED_RULES
from seed_from_csv import ensure_violation_rules


def _build_session_factory():
    seen_index_names: set[str] = set()
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            if not index.name:
                continue
            if index.name in seen_index_names:
                index.name = f"{table.name}_{index.name}"
            seen_index_names.add(index.name)

    engine = create_engine("sqlite:///:memory:")
    TestingSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal


def _build_session():
    return _build_session_factory()()


def test_required_rules_include_hc20_canonical_metadata():
    rules_by_code = {
        str(rule.get("rule_code") or "").strip().upper(): rule
        for rule in REQUIRED_RULES
    }

    assert "HC20" in rules_by_code

    hc20 = rules_by_code["HC20"]
    assert hc20["rule_name"] == "No Two Consecutive 3-Hour Classes"
    assert hc20["constraint_type"] == "hard"
    assert bool(hc20["enabled"]) is True
    assert int(hc20["penalty_points"]) == 35
    assert "back-to-back 3-hour classes" in str(hc20["description"])


def test_required_rules_include_hc11_canonical_metadata():
    rules_by_code = {
        str(rule.get("rule_code") or "").strip().upper(): rule
        for rule in REQUIRED_RULES
    }

    assert "HC11" in rules_by_code

    hc11 = rules_by_code["HC11"]
    assert hc11["rule_name"] == "Multiple Sections for Oversize"
    assert hc11["constraint_type"] == "hard"
    assert bool(hc11["enabled"]) is True
    assert int(hc11["penalty_points"]) == 30
    assert "split into two or more sections" in str(hc11["description"])


def test_seed_from_csv_ensure_violation_rules_inserts_hc20():
    session = _build_session()
    try:
        ensure_violation_rules(session)
        session.commit()

        hc20 = (
            session.query(models.ViolationRule)
            .filter(models.ViolationRule.rule_code == "HC20")
            .first()
        )

        assert hc20 is not None
        assert hc20.rule_name == "No Two Consecutive 3-Hour Classes"
        assert hc20.constraint_type == "hard"
        assert bool(hc20.enabled) is True
        assert int(hc20.penalty_points or 0) == 35
    finally:
        session.close()


def test_startup_rule_sync_migrates_legacy_hc19_to_canonical_hc20(monkeypatch):
    TestingSessionLocal = _build_session_factory()

    seed_session = TestingSessionLocal()
    try:
        seed_session.add(
            models.ViolationRule(
                rule_code="HC19",
                rule_name="Avoid 6 Consecutive Hours",
                constraint_type="hard",
                enabled=False,
                penalty_points=600,
                description="Legacy HC19 rule",
            )
        )
        seed_session.commit()
    finally:
        seed_session.close()

    monkeypatch.setattr(app_main, "SessionLocal", TestingSessionLocal)

    app_main._ensure_violation_rules_on_startup()

    verify_session = TestingSessionLocal()
    try:
        legacy = (
            verify_session.query(models.ViolationRule)
            .filter(models.ViolationRule.rule_code == "HC19")
            .first()
        )
        hc20 = (
            verify_session.query(models.ViolationRule)
            .filter(models.ViolationRule.rule_code == "HC20")
            .first()
        )

        assert legacy is None
        assert hc20 is not None
        assert hc20.rule_name == "No Two Consecutive 3-Hour Classes"
        assert hc20.constraint_type == "hard"
        assert bool(hc20.enabled) is False
        assert int(hc20.penalty_points or 0) == 35
        assert hc20.description == "A section must not have two back-to-back 3-hour classes on the same day."
    finally:
        verify_session.close()


def test_startup_rule_sync_corrects_stale_hc11_text(monkeypatch):
    TestingSessionLocal = _build_session_factory()

    seed_session = TestingSessionLocal()
    try:
        seed_session.add(
            models.ViolationRule(
                rule_code="HC11",
                rule_name="No Three Consecutive Three-hour Classes",
                constraint_type="hard",
                enabled=False,
                penalty_points=35,
                description="Two consecutive three-hour classes are not allowed.",
            )
        )
        seed_session.commit()
    finally:
        seed_session.close()

    monkeypatch.setattr(app_main, "SessionLocal", TestingSessionLocal)

    app_main._ensure_violation_rules_on_startup()

    verify_session = TestingSessionLocal()
    try:
        hc11 = (
            verify_session.query(models.ViolationRule)
            .filter(models.ViolationRule.rule_code == "HC11")
            .first()
        )

        assert hc11 is not None
        assert hc11.rule_name == "Multiple Sections for Oversize"
        assert hc11.constraint_type == "hard"
        assert bool(hc11.enabled) is False
        assert int(hc11.penalty_points or 0) == 30
        assert hc11.description == "Course offerings whose expected student count exceeds compatible room capacity must be split into two or more sections."
    finally:
        verify_session.close()
