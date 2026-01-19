from sqlalchemy import text
import os
import sys

# Add backend directory to path
current_dir = os.path.dirname(os.path.abspath(__file__)) if '__file__' in locals() else os.getcwd()
backend_path = os.path.join(current_dir, '..') if 'backend' in current_dir else os.path.join(os.getcwd(), 'backend')
sys.path.append(backend_path)

from app.database import engine

def inspect_timeslots():
    with engine.connect() as conn:
        print("--- Timeslot Durations ---")
        try:
            # Check for duration_hours column (it might count duration as float)
            query = text("SELECT duration_hours, count(*) as cnt FROM timeslots GROUP BY duration_hours")
            result = conn.execute(query).fetchall()
            for row in result:
                print(f"Duration: {row[0]} hours, Count: {row[1]}")
        except Exception as e:
             print(f"Error querying durations: {e}")

        print("\n--- Day of Week Distribution ---")
        try:
            query = text("SELECT day_of_week, count(*) as cnt FROM timeslots GROUP BY day_of_week")
            result = conn.execute(query).fetchall()
            for row in result:
                print(f"Day: {row[0]}, Count: {row[1]}")
        except Exception as e:
            print(f"Error querying days: {e}")

        print("\n--- Monday Timeslots (Connectivity Check) ---")
        try:
            # Select Monday slots ordered by start_time
            query = text("SELECT timeslot_id, start_time, end_time FROM timeslots WHERE day_of_week = 'Monday' ORDER BY start_time")
            result = conn.execute(query).fetchall()
            
            slots = []
            for row in result:
                # Convert string times to objects or keep strings for comparison
                slots.append({'id': row[0], 'start': str(row[1]), 'end': str(row[2])})
                print(f"ID: {row[0]}, Start: {row[1]}, End: {row[2]}")
            
            print("\n--- Checking Connectivity ---")
            connections = 0
            for i in range(len(slots)):
                s1 = slots[i]
                connected = False
                for j in range(len(slots)):
                    if i == j: continue
                    s2 = slots[j]
                    if s1['end'] == s2['start']:
                        # print(f"  Gapless: Slot {s1['id']} ({s1['end']}) -> Slot {s2['id']} ({s2['start']})")
                        connected = True
                        connections += 1
                if not connected:
                     # Only print disconnected if it's not the last slot of the day (19:30 or 21:00)
                     if not s1['end'].startswith("21:00") and not s1['end'].startswith("19:30"):
                        print(f"  Disconnected End: Slot {s1['id']} ends at {s1['end']} - no start match found.")
            
            print(f"Total connections found: {connections}")
            
        except Exception as e:
            print(f"Error checking connectivity: {e}")

if __name__ == "__main__":
    inspect_timeslots()

