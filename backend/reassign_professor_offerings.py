#!/usr/bin/env python3
"""
Reassign offerings from one professor to another.

Usage:
    python reassign_professor_offerings.py --from-professor 6 --to-professor 10 --offerings 37,51
    python reassign_professor_offerings.py --from-professor 6 --to-professor 10 --count 2
    python reassign_professor_offerings.py --show-loads  # Show all professor loads
    python reassign_professor_offerings.py --show-professor 6  # Show specific professor's offerings
"""

import argparse
import os
import sys

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


def get_engine():
    """Create database engine from environment or defaults."""
    db_user = os.getenv("DB_USER", "root")
    db_password = os.getenv("DB_PASSWORD", "password")
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = os.getenv("DB_PORT", "3307")
    db_name = os.getenv("DB_NAME", "scheduling_system")
    
    url = f"mysql+pymysql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
    return create_engine(url)


def show_professor_loads(engine, academic_year: int = 2025, semester: int = 1):
    """Show all professors and their meeting loads."""
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT 
                p.professor_id,
                p.last_name,
                p.first_name,
                COUNT(co.offering_id) as offering_count,
                SUM(CASE WHEN c.lecture_hours > 0 THEN 1 ELSE 0 END) as lecture_meetings,
                SUM(CASE WHEN c.lab_hours > 0 THEN 1 ELSE 0 END) as lab_meetings,
                SUM(CASE WHEN c.lecture_hours > 0 THEN 1 ELSE 0 END) + 
                2 * SUM(CASE WHEN c.lab_hours > 0 THEN 1 ELSE 0 END) as required_slots
            FROM professors p
            LEFT JOIN course_offerings co ON p.professor_id = co.professor_id
                AND co.academic_year = :ay AND co.semester = :sem
            LEFT JOIN courses c ON co.course_id = c.course_id
            GROUP BY p.professor_id, p.last_name, p.first_name
            ORDER BY required_slots DESC
        """), {"ay": academic_year, "sem": semester}).fetchall()
        
        print(f"\nProfessor Loads for AY{academic_year} Semester {semester}")
        print("=" * 80)
        print(f"{'ID':>4} | {'Name':<25} | {'Offerings':>9} | {'Lectures':>8} | {'Labs':>5} | {'Slots':>6} | {'Status':<10}")
        print("-" * 80)
        
        hc_capacity = 36  # HC7/HC8 max slots
        for row in rows:
            pid, lname, fname, off_cnt, lec, lab, slots = row
            off_cnt = off_cnt or 0
            lec = lec or 0
            lab = lab or 0
            slots = slots or 0
            name = f"{lname}, {fname}"[:25]
            status = "OVERLOAD" if slots > hc_capacity else "OK"
            print(f"{pid:>4} | {name:<25} | {off_cnt:>9} | {lec:>8} | {lab:>5} | {slots:>6} | {status:<10}")
        
        print("-" * 80)
        print(f"HC7/HC8 Capacity: {hc_capacity} slots/week (no 3 consecutive classes)")


def show_professor_offerings(engine, professor_id: int, academic_year: int = 2025, semester: int = 1):
    """Show all offerings for a specific professor."""
    with engine.connect() as conn:
        # Get professor name
        prof = conn.execute(text("""
            SELECT last_name, first_name FROM professors WHERE professor_id = :pid
        """), {"pid": professor_id}).fetchone()
        
        if not prof:
            print(f"Professor {professor_id} not found.")
            return
        
        rows = conn.execute(text("""
            SELECT 
                co.offering_id,
                c.course_code,
                co.section_id,
                c.lecture_hours,
                c.lab_hours,
                CASE WHEN c.lecture_hours > 0 THEN 1 ELSE 0 END + 
                2 * CASE WHEN c.lab_hours > 0 THEN 1 ELSE 0 END as slots_used
            FROM course_offerings co
            JOIN courses c ON co.course_id = c.course_id
            WHERE co.professor_id = :pid 
              AND co.academic_year = :ay 
              AND co.semester = :sem
            ORDER BY slots_used DESC, co.section_id
        """), {"pid": professor_id, "ay": academic_year, "sem": semester}).fetchall()
        
        print(f"\nOfferings for {prof[0]}, {prof[1]} (ID={professor_id}) - AY{academic_year} Sem{semester}")
        print("=" * 70)
        print(f"{'Offering':>8} | {'Course':<10} | {'Section':<10} | {'Lec Hrs':>7} | {'Lab Hrs':>7} | {'Slots':>6}")
        print("-" * 70)
        
        total_slots = 0
        for row in rows:
            oid, code, sec, lec_h, lab_h, slots = row
            total_slots += slots
            print(f"{oid:>8} | {code:<10} | {sec:<10} | {lec_h:>7} | {lab_h:>7} | {slots:>6}")
        
        print("-" * 70)
        print(f"Total: {len(rows)} offerings, {total_slots} slots (HC7/HC8 capacity: 36)")
        if total_slots > 36:
            print(f"⚠️  OVERLOAD by {total_slots - 36} slots - need to reassign offerings!")


def reassign_offerings(engine, from_professor: int, to_professor: int, 
                       offering_ids: list[int] = None, count: int = None,
                       academic_year: int = 2025, semester: int = 1,
                       dry_run: bool = True):
    """Reassign offerings from one professor to another."""
    with engine.connect() as conn:
        # Validate professors exist
        from_prof = conn.execute(text(
            "SELECT last_name, first_name FROM professors WHERE professor_id = :pid"
        ), {"pid": from_professor}).fetchone()
        
        to_prof = conn.execute(text(
            "SELECT last_name, first_name FROM professors WHERE professor_id = :pid"
        ), {"pid": to_professor}).fetchone()
        
        if not from_prof:
            print(f"Error: Source professor {from_professor} not found.")
            return False
        if not to_prof:
            print(f"Error: Target professor {to_professor} not found.")
            return False
        
        # Get offerings to reassign
        if offering_ids:
            rows = conn.execute(text("""
                SELECT co.offering_id, c.course_code, co.section_id,
                       CASE WHEN c.lecture_hours > 0 THEN 1 ELSE 0 END + 
                       2 * CASE WHEN c.lab_hours > 0 THEN 1 ELSE 0 END as slots
                FROM course_offerings co
                JOIN courses c ON co.course_id = c.course_id
                WHERE co.offering_id IN :oids
                  AND co.professor_id = :pid
                  AND co.academic_year = :ay
                  AND co.semester = :sem
            """), {"oids": tuple(offering_ids), "pid": from_professor, 
                   "ay": academic_year, "sem": semester}).fetchall()
        elif count:
            # Auto-select offerings with highest slot usage
            rows = conn.execute(text("""
                SELECT co.offering_id, c.course_code, co.section_id,
                       CASE WHEN c.lecture_hours > 0 THEN 1 ELSE 0 END + 
                       2 * CASE WHEN c.lab_hours > 0 THEN 1 ELSE 0 END as slots
                FROM course_offerings co
                JOIN courses c ON co.course_id = c.course_id
                WHERE co.professor_id = :pid
                  AND co.academic_year = :ay
                  AND co.semester = :sem
                ORDER BY slots DESC
                LIMIT :cnt
            """), {"pid": from_professor, "ay": academic_year, 
                   "sem": semester, "cnt": count}).fetchall()
        else:
            print("Error: Must specify --offerings or --count")
            return False
        
        if not rows:
            print("No matching offerings found to reassign.")
            return False
        
        total_slots = sum(r[3] for r in rows)
        
        print(f"\n{'DRY RUN - ' if dry_run else ''}Reassigning offerings:")
        print(f"  From: {from_prof[0]}, {from_prof[1]} (ID={from_professor})")
        print(f"  To:   {to_prof[0]}, {to_prof[1]} (ID={to_professor})")
        print(f"\nOfferings to reassign:")
        for oid, code, sec, slots in rows:
            print(f"  - Offering {oid}: {code} ({sec}) - {slots} slots")
        print(f"\nTotal slots being moved: {total_slots}")
        
        if dry_run:
            print("\n⚠️  DRY RUN - No changes made. Use --execute to apply changes.")
            return True
        
        # Perform the reassignment
        oids = [r[0] for r in rows]
        result = conn.execute(text("""
            UPDATE course_offerings 
            SET professor_id = :to_pid, updated_at = NOW()
            WHERE offering_id IN :oids
        """), {"to_pid": to_professor, "oids": tuple(oids)})
        conn.commit()
        
        print(f"\n✅ Successfully reassigned {result.rowcount} offerings!")
        return True


def main():
    parser = argparse.ArgumentParser(description="Reassign professor offerings")
    parser.add_argument("--show-loads", action="store_true", 
                        help="Show all professor loads")
    parser.add_argument("--show-professor", type=int, 
                        help="Show offerings for specific professor ID")
    parser.add_argument("--from-professor", type=int, 
                        help="Source professor ID")
    parser.add_argument("--to-professor", type=int, 
                        help="Target professor ID")
    parser.add_argument("--offerings", type=str, 
                        help="Comma-separated offering IDs to reassign")
    parser.add_argument("--count", type=int, 
                        help="Auto-select N offerings with highest slot usage")
    parser.add_argument("--academic-year", type=int, default=2025,
                        help="Academic year (default: 2025)")
    parser.add_argument("--semester", type=int, default=1,
                        help="Semester (default: 1)")
    parser.add_argument("--execute", action="store_true",
                        help="Actually perform the reassignment (default is dry-run)")
    
    args = parser.parse_args()
    engine = get_engine()
    
    if args.show_loads:
        show_professor_loads(engine, args.academic_year, args.semester)
    elif args.show_professor:
        show_professor_offerings(engine, args.show_professor, 
                                 args.academic_year, args.semester)
    elif args.from_professor and args.to_professor:
        offering_ids = None
        if args.offerings:
            offering_ids = [int(x.strip()) for x in args.offerings.split(",")]
        
        reassign_offerings(
            engine,
            from_professor=args.from_professor,
            to_professor=args.to_professor,
            offering_ids=offering_ids,
            count=args.count,
            academic_year=args.academic_year,
            semester=args.semester,
            dry_run=not args.execute
        )
    else:
        parser.print_help()
        print("\nExamples:")
        print("  python reassign_professor_offerings.py --show-loads")
        print("  python reassign_professor_offerings.py --show-professor 6")
        print("  python reassign_professor_offerings.py --from-professor 6 --to-professor 10 --count 1")
        print("  python reassign_professor_offerings.py --from-professor 6 --to-professor 10 --offerings 37,51 --execute")


if __name__ == "__main__":
    main()
