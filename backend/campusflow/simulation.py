from __future__ import annotations

import heapq
import math
import random
from collections import deque
from dataclasses import asdict, dataclass, field
from itertools import permutations
from typing import Iterator, Literal

from mesa import Agent, Model

from .campus import (
    INCIDENTS, NODES, OFFICES, WORKFLOW, Point, allowed, clearance_plan,
    path_from_position, service_at, shortest_path,
)
from .protocols import ProtocolLedger
from .coordination import StatusBus, StatusUpdate
from .swarm import colony_route
from .qlearning import Controller, frozen, load_policy

DAY_START = 9 * 60
HORIZON = 240
PACE = 39.0
CROWD_START = 6
CROWD_CLEAR = 3
COUNTER_MINUTES = 15
COUNTER_AVAILABLE_AT = 15
CLEARANCE_OFFICES = tuple(office for office in OFFICES if service_at(office) in WORKFLOW)
# These strategies receive closure updates and can reconsider their routes.
REACTIVE_STRATEGIES = {"adaptive", "deadline", "qlearning"}
ACTIVE_STATES = {"walking", "queued", "serving", "holding"}


@dataclass(frozen=True)
class RunConfig:
    seed: int = 42
    preset: str = "standard"
    students: int = 14
    incident: str = "none"
    strategy: str = "adaptive"
    deadline: int = 90
    temporary_counter: bool = False
    service_scale: float = 1.0
    pace_scale: float = 1.0
    capacity_delta: int = 0
    extra_counters: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class CounterDecision:
    id: str
    action: Literal["approve", "decline"]


@dataclass(frozen=True)
class Profile:
    ident: str
    gate: str
    arrival: int
    walk_rate: float
    durations: dict[str, int]


