import json
import urllib.request


def get(url: str):
    with urllib.request.urlopen(url) as resp:
        return json.load(resp)


def main() -> None:
    timeslots = get("http://localhost:8000/api/timeslots?limit=2000&is_blocked=false")

    # Build adjacency pairs like shared._build_adjacent_timeslot_pairs
    by_day: dict[str, list[dict]] = {}
    for t in timeslots:
        by_day.setdefault(t["day_of_week"], []).append(t)

    adjacent_next: dict[int, set[int]] = {}
    ts_by_id: dict[int, dict] = {int(t["timeslot_id"]): t for t in timeslots}

    for day, day_ts in by_day.items():
        start_map: dict[str, list[dict]] = {}
        for t in day_ts:
            start_map.setdefault(t["start_time"], []).append(t)

        for t1 in day_ts:
            t1_id = int(t1["timeslot_id"])
            for t2 in start_map.get(t1["end_time"], []):
                adjacent_next.setdefault(t1_id, set()).add(int(t2["timeslot_id"]))

    # Compute base_slot_hours like ASP solver
    def near(a: float, b: float, tol: float = 1e-6) -> bool:
        return abs(a - b) <= tol

    chainable: set[float] = set()
    for t1, nexts in adjacent_next.items():
        for t2 in nexts:
            d1 = float(ts_by_id[t1]["duration_hours"])
            d2 = float(ts_by_id[t2]["duration_hours"])
            if d1 > 0 and d2 > 0 and near(d1, d2):
                chainable.add(round(d1, 6))

    durations = [float(t["duration_hours"]) for t in timeslots if float(t["duration_hours"]) > 0]
    base_slot_hours = min(chainable) if chainable else min(durations)

    req_h = 2.0 * float(base_slot_hours)  # 4-unit lecture block in ASP code

    feasible_starts = []
    for t in timeslots:
        ts_id = int(t["timeslot_id"])
        ts_dur = float(t["duration_hours"])
        needs_double = req_h >= (2.0 * base_slot_hours - 1e-6)
        if needs_double:
            if abs(ts_dur - base_slot_hours) > 0.01:
                continue
            if ts_id not in adjacent_next:
                continue
        else:
            if abs(ts_dur - req_h) > 0.01:
                continue
        feasible_starts.append(ts_id)

    print(f"base_slot_hours={base_slot_hours}")
    print(f"req_h={req_h}")
    print(f"adjacent_next keys={len(adjacent_next)}")
    print(f"feasible_start_count={len(feasible_starts)}")


if __name__ == "__main__":
    main()
