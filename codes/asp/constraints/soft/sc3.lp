% ========================================
% SC3: ROOM AVAILABILITY SOFT CONSTRAINT
% ========================================
% Preference: Assign courses to rooms when available (especially for labs)

% Violation: Assign to room outside availability
% (Note: hard constraints already ensure room_avail, so this is minimal)
% SC3 can be used to prefer certain rooms or custodian preferences

% For now, SC3 is a placeholder for future room preference optimization
% E.g., prefer using less-occupied rooms, prefer specific facilities, etc.

% Placeholder: no violation counting for now
sc3_total_violations(0).
