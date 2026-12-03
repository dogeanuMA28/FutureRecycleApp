"""Run timed station emergencies and pickup routes on the dashboard's Qt event loop."""
import math
import random
import time
import unicodedata
from collections import defaultdict
from datetime import date, timedelta

from PySide6.QtCore import QObject, Property, Qt, QTimer, Signal, Slot

from backend import COLLECTION_ACTIVE, FULL_ALERT_LEVEL, PERIODIC_PICKUP_NOTE, TICKET_ACTIVE


def station_city(station):
    label = station["location"].partition(",")[0].strip().casefold()
    city = "".join(char for char in unicodedata.normalize("NFKD", label)
                   if not unicodedata.combining(char))
    aliases = {"bucuresti": "bucharest", "cluj": "cluj-napoca"}
    return aliases.get(city, city)


def city_groups(stations):
    groups = defaultdict(list)
    for station in stations:
        city = station_city(station)
        if city not in ("", "unknown", "romania"):
            groups[city].append(station)
    return {city: group for city, group in groups.items() if len(group) >= 2}


def haversine_km(a, b):
    lat_a, lat_b = map(math.radians, (a["latitude"], b["latitude"]))
    delta_lon = math.radians(b["longitude"] - a["longitude"])
    chord = math.sin((lat_b - lat_a) / 2) ** 2
    chord += math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(min(1, chord)))


def nearest_neighbor_route(stations):
    remaining = sorted(stations, key=lambda station: station["id"])
    route = remaining[:1]
    remaining = remaining[1:]
    while remaining:
        closest = min(remaining, key=lambda station: haversine_km(route[-1], station))
        route.append(closest)
        remaining.remove(closest)
    return route


