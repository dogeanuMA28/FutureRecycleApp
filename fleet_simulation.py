"""Deterministic fleet scenarios on a fictional city street network."""
from heapq import heappop, heappush

from PySide6.QtCore import QObject, Slot


POINTS = {
    "Depot": (0, 0), "Library": (1, 0), "North Gate": (2, 0),
    "West Gate": (0, 1), "Junction": (1, 1), "Market": (2, 1),
    "Park": (0, 2), "South Gate": (1, 2), "East Yard": (2, 2),
}
LOADS = {"Library": 55, "Market": 60, "Park": 35}
TRUCK_CAPACITY = 100


def road_key(a, b):
    return tuple(sorted((a, b)))


def grid_distance(a, b):
    ax, ay = POINTS[a]
    bx, by = POINTS[b]
    return abs(ax - bx) + abs(ay - by)


ROADS = {road_key(a, b): 2 for a in POINTS for b in POINTS if grid_distance(a, b) == 1}
ROADS[road_key("West Gate", "Park")] = 3
ROADS[road_key("Junction", "South Gate")] = 5


def shortest_path(start, goal, closed=None, traffic=None):
    """A* with Manhattan distance times the minimum street travel time."""
    traffic = traffic or {}
    queue = [(2 * grid_distance(start, goal), 0, start, [start])]
    best = {start: 0}
    while queue:
        _, minutes, current, path = heappop(queue)
        if minutes != best[current]:
            continue
        if current == goal:
            return minutes, path
        for edge, normal_cost in ROADS.items():
            if edge == closed or current not in edge:
                continue
            neighbor = edge[1] if edge[0] == current else edge[0]
            cost = minutes + normal_cost + traffic.get(edge, 0)
            if cost < best.get(neighbor, float("inf")):
                best[neighbor] = cost
                heappush(queue, (cost + 2 * grid_distance(neighbor, goal), cost,
                                 neighbor, path + [neighbor]))
    raise ValueError(f"No route from {start} to {goal}")


def nearest_stop(start, stops):
    return min(stops, key=lambda stop: (shortest_path(start, stop)[0], stop))


def frame(event, *, path=(), closed=(), trucks=None, details=(), jobs=None):
    return {
        "event": event,
        "path": list(path),
        "closed": list(closed),
        "trucks": trucks or {},
        "details": list(details),
        "jobs": [{"station": stop, "status": status} for stop, status in (jobs or {}).items()],
    }


def capacity_demo():
    jobs = dict.fromkeys(LOADS, "Pending")
    location, load = "Depot", 0
    yield frame("Truck A leaves the depot empty.", trucks={"A": location},
                details=["Load 0 / 100 kg"], jobs=jobs)
    while "Pending" in jobs.values():
        pending = [stop for stop in jobs if jobs[stop] == "Pending"]
        fits = [stop for stop in pending if load + LOADS[stop] <= TRUCK_CAPACITY]
        if not fits:
            minutes, path = shortest_path(location, "Depot")
            yield frame("No remaining pickup fits. Truck A unloads at the depot.",
                        path=path, trucks={"A": "Depot"},
                        details=[f"Load {load} → 0 / 100 kg", f"Depot trip {minutes} min"], jobs=jobs)
            location, load = "Depot", 0
            continue
        stop = nearest_stop(location, fits)
        minutes, path = shortest_path(location, stop)
        load += LOADS[stop]
        location = stop
        jobs[stop] = "Completed"
        yield frame(f"Truck A collects {LOADS[stop]} kg at {stop}.", path=path,
                    trucks={"A": stop}, details=[f"Load {load} / 100 kg", f"Trip {minutes} min"], jobs=jobs)


def traffic_demo():
    jobs = {"Market": "Pending", "Park": "Pending"}
    location = "Depot"
    initial_minutes, initial_path = shortest_path(location, "Market")
    yield frame("Truck A plans a route to Market, then Park.", path=initial_path,
                trucks={"A": location}, details=[f"Original Market ETA {initial_minutes} min"], jobs=jobs)
    closed = road_key(initial_path[0], initial_path[1])
    traffic = {road_key("Junction", "Market"): 4}
    reroute_minutes, alternate = shortest_path(location, "Market", closed, traffic)
    yield frame(f"{closed[0]} ↔ {closed[1]} closes. Truck A recalculates its route.",
                path=alternate, closed=closed, trucks={"A": location},
                details=[f"Market ETA {initial_minutes} → {reroute_minutes} min",
                         "Junction ↔ Market: +4 min traffic"], jobs=jobs)
    for stop in jobs:
        minutes, path = shortest_path(location, stop, closed, traffic)
        location = stop
        jobs[stop] = "Completed"
        yield frame(f"Truck A reaches {stop} by the alternate route.", path=path, closed=closed,
                    trucks={"A": stop}, details=[f"Trip {minutes} min"], jobs=jobs)


