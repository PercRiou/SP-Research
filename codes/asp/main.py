"""
Main runner script for ASP Class Scheduling
Executes the scheduling solver and formats output
"""

import os
import sys
from format_output import run_scheduling_asp


def main():
    """Main entry point"""
    
    # Get the script directory
    script_dir = os.path.dirname(os.path.abspath(__file__))
    lp_file = os.path.join(script_dir, 'scheduling.lp')
    
    # Check if LP file exists
    if not os.path.exists(lp_file):
        print(f"Error: {lp_file} not found")
        sys.exit(1)
    
    # Run scheduling
    formatter, json_path, csv_path = run_scheduling_asp(lp_file, output_format='both')
    
    if formatter is None:
        print("\nScheduling failed!")
        sys.exit(1)
    
    # Read metadata from JSON output to display stats
    import json
    stats_info = ""
    if json_path and os.path.exists(json_path):
        with open(json_path, 'r') as f:
            data = json.load(f)
            meta = data.get("metadata", {})
            solver_time = meta.get("solver_time_seconds", "N/A")
            models = meta.get("models_found", "N/A")
            status = meta.get("status", "N/A")
            satisfiable = meta.get("satisfiable", "N/A")
            stats_info = f"\nSolver Statistics:\n  Time: {solver_time}s\n  Models Found: {models}\n  Status: {status}\n  Satisfiable: {satisfiable}"
    
    print("\n" + "=" * 80)
    print("SUCCESS: Scheduling completed!")
    print("=" * 80)
    
    if json_path:
        print(f"JSON output: {json_path}")
    if csv_path:
        print(f"CSV output: {csv_path}")
    
    if stats_info:
        print(stats_info)


if __name__ == "__main__":
    main()
