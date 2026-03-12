from tools.subject_mastery import SubjectMasteryRecord, build_eligible_professors_by_course
from tools.sync_seed_cpe_ece_course_data import CsvRow, ProfessorRecord, _build_offerings


def test_build_eligible_professors_by_course_matches_professor_id_and_name():
    mastery_records = [
        SubjectMasteryRecord(
            professor_id="ECPEPRF12",
            first_name="KARLA",
            last_name="SOBREVILLA",
            subject_mastery_1st=frozenset({"QCPP330", "QCPE110"}),
            subject_mastery_2nd=frozenset({"QCPP340"}),
        ),
    ]

    eligible = build_eligible_professors_by_course(
        [
            ("ECPEPRF12", "Karla Louissa Marie", "Sobrevilla"),
            ("ALT001", "Karla Louissa Marie", "Sobrevilla"),
        ],
        mastery_records,
    )

    assert eligible[(1, "QCPP330")] == ["ALT001", "ECPEPRF12"]
    assert eligible[(2, "QCPP340")] == ["ALT001", "ECPEPRF12"]


def test_build_offerings_uses_subject_mastery_for_eligibility():
    rows = [
        CsvRow(
            department_id="CPE",
            academic_year=2025,
            year_level=3,
            section_id="GO31Am",
            base_course_code="QCPP411",
            course_name="Logic Circuits and Design Lecture",
            curriculum_version="2018",
            semester=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
            professor_tokens=("NOCHE, JOEL",),
            room_codes=("P113",),
            expected_student_count=22,
        )
    ]
    professor_records = [
        ProfessorRecord(
            employee_id="ECPEPRF03",
            department_id="CPE",
            linked_departments=frozenset({"CPE"}),
            first_name="JOEL REYES",
            last_name="NOCHE",
        ),
        ProfessorRecord(
            employee_id="ECPEPRF10",
            department_id="CPE",
            linked_departments=frozenset({"CPE"}),
            first_name="CARLO GIOVANNI",
            last_name="OLIVAN",
        ),
    ]

    offerings, offering_professors = _build_offerings(
        rows,
        shared_codes=set(),
        professor_records=professor_records,
        eligible_professors_by_course={(1, "QCPP411"): ["ECPEPRF03", "ECPEPRF10"]},
    )

    assert offerings[0]["professor_employee_id"] == "ECPEPRF03"
    assert [item["professor_employee_id"] for item in offering_professors] == ["ECPEPRF03", "ECPEPRF10"]
    assert offerings[0]["notes"] is None


def test_build_offerings_keeps_locked_assignment_when_mastery_disagrees():
    rows = [
        CsvRow(
            department_id="CPE",
            academic_year=2025,
            year_level=3,
            section_id="GO31Am",
            base_course_code="QCPP411",
            course_name="Logic Circuits and Design Lecture",
            curriculum_version="2018",
            semester=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
            professor_tokens=("NOCHE, JOEL",),
            room_codes=("P113",),
            expected_student_count=22,
        )
    ]
    professor_records = [
        ProfessorRecord(
            employee_id="ECPEPRF03",
            department_id="CPE",
            linked_departments=frozenset({"CPE"}),
            first_name="JOEL REYES",
            last_name="NOCHE",
        ),
        ProfessorRecord(
            employee_id="ECPEPRF10",
            department_id="CPE",
            linked_departments=frozenset({"CPE"}),
            first_name="CARLO GIOVANNI",
            last_name="OLIVAN",
        ),
    ]

    offerings, offering_professors = _build_offerings(
        rows,
        shared_codes=set(),
        professor_records=professor_records,
        eligible_professors_by_course={(1, "QCPP411"): ["ECPEPRF10"]},
    )

    assert offerings[0]["professor_employee_id"] == "ECPEPRF03"
    assert [item["professor_employee_id"] for item in offering_professors] == ["ECPEPRF03", "ECPEPRF10"]
    assert "Prof Data.csv subject mastery" in str(offerings[0]["notes"])