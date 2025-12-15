"""
Output functions for LP scheduling results
Export solutions to CSV format
"""

import csv
import os
from datetime import datetime


def export_to_csv(x, courses, professors, rooms, timeslots, output_path=None):
    """
    Export the LP solution to a CSV file.
    
    Args:
        x: decision variables dict {(c, p, r, t): LpVariable}
        courses, professors, rooms, timeslots: data lists
        output_path: path to save CSV (default: output/schedule.csv)
    
    Returns:
        str: path to saved file
    """
    
    if output_path is None:
        # Default output path
        output_dir = os.path.join(os.path.dirname(__file__), 'output')
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, 'schedule.csv')
    
    # Collect schedule data
    schedule_data = []
    
    for key, var in x.items():
        if var.value() == 1:
            c_id, p_id, r_id, t_id = key
            
            # Get full data
            course = next(c for c in courses if c['id'] == c_id)
            professor = next(p for p in professors if p['id'] == p_id)
            room = next(r for r in rooms if r['id'] == r_id)
            timeslot = next(t for t in timeslots if t['id'] == t_id)
            
            # Determine course type
            course_type = 'Lab' if course.get('is_lab', False) else 'Lecture'
            
            schedule_data.append({
                'course': course['name'],
                'course_id': course['id'],
                'units': course.get('unit', 3),
                'section': course.get('section', '1'),
                'semester': course.get('semester', '1st Semester'),
                'day': timeslot['day'],
                'time': f"{timeslot['start_time']}-{timeslot['end_time']}",
                'start_time': timeslot['start_time'],
                'end_time': timeslot['end_time'],
                'room': room['name'],
                'room_id': room['id'],
                'professor': professor['name'],
                'professor_id': professor['id'],
                'type': course_type,
            })
    
    # Sort by day, then time, then course
    day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    schedule_data.sort(key=lambda x: (
        day_order.index(x['day']) if x['day'] in day_order else 99,
        x['time'],
        x['course']
    ))
    
    # Write to CSV
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        fieldnames = ['course_id', 'course_name', 'units', 'section', 'professor', 'room', 'semester', 'day', 'start_time', 'end_time', 'type', 'source']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        
        writer.writeheader()
        for row in schedule_data:
            writer.writerow({
                'course_id': row['course_id'],
                'course_name': row['course'],
                'units': row.get('units', 3),
                'section': row.get('section', '1'),
                'professor': row['professor'],
                'room': row['room'],
                'semester': row.get('semester', '1st Semester'),
                'day': row['day'],
                'start_time': row['start_time'],
                'end_time': row['end_time'],
                'type': row.get('type', 'Lecture'),
                'source': 'automated',
            })
    
    return output_path


def export_detailed_csv(x, courses, professors, rooms, timeslots, output_path=None):
    """
    Export detailed schedule with IDs and additional info.
    
    Args:
        x: decision variables dict
        courses, professors, rooms, timeslots: data lists
        output_path: path to save CSV (default: output/schedule_detailed.csv)
    
    Returns:
        str: path to saved file
    """
    
    if output_path is None:
        output_dir = os.path.join(os.path.dirname(__file__), 'output')
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, 'schedule_detailed.csv')
    
    schedule_data = []
    
    for key, var in x.items():
        if var.value() == 1:
            c_id, p_id, r_id, t_id = key
            
            course = next(c for c in courses if c['id'] == c_id)
            professor = next(p for p in professors if p['id'] == p_id)
            room = next(r for r in rooms if r['id'] == r_id)
            timeslot = next(t for t in timeslots if t['id'] == t_id)
            
            schedule_data.append({
                'course_id': course['id'],
                'course_name': course['name'],
                'units': course.get('unit', 'N/A'),
                'is_lab': 'Yes' if course.get('is_lab', False) else 'No',
                'expected_students': course.get('expected_students', 'N/A'),
                'professor_id': professor['id'],
                'professor_name': professor['name'],
                'department': professor.get('department', 'N/A'),
                'room_id': room['id'],
                'room_name': room['name'],
                'room_capacity': room.get('capacity', 'N/A'),
                'room_type': room.get('type', 'N/A'),
                'day': timeslot['day'],
                'start_time': timeslot['start_time'],
                'end_time': timeslot['end_time'],
            })
    
    # Sort by day, then time
    day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    schedule_data.sort(key=lambda x: (
        day_order.index(x['day']) if x['day'] in day_order else 99,
        x['start_time'],
        x['course_name']
    ))
    
    # Write to CSV
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        if schedule_data:
            fieldnames = list(schedule_data[0].keys())
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(schedule_data)
    
    return output_path


def export_summary(model, x, courses, professors, rooms, timeslots, output_path=None):
    """
    Export summary statistics to a text file.
    
    Args:
        model: LpProblem instance
        x: decision variables dict
        courses, professors, rooms, timeslots: data lists
        output_path: path to save file (default: output/summary.txt)
    
    Returns:
        str: path to saved file
    """
    
    if output_path is None:
        output_dir = os.path.join(os.path.dirname(__file__), 'output')
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, 'summary.txt')
    
    # Count assignments
    total_assignments = sum(1 for var in x.values() if var.value() == 1)
    
    # Calculate professor loads
    prof_loads = {}
    for key, var in x.items():
        if var.value() == 1:
            c_id, p_id, r_id, t_id = key
            course = next(c for c in courses if c['id'] == c_id)
            units = course.get('unit', 0)
            
            if p_id not in prof_loads:
                prof_name = next(p['name'] for p in professors if p['id'] == p_id)
                prof_loads[p_id] = {'name': prof_name, 'units': 0, 'courses': 0}
            
            prof_loads[p_id]['units'] += units
            prof_loads[p_id]['courses'] += 1
    
    # Write summary
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("=" * 60 + "\n")
        f.write("SCHEDULING SUMMARY\n")
        f.write("=" * 60 + "\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        
        f.write(f"Total Courses: {len(courses)}\n")
        f.write(f"Total Professors: {len(professors)}\n")
        f.write(f"Total Rooms: {len(rooms)}\n")
        f.write(f"Total Timeslots: {len(timeslots)}\n")
        f.write(f"Total Assignments: {total_assignments}\n")
        f.write(f"Objective Value (violations): {model.objective.value():.2f}\n\n")
        
        f.write("-" * 60 + "\n")
        f.write("PROFESSOR WORKLOADS\n")
        f.write("-" * 60 + "\n")
        for p_id, load in sorted(prof_loads.items(), key=lambda x: x[1]['name']):
            f.write(f"{load['name']:20} | {load['courses']} course(s) | {load['units']} unit(s)\n")
        
        f.write("\n" + "=" * 60 + "\n")
    
    return output_path