class EmergencySimulator(QObject):
    interval_ms = 15_000
    route_interval_ms = 30_000
    refill_interval_ms = 8_000
    route_preview_seconds = 12
    seconds_between_stops = 2
    routeChanged = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(backend if parent is None else parent)
        self.backend = backend
        self.refill_tick = 0
        self.overflow_bins = set()
        self.contamination_bin = None
        self.repeated_outage_running = False
        backend.routeInputsChanged.connect(self.routeChanged)
        self.generation_timer = QTimer(self)
        self.generation_timer.timeout.connect(self._create_emergency)
        self.route_timer = QTimer(self)
        self.route_timer.timeout.connect(self._create_periodic_route)
        self.refill_timer = QTimer(self)
        self.refill_timer.timeout.connect(self._refill_stations)
        self.resolution_timer = QTimer(self)
        self.resolution_timer.setSingleShot(True)
        self.resolution_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.resolution_timer.timeout.connect(self._resolve_due_requests)
        QTimer.singleShot(0, self, self._resolve_due_requests)
        self.generation_timer.start(self.interval_ms)
        self.route_timer.start(self.route_interval_ms)
        self.refill_timer.start(self.refill_interval_ms)

    def _refill_stations(self):
        self.refill_tick += 1
        self.backend.refill_simulated_bins(self.refill_tick, self.overflow_bins)

    def _pending_requests(self, state):
        return [ticket for ticket in state["tickets"]
                if ticket.get("resolveAt") and ticket["status"] in TICKET_ACTIVE]

    def _create_emergency(self):
        state = self.backend.state
        if self._pending_requests(state):
            return
        stations = [station for station in state["stations"] if station["status"] == "Online"]
        if stations:
            station = random.choice(stations)
            deadline = time.time() + random.uniform(2, 5)
            self.backend.create_emergency_request(station["id"], deadline)
            self._resolve_due_requests()

    def _resolve_due_requests(self):
        now = time.time()
        state = self.backend.state
        upcoming = []
        for ticket in self._pending_requests(state):
            if ticket["resolveAt"] <= now:
                self.backend.setTicketStatus(ticket["id"], "Resolved")
            else:
                upcoming.append(ticket["resolveAt"])
        timed_pickups = [job for job in state["collections"]
                         if job["status"] in COLLECTION_ACTIVE and job.get("resolveAt")]
        # Saves from older releases can contain an unfinished intercity demo route.
        periodic = self._periodic_pickups(state)
        periodic_ids = {job["stationId"] for job in periodic}
        periodic_cities = {station_city(station) for station in state["stations"]
                           if station["id"] in periodic_ids}
        if len(periodic_cities) > 1:
            cancelled = {job["id"] for job in periodic}
            for job in periodic:
                self.backend.setCollectionStatus(job["id"], "Cancelled")
            timed_pickups = [job for job in timed_pickups if job["id"] not in cancelled]
        for job in sorted(timed_pickups, key=lambda job: job["resolveAt"]):
            deadline = job["resolveAt"]
            if job["status"] == "Requested":
                self.backend.scheduleCollection(job["id"], date.today().isoformat(), "Morning")
            if deadline <= now:
                self.backend.setCollectionStatus(job["id"], "Completed")
            else:
                upcoming.append(deadline)
        if upcoming:
            delay_ms = math.ceil((min(upcoming) - time.time()) * 1000)
            self.resolution_timer.start(max(1, delay_ms))

    def _periodic_pickups(self, state):
        return [job for job in state["collections"] if job["status"] in COLLECTION_ACTIVE
                and job.get("resolveAt") and job["note"] == PERIODIC_PICKUP_NOTE]

    def _create_periodic_route(self):
        state = self.backend.state
        if self._periodic_pickups(state):
            return
        pending = {(job["stationId"], job["material"]) for job in state["collections"]
                   if job["status"] in COLLECTION_ACTIVE}
        unavailable = pending | self.overflow_bins | self.backend.blocked_bins()
        if self.contamination_bin:
            unavailable.add(self.contamination_bin)
        bins_by_station = {
            station["id"]: [material for material, fill in station["bins"].items()
                            if fill > 0 and (station["id"], material) not in unavailable]
            for station in state["stations"] if station["status"] == "Online"
        }
        stations = [station for station in state["stations"] if station["status"] == "Online"
                    and bins_by_station[station["id"]]]
        groups = city_groups(stations)
        if not groups:
            return
        stations = random.choice(list(groups.values()))
        route = nearest_neighbor_route(random.sample(stations, min(3, len(stations))))
        first_stop = time.time() + self.route_preview_seconds
        for index, station in enumerate(route):
            sid = station["id"]
            material = max(bins_by_station[sid], key=station["bins"].get)
            deadline = first_stop + index * self.seconds_between_stops
            self.backend.request_collection(sid, material, PERIODIC_PICKUP_NOTE, deadline)
        self._resolve_due_requests()
        self.backend.notice.emit("Pickup route ready in Stations → Map.")

    def _available_bins(self):
        state = self.backend.state
        online = {station["id"] for station in state["stations"] if station["status"] == "Online"}
        pending = {(job["stationId"], job["material"]) for job in state["collections"]
                   if job["status"] in COLLECTION_ACTIVE}
        unavailable = pending | self.overflow_bins | self.backend.blocked_bins()
        if self.contamination_bin:
            unavailable.add(self.contamination_bin)
        return [row for row in state["forecasts"] if row["stationId"] in online
                and row["dailyRate"] > 0 and (row["stationId"], row["material"]) not in unavailable]

    @Slot()
    def runOverflowPickup(self):
        bins = self._available_bins()
        if not bins:
            self.backend.notice.emit("No online bin with a fill rate is available for the overflow pickup scenario.")
            return
        target = max(bins, key=lambda row: row["fill"])
        sid, material, fill = target["stationId"], target["material"], target["fill"]
        self.overflow_bins.add((sid, material))
        rate = target["dailyRate"]
        # Compress enough virtual days into each tick to reach the alert within four ticks.
        days_per_tick = max(1, math.ceil(max(0, FULL_ALERT_LEVEL - fill) / (4 * rate)))
        step = math.ceil(rate * days_per_tick)

        def tick(current):
            level = max(current, min(FULL_ALERT_LEVEL, current + step))
            if not self.backend.advance_simulated_fill(sid, material, current, level):
                self.overflow_bins.discard((sid, material))
                self.backend.notice.emit("Overflow pickup stopped because the bin changed.")
                return
            if level >= FULL_ALERT_LEVEL:
                self.overflow_bins.discard((sid, material))
                self.backend.request_collection(sid, material, "Automated overflow pickup", time.time() + 4)
                self._resolve_due_requests()
                return
            QTimer.singleShot(1000, self, lambda: tick(level))

        self.backend.notice.emit(f"Overflow pickup started for {sid} · {material}.")
        QTimer.singleShot(1000, self, lambda: tick(fill))

    @Slot()
    def runStationRecovery(self):
        state = self.backend.state
        online = [s["id"] for s in state["stations"] if s["status"] == "Online"]
        if not online:
            self.backend.notice.emit("An online station is needed for station recovery.")
            return
        sid = state["selectedStationId"] if state["selectedStationId"] in online else online[0]
        self.backend.notice.emit(f"Checking missed heartbeats for {sid}.")
        retry_delays = [2 ** attempt for attempt in range(2)]

        def heartbeat(missed):
            if missed < 2:
                QTimer.singleShot(500, self, lambda: heartbeat(missed + 1))
                return
            deadline = time.time() + sum(retry_delays)
            ticket_id = self.backend.start_station_outage(sid, deadline)
            if ticket_id:
                def first_retry():
                    if any(t["id"] == ticket_id and t.get("resolveAt") == deadline
                           for t in self._pending_requests(self.backend.state)):
                        self.backend.notice.emit(f"{sid} reconnect attempt failed. Retrying in 2 seconds.")

                QTimer.singleShot(retry_delays[0] * 1000, self, first_retry)
                self._resolve_due_requests()

        heartbeat(0)

    @Slot()
    def runRepeatedOutage(self):
        if self.repeated_outage_running:
            self.backend.notice.emit("The repeated outage scenario is already running.")
            return
        state = self.backend.state
        online = [station["id"] for station in state["stations"] if station["status"] == "Online"]
        if not online:
            self.backend.notice.emit("An online station is needed for the repeated outage scenario.")
            return
        sid = state["selectedStationId"] if state["selectedStationId"] in online else online[0]
        ticket_id = self.backend.start_station_outage(sid, time.time() + 2)
        if not ticket_id:
            return
        self.repeated_outage_running = True
        self._resolve_due_requests()

        def drop_again():
            self.repeated_outage_running = False
            current = self.backend.state
            if (current["scenarioAppliedAt"] != state["scenarioAppliedAt"]
                    or current["lastScenario"] != state["lastScenario"]
                    or not any(t["id"] == ticket_id and t["status"] == "Resolved" for t in current["tickets"])):
                return
            self.backend.start_station_outage(sid, 0, repeated=True)

        QTimer.singleShot(4500, self, drop_again)

    @Slot()
    def runContaminatedBin(self):
        if self.contamination_bin:
            self.backend.notice.emit("The contaminated bin scenario is already running.")
            return
        state = self.backend.state
        pending = {(job["stationId"], job["material"]) for job in state["collections"]
                   if job["status"] in COLLECTION_ACTIVE}
        unavailable = pending | self.overflow_bins | self.backend.blocked_bins()
        bins = [(station["id"], material) for station in state["stations"] if station["status"] == "Online"
                for material in station["bins"] if (station["id"], material) not in unavailable]
        if not bins:
            self.backend.notice.emit("An available bin at an online station is needed for the contamination scenario.")
            return
        sid, material = min(bins, key=lambda pair: pair[0] != state["selectedStationId"])
        self.contamination_bin = (sid, material)

        def reading(number):
            current = self.backend.state
            if (current["scenarioAppliedAt"] != state["scenarioAppliedAt"]
                    or current["lastScenario"] != state["lastScenario"]):
                self.contamination_bin = None
                return
            deadline = time.time() + 8 if number == 3 else 0
            if not self.backend.simulate_contamination_reading(sid, material, number, deadline):
                self.contamination_bin = None
                self.backend.notice.emit("The contamination scenario stopped because the bin is no longer available.")
            elif deadline:
                self.contamination_bin = None
                self._resolve_due_requests()
            else:
                QTimer.singleShot(800, self, lambda: reading(number + 1))

        reading(1)

    @Slot()
    def runPreventivePickup(self):
        bins = [row for row in self._available_bins() if 0 < row["fill"] < FULL_ALERT_LEVEL]
        if not bins:
            self.backend.notice.emit("No partly filled online bin is available for preventive pickup.")
            return

        def days_to_alert(row):
            return (FULL_ALERT_LEVEL - row["fill"]) / row["dailyRate"]

        target = min(bins, key=days_to_alert)
        days = days_to_alert(target)
        pickup_day = date.today() + timedelta(days=min(365, max(0, math.ceil(days) - 1)))
        job = self.backend.requestCollection(
            target["stationId"], target["material"], f"Preventive pickup · 95% forecast in {days:.1f} days")
        if job:
            self.backend.scheduleCollection(job, pickup_day.isoformat(), "Morning")

    @Property("QVariantList", notify=routeChanged)
    def pickupRoute(self):
        state = self.backend.state
        stations = {station["id"]: station for station in state["stations"]}
        periodic = self._periodic_pickups(state)
        if periodic:
            route = [stations[job["stationId"]] for job in sorted(periodic, key=lambda job: job["resolveAt"])
                     if job["stationId"] in stations]
            return route if len({station_city(station) for station in route}) == 1 else []
        pending = {job["stationId"] for job in state["collections"] if job["status"] in COLLECTION_ACTIVE}
        groups = city_groups(stations[sid] for sid in sorted(pending) if sid in stations)
        if not groups:
            return []
        selected = stations.get(state["selectedStationId"])
        preferred_city = station_city(selected) if selected else ""
        city = max(groups, key=lambda city: (city == preferred_city, len(groups[city])))
        return nearest_neighbor_route(groups[city])

    @Property(bool, notify=routeChanged)
    def periodicRouteActive(self):
        return bool(self._periodic_pickups(self.backend.state))
