from __future__ import annotations

import math
import random
from collections import defaultdict

Route = tuple[float, tuple[str, ...], tuple[str, ...]]


def colony_route(options: list[Route], origin: str, seed: str) -> Route:
    """Sample feasible campus paths and reinforce their office-to-office edges."""
    if len(options) == 1:
        return options[0]
    rng = random.Random(seed)
    edges = [tuple(zip((origin, *path), path)) for _, _, path in options]
    pheromone = defaultdict(lambda: 1.0)
    best_seen = len(options) - 1
    for _ in range(5):
        weights = [
            math.prod(pheromone[edge] for edge in route_edges) ** (1 / len(route_edges)) / max(cost, 1) ** 2
            for (cost, _, _), route_edges in zip(options, edges)
        ]
        ants = rng.choices(range(len(options)), weights=weights, k=6)
        best_seen = min(best_seen, *ants)
        for edge in pheromone:
            pheromone[edge] = max(0.15, pheromone[edge] * 0.76)
        for index in ants:
            for edge in edges[index]:
                pheromone[edge] += options[0][0] / max(options[index][0], 1) / len(ants)
    return options[best_seen]
