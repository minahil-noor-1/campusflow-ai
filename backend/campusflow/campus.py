from __future__ import annotations

import heapq
import json
import math
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAMPUS = json.loads((ROOT / "data" / "campus.json").read_text(encoding="utf-8"))
OFFICES = {office["id"]: office for office in CAMPUS["offices"]}
WORKFLOW = tuple(CAMPUS["workflow"])
NODES = {node: tuple(point) for node, point in CAMPUS["nodes"].items()}
Point = tuple[float, float]

ADJACENCY: dict[str, list[tuple[str, float]]] = {node: [] for node in NODES}
for start, end in CAMPUS["paths"]:
    distance = math.dist(NODES[start], NODES[end])
    ADJACENCY[start].append((end, distance))
    ADJACENCY[end].append((start, distance))


@lru_cache
def shortest_path(start: str, end: str) -> tuple[float, tuple[Point, ...]]:
    """Return a deterministic shortest walking path through the campus graph."""
    frontier = [(0.0, start, (start,))]
    closed: set[str] = set()
    while frontier:
        distance, node, path = heapq.heappop(frontier)
        if node in closed:
            continue
        if node == end:
            return distance, tuple(NODES[point] for point in path)
        closed.add(node)
        for neighbor, weight in ADJACENCY[node]:
            if neighbor not in closed:
                heapq.heappush(frontier, (distance + weight, neighbor, (*path, neighbor)))
    raise ValueError(f"No walking path from {start} to {end}")


def allowed(office_id: str, approvals: list[str]) -> bool:
    return set(OFFICES[office_id]["requires"]).issubset(approvals)


def clearance_plan(start: str) -> tuple[str, ...]:
    """Build a static plan by choosing the nearest currently eligible office."""
    pending = list(WORKFLOW)
    plan: list[str] = []
    while pending:
        eligible = [office for office in pending if allowed(office, plan)]
        if not eligible:
            raise ValueError("Clearance prerequisites contain a cycle")
        next_office = min(eligible, key=lambda office: (shortest_path(start, office)[0], office))
        plan.append(next_office)
        pending.remove(next_office)
        start = next_office
    return tuple(plan)

INCIDENTS = {incident["id"]: incident for incident in CAMPUS["incidents"]}


def service_at(office_id: str) -> str:
    return OFFICES[office_id].get("fulfills", office_id)


def path_from_position(
    position: Point, ends: tuple[str, ...], destination: str
) -> tuple[float, tuple[Point, ...], tuple[str, ...]]:
    """Continue from a walkable segment by taking its best endpoint.

    The first point is the student's current position. Subsequent points match
    the returned node IDs, so a later replan can reverse the same segment.
    """
    options = []
    for end in ends:
        distance, path = shortest_path(end, destination)
        # Graph nodes occupy distinct coordinates in this scenario map.
        nodes = tuple(NODE_BY_POINT[point] for point in path)
        options.append((math.dist(position, NODES[end]) + distance, end, path, nodes))
    distance, _, path, nodes = min(options, key=lambda item: (item[0], item[1]))
    return distance, (position, *path), nodes


NODE_BY_POINT = {point: node for node, point in NODES.items()}
