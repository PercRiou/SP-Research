"""
Main entry point for the scheduling LP
Run this script to execute the model
"""

from model import build_model, solve_model, display_solution
from output_formatter import export_to_csv, export_detailed_csv, export_summary
from data import courses, professors, rooms, timeslots
import pulp as lp


def main():
    print("=" * 60)
    print("CLASS SCHEDULING - LINEAR PROGRAMMING MODEL")
    print("=" * 60)
    print("\nBuilding model...")
    
    model, x = build_model()
    status = solve_model(model)
    
    if status == lp.LpStatusOptimal:
        display_solution(model, x)
        
        # Export to CSV files
        print("\n" + "-" * 60)
        print("Exporting results...")
        
        csv_path = export_to_csv(x, courses, professors, rooms, timeslots)
        print(f"✓ Schedule saved: {csv_path}")
        
        detailed_path = export_detailed_csv(x, courses, professors, rooms, timeslots)
        print(f"✓ Detailed schedule saved: {detailed_path}")
        
        summary_path = export_summary(model, x, courses, professors, rooms, timeslots)
        print(f"✓ Summary saved: {summary_path}")
    else:
        print("\nNo optimal solution found.")
    
    print("\n" + "=" * 60)


if __name__ == "__main__":
    main()
