"""Plackett-Luce probabilities from per-entrant strengths, plus scoring rules."""
from __future__ import annotations
import itertools, math

def softmax(strengths: list[float]) -> list[float]:
    m = max(strengths)
    exps = [math.exp(s - m) for s in strengths]
    total = sum(exps)
    return [e / total for e in exps]

def plackett_luce_top3(strengths: list[float]) -> dict[tuple[int, int, int], float]:
    """P(exact 1-2-3 order) for every ordered triple of entrant indices."""
    w = [math.exp(s - max(strengths)) for s in strengths]
    out: dict[tuple[int, int, int], float] = {}
    n = len(w)
    for i, j, k in itertools.permutations(range(n), 3):
        total = sum(w)
        p = (w[i] / total) * (w[j] / (total - w[i])) * (w[k] / (total - w[i] - w[j]))
        out[(i, j, k)] = p
    return out

def place_probabilities(strengths: list[float]) -> list[dict[str, float]]:
    """Per-entrant P(1st), P(2nd), P(3rd), P(top3) under Plackett-Luce."""
    triples = plackett_luce_top3(strengths)
    n = len(strengths)
    res = [{"p1": 0.0, "p2": 0.0, "p3": 0.0} for _ in range(n)]
    for (i, j, k), p in triples.items():
        res[i]["p1"] += p; res[j]["p2"] += p; res[k]["p3"] += p
    for r in res:
        r["p_top3"] = r["p1"] + r["p2"] + r["p3"]
    return res

def brier_score(probs: list[float], outcome_index: int) -> float:
    return sum((p - (1.0 if i == outcome_index else 0.0)) ** 2
               for i, p in enumerate(probs))

def log_loss(probs: list[float], outcome_index: int, eps: float = 1e-15) -> float:
    return -math.log(max(probs[outcome_index], eps))
