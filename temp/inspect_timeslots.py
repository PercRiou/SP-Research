import json
import urllib.request


def main() -> None:
    with urllib.request.urlopen("http://localhost:8000/api/timeslots?limit=2000&is_blocked=false") as resp:
        data = json.load(resp)

    by_day: dict[str, list[dict]] = {}
    for t in data:
        by_day.setdefault(t["day_of_week"], []).append(t)

    chainable: dict[float, int] = {}
    adjacent_any: list[tuple[dict, dict]] = []
    for arr in by_day.values():
        # Map start_time -> all timeslots that start at that time.
        start_map: dict[str, list[dict]] = {}
        for t in arr:
            start_map.setdefault(t["start_time"], []).append(t)

        for a in arr:
            for b in start_map.get(a["end_time"], []):
                adjacent_any.append((a, b))
                if abs(float(a["duration_hours"]) - float(b["duration_hours"])) < 1e-9:
                    d = round(float(a["duration_hours"]), 6)
                    chainable[d] = chainable.get(d, 0) + 1

    durations = sorted({round(float(t["duration_hours"]), 6) for t in data})
    base = min(chainable) if chainable else min(durations)

    print("durations:", durations)
    print("chainable_pairs:", dict(sorted(chainable.items())))
    print("adjacent_any_pairs:", len(adjacent_any))
    for a, b in adjacent_any[:10]:
        print(
            f"{a['day_of_week']} {a['start_time']}-{a['end_time']} ({a['duration_hours']}) -> "
            f"{b['start_time']}-{b['end_time']} ({b['duration_hours']})"
        )
    print("base_slot_hours:", base)

    monday = by_day.get("Monday", [])
    monday.sort(key=lambda x: x["start_time"])
    print("\nMonday sample:")
    for t in monday[:25]:
        print(f"  {t['start_time']}-{t['end_time']} ({t['duration_hours']})")


if __name__ == "__main__":
    main()
