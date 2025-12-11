#!/usr/bin/env python3
"""
Format ASP scheduling output to CSV
Converts Clingo JSON output to readable CSV format
"""

import json
import csv
import sys
import re
from pathlib import Path


def parse_assigned(assigned_str):
    """Parse assigned(course, day, period, room) string."""
    match = re.match(r'assigned\(([^,]+),([^,]+),(\d+),([^)]+)\)', assigned_str)
    if match:
        return {
            'course': match.group(1),
            'day': match.group(2),
            'period': int(match.group(3)),
            'room': match.group(4),
            'prof': None
        }
    return None


def parse_assignment_with_prof(prof_str):
    """Parse assignment_with_prof(course, day, period, room, prof) string."""
    match = re.match(r'assignment_with_prof\(([^,]+),([^,]+),(\d+),([^,]+),([^)]+)\)', prof_str)
    if match:
        return {
            'course': match.group(1),
            'day': match.group(2),
            'period': int(match.group(3)),
            'room': match.group(4),
            'prof': match.group(5)
        }
    return None


def json_to_csv(json_file, csv_file):
    """Convert JSON output to CSV."""
    try:
        with open(json_file, 'r') as f:
            data = json.load(f)
        
        # Extract assignments from witnesses
        assignments = []
        if 'Call' in data and len(data['Call']) > 0:
            call = data['Call'][0]
            if 'Witnesses' in call and len(call['Witnesses']) > 0:
                witness = call['Witnesses'][-1]  # Get last (best) witness
                values = witness.get('Value', [])
                
                # First pass: try to parse assignment_with_prof
                prof_assignments = {}
                for val in values:
                    parsed = parse_assignment_with_prof(val)
                    if parsed:
                        prof_assignments[parsed['course']] = parsed
                
                # Second pass: parse assigned and merge with professor info
                for val in values:
                    parsed = parse_assigned(val)
                    if parsed:
                        # Look up professor if available
                        if parsed['course'] in prof_assignments:
                            parsed['prof'] = prof_assignments[parsed['course']]['prof']
                        assignments.append(parsed)
        
        # Sort by day and period
        day_order = {'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4, 'friday': 5}
        assignments.sort(key=lambda x: (day_order.get(x['day'], 99), x['period']))
        
        # Write to CSV
        with open(csv_file, 'w', newline='') as f:
            if assignments:
                fieldnames = ['course', 'day', 'period', 'room', 'prof']
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(assignments)
                return len(assignments)
            else:
                print("No assignments found in JSON output.")
                return 0
    
    except FileNotFoundError:
        print(f"Error: File {json_file} not found.")
        return 0
    except json.JSONDecodeError:
        print(f"Error: Invalid JSON in {json_file}.")
        return 0
    except Exception as e:
        print(f"Error: {e}")
        return 0


def text_to_csv(text_file, csv_file):
    """Convert text output to CSV (fallback method)."""
    try:
        with open(text_file, 'r') as f:
            content = f.read()
        
        # First, find all assignment_with_prof patterns for professor info
        prof_pattern = r'assignment_with_prof\(([^,]+),([^,]+),(\d+),([^,]+),([^)]+)\)'
        prof_matches = re.findall(prof_pattern, content)
        
        prof_map = {}
        for match in prof_matches:
            course = match[0]
            prof = match[4]
            prof_map[course] = prof
        
        # Find all assigned(...) patterns
        pattern = r'assigned\(([^,]+),([^,]+),(\d+),([^)]+)\)'
        matches = re.findall(pattern, content)
        
        if not matches:
            print("No assignments found in text output.")
            return 0
        
        # Create assignment list
        assignments = []
        for match in matches:
            course = match[0]
            assignments.append({
                'course': course,
                'day': match[1],
                'period': int(match[2]),
                'room': match[3],
                'prof': prof_map.get(course, None)
            })
        
        # Sort by day and period
        day_order = {'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4, 'friday': 5}
        assignments.sort(key=lambda x: (day_order.get(x['day'], 99), x['period']))
        
        # Write to CSV
        with open(csv_file, 'w', newline='') as f:
            fieldnames = ['course', 'day', 'period', 'room', 'prof']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(assignments)
            return len(assignments)
        with open(csv_file, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['course', 'day', 'period', 'room'])
            writer.writeheader()
            writer.writerows(assignments)
            return len(assignments)
    
    except FileNotFoundError:
        print(f"Error: File {text_file} not found.")
        return 0
    except Exception as e:
        print(f"Error: {e}")
        return 0


def main():
    # Default paths
    output_dir = Path('output')
    json_file = output_dir / 'schedule_output.json'
    text_file = output_dir / 'schedule_output.txt'
    csv_file = output_dir / 'schedule.csv'
    
    # Try JSON first, then text
    count = 0
    if json_file.exists():
        print(f"Converting {json_file} to CSV...")
        count = json_to_csv(json_file, csv_file)
    elif text_file.exists():
        print(f"Converting {text_file} to CSV...")
        count = text_to_csv(text_file, csv_file)
    else:
        print("Error: No output file found (schedule_output.json or schedule_output.txt)")
        return 1
    
    if count > 0:
        print(f"✓ Successfully created {csv_file}")
        print(f"  {count} course assignments written")
        return 0
    else:
        print("✗ Failed to create CSV file")
        return 1


if __name__ == '__main__':
    sys.exit(main())