class Student(Agent):
    def __init__(self, model: CampusModel, profile: Profile):
        super().__init__(model)
        self.profile = profile
        self.order = list(clearance_plan(profile.gate))
        self.planned_offices: dict[str, str] = {}
        self.state = "scheduled"
        self.position = NODES[profile.gate]
        self.node = profile.gate
        self.destination: str | None = None
        self.approvals: list[str] = []
        self.approval_offices: dict[str, str] = {}
        self.path: tuple[Point, ...] = ()
        self.path_nodes: tuple[str, ...] = ()
        self.path_index = 0
        self.anchor_options = (profile.gate,)
        self.queue_since: int | None = None
        self.wait_total = 0
        self.walk_distance = 0.0
        self.completed_at: int | None = None
        self.reason: str | None = None
        self.revisions = 0
        self.last_revision = -100
        self.q_pending: tuple[str, str, int, float] | None = None
        self.terminal_at: int | None = None

    @property
    def ident(self) -> str:
        return self.profile.ident

    def path_to(self, office_id: str) -> tuple[float, tuple[Point, ...], tuple[str, ...]]:
        return path_from_position(self.position, self.anchor_options, office_id)

    def start_walk(self, office_id: str) -> None:
        if not allowed(office_id, self.approvals):
            raise RuntimeError("A walking destination violates prerequisites")
        self.destination = office_id
        _, self.path, self.path_nodes = self.path_to(office_id)
        self.path_index = 1
        self.state = "walking"
        self.reason = None
        self.model.emit("walking", self, office_id, "INFORM", f"Walking to {OFFICES[office_id]['name']}")

    def begin_next(self) -> None:
        if len(self.approvals) == len(WORKFLOW):
            self.state = "complete"
            self.completed_at = self.model.steps
            self.terminal_at = self.model.steps
            self.model.emit("completed", self, self.node, "INFORM", "Clearance certificate issued")
            self.model.q_finish(self)
            return
        if self.model.config.strategy == "qlearning":
            self.model.coordinator.q_next(self)
            return
        if self.model.config.strategy == "deadline":
            self.model.coordinator.deliberate(self)
        service = self.order[0]
        destination = self.planned_offices.get(service, service)
        office = self.model.offices[destination]
        if office.is_closed:
            if self.model.config.strategy in REACTIVE_STRATEGIES:
                self.model.coordinator.replan(self, office, "closure")
                return
            if office.permanent:
                self.wait_for_office(office)
                return
        self.start_walk(destination)

    def wait_for_office(self, office: Office) -> None:
        self.destination = office.office_id
        self.state = "blocked" if office.permanent else "holding"
        if office.permanent:
            self.terminal_at = self.model.steps
            self.model.q_finish(self)
        self.reason = (
            f"{office.spec['name']} is unavailable for the rest of this run."
            if office.permanent else f"Waiting for {office.spec['name']} to reopen."
        )
        self.model.emit(self.state, self, office.office_id, "INFORM", self.reason, sender="coordinator", receiver=self.ident)

    def activate(self) -> None:
        self.model.emit("arrival", self, None, "REQUEST", "Requested campus clearance")
        strategy = self.model.config.strategy
        if strategy in {"greedy", "aco", "shortest"}:
            options = self.model.coordinator.feasible_routes(self)
            if options:
                seed = f"{self.model.config.seed}:{self.ident}:{self.model.steps}"
                if strategy == "aco":
                    choice = colony_route(options, self.node, seed)
                elif strategy == "shortest":
                    choice = min(options, key=lambda option: (self.model.coordinator.route_distance(self, option[2]), option[0], option[2]))
                else:
                    choice = options[0]
                cost, order, stops = choice
                self.order = list(order)
                self.planned_offices = dict(zip(order, stops))
                label = {"aco": "Ant colony", "greedy": "Greedy", "shortest": "Shortest walk"}[strategy]
                self.model.emit(
                    "route_selected", self, stops[0], "INFORM", f"{label} planned {len(stops)} stops",
                    sender="coordinator", receiver=self.ident, plan=list(stops),
                    expected_finish=self.model.steps + math.ceil(cost),
                )
        self.begin_next()

    def walk(self) -> None:
        distance_left = self.profile.walk_rate
        while self.path_index < len(self.path):
            target = self.path[self.path_index]
            distance = math.dist(self.position, target)
            if distance > distance_left:
                self.walk_distance += distance_left
                fraction = distance_left / distance
                self.position = (
                    self.position[0] + (target[0] - self.position[0]) * fraction,
                    self.position[1] + (target[1] - self.position[1]) * fraction,
                )
                upcoming = self.path_nodes[self.path_index - 1]
                if self.path_index > 1:
                    previous = self.path_nodes[self.path_index - 2]
                    self.anchor_options = (previous, upcoming)
                # The first leg goes directly to one of the endpoints of the
                # previously occupied segment. Preserve those endpoints.
                return
            self.walk_distance += distance
            self.position = target
            self.anchor_options = (self.path_nodes[self.path_index - 1],)
            self.path_index += 1
            distance_left -= distance
        assert self.destination is not None
        self.node = self.destination
        self.model.offices[self.destination].enqueue(self)

    def route_preview(self) -> list[str]:
        completed = [self.approval_offices[service] for service in self.approvals]
        if not self.order:
            return completed
        first = self.destination if self.state in ACTIVE_STATES | {"blocked"} else None
        remaining = [self.planned_offices.get(service, service) for service in self.order]
        if first and service_at(first) == self.order[0]:
            remaining[0] = first
        return completed + remaining

    def frame(self) -> dict:
        return {
            "id": self.ident, "state": self.state,
            "x": round(self.position[0], 1), "y": round(self.position[1], 1),
            "office": self.destination, "approvals": list(self.approvals),
            "plan": self.route_preview(), "revisions": self.revisions,
            "reason": self.reason, "path": self.path if self.state == "walking" else (),
            "wait": self.wait_total, "walk_distance": round(self.walk_distance, 1), "queued_at": self.queue_since,
            "completed_at": self.completed_at, "waypoint": self.path_index,
        }


