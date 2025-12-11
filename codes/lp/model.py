"""
LP Model for Class Scheduling
With hard and soft constraints
"""

import pulp as lp
from data import courses, professors, rooms, timeslots
from constraints.hard_constraints import add_hard_constraints
from constraints.soft_constraints import change_objective_to_minimize_violations


def build_model():
    """Build LP model with hard and soft constraints"""
    
    # Create the LP problem
    # Now we minimize violations (hard constraints must be satisfied)
    model = lp.LpProblem("ClassScheduling_WithConstraints", sense=lp.LpMinimize)
    
    # Decision Variables
    # x[c][p][r][t] = 1 if course c is assigned to professor p, room r, timeslot t
    # 0 otherwise
    x = {}
    for c in courses:
        for p in professors:
            for r in rooms:
                for t in timeslots:
                    var_name = f"x_{c['id']}_{p['id']}_{r['id']}_{t['id']}"
                    x[(c['id'], p['id'], r['id'], t['id'])] = lp.LpVariable(var_name, cat=lp.LpBinary)
    
    print(f"Created {len(x)} decision variables")
    
    # Add Hard Constraints (must be satisfied)
    add_hard_constraints(model, x, courses, professors, rooms, timeslots)
    
    # Add Soft Constraints (minimize violations)
    change_objective_to_minimize_violations(model, x, courses, professors, rooms, timeslots)
    
    print(f"Total constraints in model: {len(model.constraints)}")
    
    return model, x


def solve_model(model):
    """Solve the LP model"""
    print("\nSolving the model...")
    status = model.solve(lp.PULP_CBC_CMD(msg=False))
    
    print(f"Status: {lp.LpStatus[status]}")
    print(f"Objective Value: {lp.value(model.objective)}")
    
    return status


def display_solution(model, x):
    """Display the solution"""
    print("\n--- SOLUTION ---")
    
    # Count assignments
    assignments = 0
    schedule = {}  # Group by course
    
    for key, var in x.items():
        if var.value() == 1:
            c_id, p_id, r_id, t_id = key
            assignments += 1
            
            # Get names from data
            course_name = next(c['name'] for c in courses if c['id'] == c_id)
            prof_name = next(p['name'] for p in professors if p['id'] == p_id)
            room_name = next(r['name'] for r in rooms if r['id'] == r_id)
            timeslot_info = next(t for t in timeslots if t['id'] == t_id)
            slot_str = f"{timeslot_info['day']} {timeslot_info['start_time']}-{timeslot_info['end_time']}"
            
            if c_id not in schedule:
                schedule[c_id] = []
            schedule[c_id].append({
                'course': course_name,
                'prof': prof_name,
                'room': room_name,
                'time': slot_str
            })
    
    # Print organized schedule
    for c_id in sorted(schedule.keys()):
        print(f"\n{schedule[c_id][0]['course']}:")
        for slot in schedule[c_id]:
            print(f"  -> Prof: {slot['prof']:15} | Room: {slot['room']:20} | {slot['time']}")
    
    print(f"\n✓ Total Assignments: {assignments}")
    print(f"✓ Total Cost (violations): {lp.value(model.objective):.2f}")


if __name__ == "__main__":
    model, x = build_model()
    status = solve_model(model)
    
    if status == lp.LpStatusOptimal:
        display_solution(model, x)
    else:
        print("Could not find optimal solution")