def event_day_demo():
    fills = {"Library": 50, "Market": 40, "Park": 42}
    normal_rates = {"Library": 5, "Market": 4, "Park": 4}
    event_rates = {stop: rate * (3 if stop in ("Market", "Park") else 1)
                   for stop, rate in normal_rates.items()}

    def prioritize(rates):
        ranking = []
        for stop, fill in fills.items():
            heappush(ranking, ((100 - fill) / rates[stop], stop))
        return [heappop(ranking) for _ in range(len(ranking))]

    def snapshot(event, rates, scheduled=False):
        ranking = prioritize(rates)
        jobs = {}
        details = []
        for index, (hours, stop) in enumerate(ranking, start=1):
            details.append(f"{stop} · {fills[stop]}% full · {rates[stop]}%/h · full in {hours:.1f} h")
            jobs[stop] = f"{index}. Scheduled" if scheduled else "Monitoring"
        return frame(event, details=details, jobs=jobs)

    yield snapshot("Before the event, Library is forecast to fill first.", normal_rates)
    for hour in range(1, 4):
        for stop in fills:
            fills[stop] = min(100, fills[stop] + event_rates[stop])
        yield snapshot(f"Event hour {hour}. Market and Park are filling three times faster.", event_rates)
    yield snapshot("Dispatch schedules pickups by the shortest time to overflow.", event_rates, scheduled=True)


def breakdown_demo():
    jobs = dict.fromkeys(LOADS, "Truck A · Pending")
    trucks = {"A": "Depot", "B": "East Yard", "C": "Junction", "D": "Park"}
    yield frame("Truck A is assigned all three pickups.", trucks=dict(trucks), jobs=jobs)
    jobs["Library"] = "Completed"
    trucks["A"] = "Library"
    yield frame("Truck A completes the Library pickup.", path=shortest_path("Depot", "Library")[1],
                trucks=dict(trucks), jobs=jobs)

    remaining = [stop for stop, status in jobs.items() if status != "Completed"]
    remaining_load = sum(LOADS[stop] for stop in remaining)
    availability = {"B": 100, "C": 60, "D": 100}
    candidates = [(shortest_path(trucks[truck], trucks["A"])[0], truck, free)
                  for truck, free in availability.items()]
    minutes, replacement, free = min(row for row in candidates if row[2] >= remaining_load)
    for stop in remaining:
        jobs[stop] = "Awaiting reassignment"
    ticket = "Fleet maintenance FLEET-001 · Open · Truck A breakdown"
    yield frame("Truck A breaks down at Library. A fleet maintenance ticket opens.",
                trucks=dict(trucks), details=[ticket, f"Uncollected load {remaining_load} kg"], jobs=jobs)

    for stop in remaining:
        jobs[stop] = f"Truck {replacement} · Pending"
    yield frame(f"Dispatch reassigns the unfinished pickups to Truck {replacement}.",
                trucks=dict(trucks), jobs=jobs,
                details=[ticket, f"Truck {replacement}: {free} kg free · {minutes} min to breakdown",
                         *[f"Truck {truck}: {capacity} kg free · {eta} min"
                           for eta, truck, capacity in sorted(candidates) if truck != replacement]])
    while remaining:
        location = trucks[replacement]
        stop = nearest_stop(location, remaining)
        remaining.remove(stop)
        _, path = shortest_path(location, stop)
        trucks[replacement] = stop
        jobs[stop] = f"Truck {replacement} · Completed"
        yield frame(f"Truck {replacement} completes the {stop} pickup.", path=path,
                    trucks=dict(trucks), details=[ticket], jobs=jobs)


SCENARIOS = {
    "Truck Capacity": capacity_demo,
    "Road Closure": traffic_demo,
    "Event-Day Demand": event_day_demo,
    "Truck Breakdown": breakdown_demo,
}


class FleetSimulation(QObject):
    @Slot(str, result="QVariantMap")
    def scenario(self, name):
        if name not in SCENARIOS:
            return {}
        return {
            "nodes": [{"name": name, "x": x, "y": y,
                       "stop": name in LOADS or name == "Depot"} for name, (x, y) in POINTS.items()],
            "roads": [list(edge) for edge in sorted(ROADS)],
            "frames": list(SCENARIOS[name]()),
        }
