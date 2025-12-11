"""
Soft Constraints for Class Scheduling
These are preferences/objectives to optimize, violations are penalized.

Based on paper Section 3.4.9: Soft Constraint Equations
"""

import pulp as lp


def add_soft_constraints(model, x, courses, professors, rooms, timeslots):
    """
    Add soft constraint penalties to the objective function.
    
    Soft constraints are violations that increase cost (minimize them).
    
    Args:
        model: LpProblem instance
        x: decision variables dict {(c, p, r, t): LpVariable}
        courses, professors, rooms, timeslots: data lists
    
    Returns:
        tuple: (sc1_cost, sc2_cost, sc3_cost) for tracking penalties
    """
    
    print("Adding Soft Constraints...")
    
    # SC1: Prefer professor's preferred timeslots
    print("Adding SC1: Prefer professor's preferred timeslots...")
    sc1_penalty = 0
    for p in professors:
        if 'time_pref' in p and p['time_pref']:
            preferred_times = p['time_pref']
            
            # Penalize assignments outside preferred times
            for c in courses:
                for r in rooms:
                    for t in timeslots:
                        # If timeslot is NOT in preferred list, penalize
                        if t['id'] not in preferred_times:
                            sc1_penalty += 1 * x[(c['id'], p['id'], r['id'], t['id'])]
    
    # SC2: Professor teaching units should not exceed maximum (27 units)
    print("Adding SC2: Respect professor max teaching units...")
    sc2_penalty = 0
    for p in professors:
        max_units = p.get('max_teach_unit', 27)
        
        # Calculate total units assigned to this professor
        total_units = lp.lpSum(
            c.get('unit', 1) * x[(c['id'], p['id'], r['id'], t['id'])]
            for c in courses
            for r in rooms
            for t in timeslots
        )
        
        # If over max, penalize each unit above the limit
        # We use a penalty variable to track excess
        excess_var = lp.LpVariable(f"excess_units_{p['id']}", lowBound=0)
        model += excess_var >= total_units - max_units
        
        sc2_penalty += 10 * excess_var  # Higher weight: teaching overload is bad
    
    # SC3: Respect custodian availability for labs
    print("Adding SC3: Respect custodian availability...")
    sc3_penalty = 0
    if any(r.get('is_lab', False) for r in rooms):
        lab_rooms = [r for r in rooms if r.get('is_lab', False)]
        
        for r in lab_rooms:
            if 'time_avail' in r and r['time_avail']:
                avail_times = r['time_avail']
                
                # Penalize assignments outside available hours
                for c in courses:
                    for p in professors:
                        for t in timeslots:
                            if t['id'] not in avail_times:
                                sc3_penalty += 5 * x[(c['id'], p['id'], r['id'], t['id'])]
    
    # Combine all soft constraint penalties into objective
    # We're now MINIMIZING violations instead of maximizing assignments
    total_soft_penalty = sc1_penalty + sc2_penalty + sc3_penalty
    
    return total_soft_penalty


def change_objective_to_minimize_violations(model, x, courses, professors, rooms, timeslots):
    """
    Change objective from maximizing assignments to minimizing violations.
    
    This is typically used when we have hard constraints.
    The goal becomes: find a feasible solution with minimum soft constraint violations.
    
    Args:
        model: LpProblem instance (should be changed to LpMinimize sense)
        x: decision variables dict
        courses, professors, rooms, timeslots: data lists
    
    Returns:
        None (modifies model in place)
    """
    
    print("Changing objective: Minimize soft constraint violations...")
    
    # Remove old objective
    model.objective = None
    
    # Add new objective
    soft_penalty = add_soft_constraints(model, x, courses, professors, rooms, timeslots)
    
    model += soft_penalty, "Minimize_Violations"
    
    print("✓ Soft constraints added and objective updated")