class Office(Agent):
    def __init__(self, model: CampusModel, office_id: str):
        super().__init__(model)
        self.office_id = office_id
        self.spec = OFFICES[office_id]
        self.queue: deque[Student] = deque()
        self.serving: list[tuple[Student, int]] = []
        self.served = 0
        self.is_closed = False
        self.permanent = False
        self.congested = False
        self.extra_until: int | None = None
        self.estimated_duration = sum(self.spec["duration"]) / 2 * model.config.service_scale

    @property
    def capacity(self) -> int:
        base = self.spec["capacity"] + (self.model.config.capacity_delta if self.office_id in CLEARANCE_OFFICES else 0)
        return max(1, base) + self.model.config.extra_counters.get(self.office_id, 0) + int(self.extra_until is not None)

    def enqueue(self, student: Student) -> None:
        if not allowed(self.office_id, student.approvals):
            raise RuntimeError("Office rejected a missing prerequisite")
        if self.is_closed and self.model.config.strategy in REACTIVE_STRATEGIES:
            self.model.coordinator.replan(student, self, "closure")
            return
        if self.permanent:
            student.wait_for_office(self)
            return
        student.state = "queued"
        student.queue_since = self.model.steps
        self.queue.append(student)
        self.model.emit("queued", student, self.office_id, "REQUEST", f"Joined the {self.spec['name']} queue")

    def release_queue_place(self, student: Student) -> None:
        self.queue.remove(student)
        assert student.queue_since is not None
        student.wait_total += self.model.steps - student.queue_since
        student.queue_since = None

    def close(self, permanent: bool) -> None:
        self.is_closed = True
        self.permanent = permanent
        label = "for the rest of the run" if permanent else "temporarily"
        self.publish("closed", f"{self.spec['name']} closed {label}")

    def reopen(self) -> None:
        self.is_closed = False
        self.publish("open", f"{self.spec['name']} reopened")

    def publish(self, state: str, text: str) -> None:
        self.model.bus.publish(StatusUpdate(self.office_id, state, text, len(self.queue)))

    def observe_queue(self) -> None:
        if self.is_closed or self.office_id not in CLEARANCE_OFFICES:
            return
        if not self.congested and len(self.queue) >= CROWD_START:
            self.congested = True
            self.publish("congested", f"{self.spec['name']} reported congestion ({len(self.queue)} waiting)")
        elif self.congested and len(self.queue) <= CROWD_CLEAR:
            self.congested = False
            self.publish("easing", f"{self.spec['name']} queue eased ({len(self.queue)} waiting)")

    def finish_due(self) -> None:
        if self.is_closed:
            # A temporary closure pauses service; a permanent closure blocks it.
            if self.permanent:
                for student, _ in self.serving:
                    student.wait_for_office(self)
                self.serving.clear()
            else:
                self.serving = [(student, end + 1) for student, end in self.serving]
            return
        ongoing = []
        for student, end in self.serving:
            if end > self.model.steps:
                ongoing.append((student, end))
                continue
            service = service_at(self.office_id)
            if not allowed(self.office_id, student.approvals) or service != student.order[0]:
                raise RuntimeError("Approval would violate the clearance route")
            student.approvals.append(service)
            student.approval_offices[service] = self.office_id
            student.order.pop(0)
            self.served += 1
            label = "Fee clearance" if service == "finance" else self.spec["service"]
            self.model.emit("approved", student, self.office_id, "INFORM", f"{label} approved")
            student.position = NODES[self.office_id]
            student.anchor_options = (self.office_id,)
            student.begin_next()
        self.serving = ongoing

    def admit(self) -> None:
        while self.queue and not self.is_closed and len(self.serving) < self.capacity:
            student = self.queue.popleft()
            assert student.queue_since is not None
            if not allowed(self.office_id, student.approvals) or service_at(self.office_id) != student.order[0]:
                raise RuntimeError("Office rejected an invalid service request")
            wait = self.model.steps - student.queue_since
            student.wait_total += wait
            student.queue_since = None
            student.state = "serving"
            self.model.waits.append(wait)
            self.serving.append((student, self.model.steps + student.profile.durations[self.office_id]))
            self.model.emit("serving", student, self.office_id, "AGREE", f"{self.spec['name']} began service", wait=wait)
        x, y = NODES[self.office_id]
        direction = self.spec["direction"]
        for index, student in enumerate(self.queue):
            student.position = (x - 8 + (index % 7) * 12, y + direction * 13 - direction * (index // 7) * 9)
            student.anchor_options = (self.office_id,)
        for index, (student, _) in enumerate(self.serving):
            student.position = (x - 5 + index * 13, y + direction * 26)
            student.anchor_options = (self.office_id,)

    def estimate_counter_relief(self, minutes: int) -> float:
        """Estimate wait saved for the current FIFO queue with one timed lane."""
        first_minute = self.model.steps + 1
        slots = [(max(0, end - first_minute), False) for _, end in self.serving]
        slots += [(0, False)] * max(0, self.capacity - len(self.serving))

        def waiting_total(add_reserve: bool) -> float:
            available = slots + ([(0, True)] if add_reserve else [])
            heapq.heapify(available)
            total = 0.0
            for _ in self.queue:
                start, reserve = heapq.heappop(available)
                if reserve and start >= minutes:
                    start, reserve = heapq.heappop(available)
                total += start
                heapq.heappush(available, (start + self.estimated_duration, reserve))
            return total

        return round(waiting_total(False) - waiting_total(True), 1)

    def frame(self) -> dict:
        return {
            "id": self.office_id, "queue": [student.ident for student in self.queue],
            "serving": [student.ident for student, _ in self.serving], "served": self.served,
            "closed": self.is_closed, "permanent": self.permanent, "congested": self.congested,
            "capacity": max(self.capacity, len(self.serving)), "admission_capacity": self.capacity, "extra_until": self.extra_until,
        }


class Coordinator(Agent):
    def __init__(self, model: CampusModel):
        super().__init__(model)
        self.crowding_updates: list[str] = []

    def prepare_subscriptions(self) -> None:
        for office_id in CLEARANCE_OFFICES:
            self.model.message("subscription", "coordinator", office_id, "SUBSCRIBE", "Requested office status changes", office_id, protocol="subscribe")
            self.model.bus.subscribe(office_id, "coordinator", self.receive)
            self.model.message("subscription", office_id, "coordinator", "AGREE", "Office status subscription established", office_id, protocol="subscribe")

    def receive(self, update: StatusUpdate) -> None:
        office = self.model.offices[update.office]
        self.model.message(
            "office_status", update.office, "coordinator", "INFORM", update.text, update.office,
            protocol="subscribe", status=update.state, queue=update.queue,
        )
        if update.state == "congested":
            self.crowding_updates.append(update.office)
        elif update.state == "closed":
            self.handle_closure(office)
        elif update.state == "open":
            for student in self.model.students:
                if student.state == "holding" and student.destination == update.office:
                    student.begin_next()

    def handle_closure(self, office: Office) -> None:
        for student in tuple(self.model.students):
            if student.destination != office.office_id or student.state not in {"walking", "queued", "holding"}:
                continue
            if self.model.config.strategy not in REACTIVE_STRATEGIES and not office.permanent:
                continue
            if student.state == "queued":
                office.release_queue_place(student)
            if self.model.config.strategy in REACTIVE_STRATEGIES:
                self.replan(student, office, "closure")
            else:
                student.wait_for_office(office)

    def visit_cost(self, office_id: str, student: Student, origin: str | None, elapsed: float) -> float:
        office = self.model.offices[office_id]
        if origin is None:
            distance = student.path_to(office_id)[0]
        else:
            distance = path_from_position(NODES[origin], (origin,), office_id)[0]
        travel = distance / student.profile.walk_rate
        workload = len(office.queue) + len(office.serving) * 0.5
        backlog_minutes = workload * office.estimated_duration / office.capacity
        # Current backlog can drain while the student walks or completes
        # another dependency. Compare routes at their estimated arrival times.
        wait = max(0.0, backlog_minutes - elapsed - travel)
        return travel + wait + office.estimated_duration

    def feasible_routes(self, student: Student) -> list[tuple[float, tuple[str, ...], tuple[str, ...]]]:
        options = []
        for order in permutations(student.order):
            approvals = list(student.approvals)
            stops = []
            elapsed = 0.0
            for service in order:
                if not allowed(service, approvals):
                    break
                office_id = service
                office = self.model.offices[office_id]
                if office.is_closed:
                    backups = [
                        item for item in CLEARANCE_OFFICES
                        if item != service and service_at(item) == service and not self.model.offices[item].is_closed
                    ]
                    if not backups:
                        break
                    office_id = min(backups)
                elapsed += self.visit_cost(office_id, student, stops[-1] if stops else None, elapsed)
                stops.append(office_id)
                approvals.append(service)
            if len(stops) == len(order):
                options.append((elapsed, order, tuple(stops)))
        return sorted(options)

    def route_distance(self, student: Student, stops: tuple[str, ...]) -> float:
        return student.path_to(stops[0])[0] + sum(
            shortest_path(start, end)[0] for start, end in zip(stops, stops[1:])
        )

    def deadline_rank(self, student: Student, option: tuple[float, tuple[str, ...], tuple[str, ...]]) -> tuple:
        elapsed, _, stops = option
        # The allowance reflects service variability and workload at each stop.
        # It is an explicit heuristic, not a probability or a guarantee.
        allowance = self.risk_allowance(stops)
        lateness = max(0.0, self.model.steps + elapsed + allowance - self.model.config.deadline)
        return lateness, self.route_distance(student, stops), elapsed, stops

    def risk_allowance(self, stops: tuple[str, ...]) -> float:
        return sum(
            (office.spec["duration"][1] * self.model.config.service_scale - office.estimated_duration)
            * (1 + min(2, (len(office.queue) + len(office.serving)) / office.capacity))
            for office in (self.model.offices[stop] for stop in stops)
        )

    def decision_snapshot(
        self, student: Student, options: list[tuple[float, tuple[str, ...], tuple[str, ...]]],
        choice: tuple[float, tuple[str, ...], tuple[str, ...]],
    ) -> dict:
        elapsed, _, stops = choice
        return {
            "beliefs": {
                "approved": list(student.approvals),
                "closed": [office.office_id for office in self.model.offices.values() if office.is_closed],
                "queues": {office.office_id: len(office.queue) for office in self.model.offices.values()
                           if office.office_id in CLEARANCE_OFFICES},
            },
            "desire": {"deadline": self.model.config.deadline, "goal": "Complete all approvals; reduce walking if the deadline is feasible."},
            "intention": {
                "stops": list(stops), "estimated_finish": math.ceil(self.model.steps + elapsed),
                "buffered_finish": math.ceil(self.model.steps + elapsed + self.risk_allowance(stops)),
                "distance": round(self.route_distance(student, stops), 1),
            },
            "candidates": [
                {
                    "stops": list(option[2]),
                    "estimated_finish": math.ceil(self.model.steps + option[0]),
                    "buffered_finish": math.ceil(self.model.steps + option[0] + self.risk_allowance(option[2])),
                    "distance": round(self.route_distance(student, option[2]), 1),
                    "selected": option == choice,
                }
                for option in sorted(options, key=lambda option: self.deadline_rank(student, option))
            ],
        }

    def deliberate(self, student: Student) -> None:
        """Update intentions at arrival and after each approval from current beliefs."""
        options = self.feasible_routes(student)
        if not options:
            # Keep only the remaining service requirements, and let the existing
            # closure handling wait or complete independent work safely.
            student.planned_offices.clear()
            return
        choice = min(options, key=lambda option: self.deadline_rank(student, option))
        elapsed, order, stops = choice
        previous = tuple(student.planned_offices.get(service, service) for service in student.order)
        decision = self.decision_snapshot(student, options, choice)
        student.order = list(order)
        student.planned_offices = dict(zip(order, stops))
        if student.approvals and previous != stops:
            student.revisions += 1
            student.last_revision = self.model.steps
        self.model.emit(
            "route_selected", student, stops[0], "INFORM", "BDI intention updated",
            sender="coordinator", receiver=student.ident, plan=list(stops),
            expected_finish=self.model.steps + math.ceil(elapsed), decision_trace=decision,
        )

    def q_next(self, student: Student, affected: Office | None = None) -> None:
        # Choose ONLY a currently open, prerequisite-safe physical desk.
        # The authorized backup can replace Finance during its closure.
        legal = [desk for desk in CLEARANCE_OFFICES if service_at(desk) in student.order
                 and allowed(desk, student.approvals) and not self.model.offices[desk].is_closed
                 and (desk != "affairs" or self.model.offices["finance"].is_closed)]
        if not legal:
            # When no legal action exists, hold at an eligible pending service.
            target = next(service for service in student.order if allowed(service, student.approvals))
            student.order.remove(target)
            student.order.insert(0, target)
            student.planned_offices.clear()
            student.wait_for_office(self.model.offices[target])
            return
        assert self.model.controller is not None
        costs = {desk: self.visit_cost(desk, student, None, 0.0) for desk in legal}
        finance = self.model.offices["affairs" if self.model.offices["finance"].is_closed else "finance"]
        library = self.model.offices["library"]
        workload = lambda office: (len(office.queue) + len(office.serving)*0.5)*office.estimated_duration/office.capacity
        difference = workload(finance) - workload(library)
        slack = self.model.config.deadline - self.model.steps
        queue_band = "fee_busy" if difference > 6 else "library_busy" if difference < -6 else "balanced"
        slack_band = "tight" if slack < 35 else "moderate" if slack < 70 else "wide"
        state = "|".join((student.node, "+".join(sorted(student.approvals)) or "none",
                          "+".join(sorted(legal)), queue_band, slack_band))
        self.model.q_transition(student, state, legal)
        choice, trace = self.model.controller.choose(state, legal, costs)
        trace["queue_band"] = queue_band
        trace["slack"] = slack
        previous = student.route_preview()
        service = service_at(choice)
        student.order.remove(service)
        student.order.insert(0, service)
        student.planned_offices = {service: choice}
        student.q_pending = (state, choice, self.model.steps, student.walk_distance)
        plan = [student.approval_offices[service] for service in student.approvals] + [student.planned_offices.get(service, service) for service in student.order]
        if affected is not None:
            student.revisions += 1
            student.last_revision = self.model.steps
            self.model.emit("replanned", student, affected.office_id, "INFORM", f"Q-policy chose {OFFICES[choice]['name']}",
                            sender="coordinator", receiver=student.ident, cause="closure",
                            previous=previous, previous_path=student.path, plan=plan)
        self.model.emit("route_selected", student, choice, "INFORM", f"Q-policy: {OFFICES[choice]['name']} next",
                        sender="coordinator", receiver=student.ident, plan=plan, q_trace=trace)
        student.start_walk(choice)

    def replan(self, student: Student, affected: Office, cause: str) -> None:
        if self.model.config.strategy == "qlearning":
            self.q_next(student, affected)
            return
        options = self.feasible_routes(student)
        alternatives = [option for option in options if option[2][0] != affected.office_id]
        if self.model.config.strategy == "deadline":
            viable_first = min(alternatives, key=lambda option: self.deadline_rank(student, option)) if alternatives else None
        else:
            viable_first = alternatives[0] if alternatives else None
        if viable_first:
            elapsed, order, stops = viable_first
            baseline = next((cost for cost, _, route in options if route[0] == affected.office_id), math.inf)
            if cause == "congestion":
                now = self.model.steps
                saves_deadline = now + elapsed <= self.model.config.deadline < now + baseline
                if student.last_revision + 6 > now or (baseline - elapsed < 4 and not saves_deadline):
                    return
            physical = [student.approval_offices[service] for service in student.approvals]
            previous = student.route_preview()
            decision = {}
            if self.model.config.strategy == "deadline":
                decision = {"decision_trace": self.decision_snapshot(student, alternatives, viable_first)}
                student.planned_offices = dict(zip(order, stops))
            student.order = list(order)
            student.revisions += 1
            student.last_revision = self.model.steps
            destination = stops[0]
            self.model.emit(
                "replanned", student, affected.office_id, "INFORM",
                f"Route revised: {OFFICES[destination]['name']} next",
                sender="coordinator", receiver=student.ident, cause=cause,
                previous=previous, previous_path=student.path, plan=physical + list(stops), expected_finish=math.ceil(self.model.steps + elapsed), **decision,
            )
            student.start_walk(destination)
            return
        if cause == "congestion":
            return
        # Complete independently available prerequisite work even when a later
        # service is temporarily unavailable. The blocked service stays pending.
        alternate = next((
            service for service in student.order
            if service != affected.office_id and allowed(service, student.approvals)
            and not self.model.offices[service].is_closed
        ), None)
        if alternate:
            previous = student.route_preview()
            student.planned_offices.clear()
            student.order.remove(alternate)
            student.order.insert(0, alternate)
            student.revisions += 1
            student.last_revision = self.model.steps
            self.model.emit(
                "replanned", student, affected.office_id, "INFORM",
                f"Route revised: {OFFICES[alternate]['name']} next",
                sender="coordinator", receiver=student.ident, cause=cause, previous=previous, previous_path=student.path,
                plan=[student.approval_offices[s] for s in student.approvals] + student.order,
            )
            student.start_walk(alternate)
            return
        student.wait_for_office(affected)

    def handle_crowding(self) -> None:
        for office_id in self.crowding_updates:
            if self.model.config.strategy != "adaptive":
                continue
            office = self.model.offices[office_id]
            for student in self.model.students:
                if student.state == "walking" and student.destination == office_id and len(student.order) > 1:
                    self.replan(student, office, "congestion")
        self.crowding_updates.clear()


class CampusModel(Model):
    def __init__(self, config: RunConfig, controller: Controller | None = None):
        super().__init__(rng=config.seed)
        self.config = config
        self.controller = (controller or frozen(load_policy())) if config.strategy == "qlearning" else None
        self.events: list[dict] = []
        self.protocols = ProtocolLedger()
        self.waits: list[int] = []
        self.bus = StatusBus()
        self.offices = {office_id: Office(self, office_id) for office_id in OFFICES}
        self.incident = INCIDENTS[config.incident]
        self.pending_decision: dict | None = None
        self.counter_choice: CounterDecision | None = None
        self.tender_opened = False
        profiles = []
        for index in range(config.students):
            ident = f"S-{index + 1:02d}"
            gate = "west_gate" if index % 3 == 0 else "east_gate"
            arrival = 0 if index < 3 else self.random.randint(0, 3 if config.preset == "peak" else 12)
            walk_rate = PACE * self.random.uniform(0.91, 1.10) * config.pace_scale
            durations = {office: self.random.randint(*OFFICES[office]["duration"]) for office in WORKFLOW}
            # The backup uses an independent draw, preserving the original draws
            # and matched standard/contingency runs for each student.
            backup_rng = random.Random(f"{config.seed}:{index}:backup")
            durations["affairs"] = backup_rng.randint(*OFFICES["affairs"]["duration"])
            durations = {desk: max(1, round(duration * config.service_scale)) for desk, duration in durations.items()}
            profiles.append(Profile(ident, gate, arrival, walk_rate, durations))
        self.students = [Student(self, profile) for profile in profiles]
        self.coordinator = Coordinator(self)
        self.coordinator.prepare_subscriptions()
        for student in self.students:
            if student.profile.arrival == 0:
                student.activate()

    def q_transition(self, student: Student, next_state: str | None, actions: list[str], terminal: bool = False) -> None:
        if self.controller is None or student.q_pending is None:
            return
        state, action, start, distance = student.q_pending
        now = student.terminal_at if terminal and student.terminal_at is not None else self.steps
        reward = -(now-start)/10 - (student.walk_distance-distance)/1000
        if terminal:
            reward += (12 if student.completed_at <= self.config.deadline else 5) if student.completed_at is not None else -12
        self.controller.transition(state, action, reward, next_state, actions)
        student.q_pending = None

    def q_finish(self, student: Student) -> None:
        self.q_transition(student, None, [], terminal=True)

    def finish_q_episode(self) -> None:
        for student in self.students:
            self.q_finish(student)

    def message(
        self, kind: str, sender: str, receiver: str, performative: str, text: str,
        office: str | None, student: str | None = None, **details,
    ) -> None:
        event = {
            "id": len(self.events) + 1, "t": self.steps, "kind": kind,
            "student": student, "office": office, "sender": sender,
            "receiver": receiver, "performative": performative, "text": text, **details,
        }
        event["acl"] = self.protocols.accept(event)
        self.events.append(event)

    def emit(
        self, kind: str, student: Student, office: str | None, performative: str, text: str,
        *, sender: str | None = None, receiver: str | None = None, **details,
    ) -> None:
        office_sends = kind in {"serving", "approved", "completed"}
        origin = sender or ((office or "campus") if office_sends else student.ident)
        target = receiver or (student.ident if office_sends else office or "campus")
        self.message(kind, origin, target, performative, text, office, student.ident, **details)

    def solicit_counter(self) -> None:
        if not self.config.temporary_counter or self.tender_opened or self.steps < COUNTER_AVAILABLE_AT:
            return
        if not any(not office.is_closed and len(office.queue) >= CROWD_START for office in self.offices.values()):
            return
        self.tender_opened = True
        proposals = []
        for office_id in CLEARANCE_OFFICES:
            office = self.offices[office_id]
            self.message("counter", "coordinator", office_id, "CFP", "Which office would benefit from one reserve counter?", office_id, protocol="contract-net")
            if office.is_closed or not office.queue:
                self.message("counter", office_id, "coordinator", "REFUSE", "Office closed or no queue to relieve", office_id, protocol="contract-net")
                continue
            waiting = len(office.queue)
            score = office.estimate_counter_relief(COUNTER_MINUTES)
            proposals.append({"office": office_id, "waiting": waiting, "score": score})
            self.message("counter", office_id, "coordinator", "PROPOSE", f"Estimated queue relief: {score:g} queue-minutes", office_id, protocol="contract-net", score=score)
        if not proposals:
            return
        proposals.sort(key=lambda bid: (-bid["score"], bid["office"]))
        winner = proposals[0]["office"]
        self.pending_decision = {
            "id": f"counter-{self.steps}-{winner}",
            "t": self.steps, "winner": winner, "proposals": proposals, "duration": COUNTER_MINUTES,
        }
        self.message("counter", "coordinator", "operator", "REQUEST", f"Authorize a reserve counter for {OFFICES[winner]['name']}?", winner, protocol="contract-net")

    def apply_counter_choice(self) -> None:
        pending = self.pending_decision
        if not pending or not self.counter_choice:
            return
        winner = pending["winner"]
        target = self.offices[winner]
        approved = self.counter_choice.action == "approve"
        self.message(
            "counter", "operator", "coordinator", "AGREE" if approved else "REFUSE",
            "Operator approved the reserve counter" if approved else "Operator declined the reserve counter",
            winner, protocol="contract-net",
        )
        awarded = approved and not target.is_closed
        for bid in pending["proposals"]:
            office_id = bid["office"]
            accept = awarded and office_id == winner
            self.message(
                "counter", "coordinator", office_id, "ACCEPT_PROPOSAL" if accept else "REJECT_PROPOSAL",
                "Reserve counter awarded" if accept else "Reserve counter not awarded",
                office_id, protocol="contract-net",
            )
        if awarded:
            target.extra_until = self.steps + COUNTER_MINUTES
            self.message("counter", winner, "coordinator", "INFORM", "Reserve counter opened for 15 minutes", winner, protocol="contract-net")
        elif approved:
            self.message("counter", winner, "coordinator", "FAILURE", "Office closed before the award could take effect", winner, protocol="contract-net")
        self.pending_decision = None
        self.counter_choice = None

    def update_offices(self) -> None:
        office_id = self.incident.get("office")
        if office_id:
            office = self.offices[office_id]
            if self.steps == self.incident["minute"]:
                office.close(self.incident["reopen"] is None)
            elif self.steps == self.incident["reopen"]:
                office.reopen()
        for office in self.offices.values():
            if office.extra_until == self.steps:
                office.extra_until = None
                self.message("counter", office.office_id, "coordinator", "INFORM", "Reserve counter expired; current service can finish", office.office_id, protocol="contract-net")
        self.apply_counter_choice()

    def step(self) -> None:
        walking = [(student, student.path) for student in self.students if student.state == "walking"]
        self.update_offices()
        for office in self.offices.values():
            office.finish_due()
        for student in self.students:
            if student.state == "scheduled" and student.profile.arrival == self.steps:
                student.activate()
        for student, original_path in walking:
            if student.state == "walking" and student.path is original_path:
                student.walk()
        for office in self.offices.values():
            office.admit()
            office.observe_queue()
        self.coordinator.handle_crowding()
        self.solicit_counter()

    def snapshot(self) -> dict:
        completed = [student for student in self.students if student.completed_at is not None]
        return {
            "t": self.steps,
            "students": [student.frame() for student in self.students if student.state != "scheduled"],
            "offices": [office.frame() for office in self.offices.values()],
            "metrics": {
                "active": sum(student.state in ACTIVE_STATES for student in self.students),
                "waiting": sum(len(office.queue) for office in self.offices.values()),
                "completed": len(completed),
                "on_time": sum(student.completed_at <= self.config.deadline for student in completed),
                "blocked": sum(student.state == "blocked" for student in self.students),
                "replanned": sum(student.revisions for student in self.students),
                "mean_wait": round(sum(self.waits) / len(self.waits), 1) if self.waits else 0.0,
                "queue_samples": len(self.waits),
            },
        }

    def metadata(self) -> dict:
        return {
            "kind": "run", "config": asdict(self.config), "start_minute": DAY_START,
            "policy_id": self.controller.identity if self.controller else None,
            "profiles": [
                {
                    "id": student.ident, "arrival": student.profile.arrival,
                    "gate": student.profile.gate, "plan": clearance_plan(student.profile.gate),
                    "legs": {
                        destination: shortest_path(origin, destination)[1]
                        for origin, destination in zip(
                            (student.profile.gate, *clearance_plan(student.profile.gate)),
                            clearance_plan(student.profile.gate),
                        )
                    },
                }
                for student in self.students
            ],
        }


def simulate(config: RunConfig, decision: CounterDecision | None = None, policy: dict | None = None) -> Iterator[dict]:
    """Generate a replay. An unresolved counter tender ends the current prefix."""
    model = CampusModel(config, controller=frozen(policy) if policy and config.strategy == "qlearning" else None)
    yield model.metadata()
    previous_event = 0
    while True:
        yield {"kind": "frame", "frame": model.snapshot(), "events": model.events[previous_event:]}
        previous_event = len(model.events)
        complete = all(student.state == "complete" for student in model.students)
        settled = all(student.state in {"complete", "blocked"} for student in model.students)
        if model.pending_decision and decision and model.pending_decision["id"] == decision.id:
            model.counter_choice = decision
            decision = None
        elif model.pending_decision:
            yield {"kind": "end", "duration": model.steps, "all_completed": False, "decision": model.pending_decision}
            return
        if settled or model.steps >= HORIZON:
            yield {"kind": "end", "duration": model.steps, "all_completed": complete, "decision": None}
            return
        model.step()
