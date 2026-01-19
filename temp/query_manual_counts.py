import pymysql

conn = pymysql.connect(host='127.0.0.1', port=3307, user='root', password='password', database='scheduling_system')
try:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM generated_schedules gs
            JOIN course_offerings co ON co.offering_id = gs.offering_id
            WHERE gs.schedule_source = 'manual'
              AND co.academic_year = 2025
              AND co.semester = 1
            """
        )
        print('manual_rows_2025S1=', cur.fetchone()[0])

        cur.execute(
            """
            SELECT COUNT(*)
            FROM manual_schedule_uploads
            WHERE academic_year = 2025
              AND semester = 1
            """
        )
        print('manual_uploads_2025S1=', cur.fetchone()[0])
finally:
    conn.close()
