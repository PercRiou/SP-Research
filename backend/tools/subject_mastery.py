from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class SubjectMasteryRecord:
    professor_id: str
    first_name: str
    last_name: str
    subject_mastery_1st: frozenset[str]
    subject_mastery_2nd: frozenset[str]


def _normalize_spaces(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _normalize_name_part(value: object) -> str:
    cleaned = str(value or "").replace("*", " ")
    cleaned = re.sub(r"[^A-Za-z0-9 ]+", " ", cleaned)
    return _normalize_spaces(cleaned).upper()


def normalize_subject_code(value: object) -> str:
    return _normalize_spaces(value).upper()


def _first_name_head(value: str) -> str:
    parts = _normalize_spaces(value).split()
    return parts[0] if parts else ""


def _parse_subject_codes(value: object) -> frozenset[str]:
    raw = str(value or "").replace("\r", "\n")
    codes: set[str] = set()
    for part in re.split(r"[\n,;]+", raw):
        code = normalize_subject_code(part)
        if not code or code == "N/A" or code == "NONE":
            continue
        codes.add(code)
    return frozenset(codes)


def _decode_csv_bytes(data: bytes) -> io.StringIO:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return io.StringIO(data.decode(encoding), newline="")
        except UnicodeDecodeError:
            continue
    return io.StringIO(data.decode("latin-1", errors="replace"), newline="")


def load_subject_mastery_records(path: Path) -> list[SubjectMasteryRecord]:
    data = path.read_bytes()
    stream = _decode_csv_bytes(data)
    reader = csv.DictReader(stream)

    records: list[SubjectMasteryRecord] = []
    for row in reader:
        professor_id = _normalize_spaces(row.get("Professor_ID"))
        if not professor_id:
            continue
        records.append(
            SubjectMasteryRecord(
                professor_id=professor_id.upper(),
                first_name=_normalize_name_part(row.get("First Name")),
                last_name=_normalize_name_part(row.get("Last Name")),
                subject_mastery_1st=_parse_subject_codes(row.get("Subject Mastery(1st Semester)")),
                subject_mastery_2nd=_parse_subject_codes(row.get("Subject Mastery(2nd Semester)")),
            )
        )
    return records


def subject_codes_for_semester(record: SubjectMasteryRecord, semester: int) -> frozenset[str]:
    if int(semester) == 2:
        return record.subject_mastery_2nd
    return record.subject_mastery_1st


def match_subject_mastery_record(
    records: Sequence[SubjectMasteryRecord],
    *,
    first_name: object,
    last_name: object,
) -> SubjectMasteryRecord | None:
    normalized_last = _normalize_name_part(last_name)
    normalized_first = _normalize_name_part(first_name)
    if not normalized_last:
        return None

    candidates = [record for record in records if record.last_name == normalized_last]
    if not candidates:
        return None

    exact = [record for record in candidates if normalized_first and record.first_name == normalized_first]
    if exact:
        return sorted(exact, key=lambda record: record.professor_id)[0]

    head = _first_name_head(normalized_first)
    prefix = [
        record
        for record in candidates
        if normalized_first
        and (
            record.first_name.startswith(normalized_first)
            or normalized_first.startswith(record.first_name)
            or (_first_name_head(record.first_name) and _first_name_head(record.first_name) == head)
        )
    ]
    if prefix:
        return sorted(prefix, key=lambda record: record.professor_id)[0]

    if len(candidates) == 1:
        return candidates[0]

    return sorted(candidates, key=lambda record: record.professor_id)[0]


def build_eligible_professors_by_course(
    professors: Iterable[tuple[str, object, object]],
    mastery_records: Sequence[SubjectMasteryRecord],
) -> dict[tuple[int, str], list[str]]:
    by_professor_id = {record.professor_id: record for record in mastery_records}
    eligible: dict[tuple[int, str], list[str]] = defaultdict(list)

    for employee_id, first_name, last_name in professors:
        normalized_employee_id = _normalize_spaces(employee_id).upper()
        if not normalized_employee_id:
            continue

        record = by_professor_id.get(normalized_employee_id)
        if record is None:
            record = match_subject_mastery_record(
                mastery_records,
                first_name=first_name,
                last_name=last_name,
            )
        if record is None:
            continue

        for semester in (1, 2):
            for course_code in subject_codes_for_semester(record, semester):
                if normalized_employee_id not in eligible[(semester, course_code)]:
                    eligible[(semester, course_code)].append(normalized_employee_id)

    return {
        key: sorted(value)
        for key, value in eligible.items()
    }