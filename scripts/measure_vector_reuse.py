"""Disposable, deterministic embedding pressure and shortlist comparison."""

import hashlib
import json
import tempfile
from pathlib import Path

from noema_orin.memory import Memory


class Fixture:
    model_name = "synthetic-sha256"
    dim = 32

    def __init__(self):
        self.calls = 0
        self.locked = 0
        self.inputs = set()

    def embed(self, text):
        self.calls += 1
        self.inputs.add(text)
        self.locked += int(self.memory.db.in_transaction)
        return [v / 128 - 1 for v in hashlib.sha256(text.encode()).digest()]


def measure(directory, revision):
    spy = Fixture()
    with Memory(directory, embedder=spy, embedding_revision=revision) as memory:
        spy.memory = memory
        for seq in range(1, 21):
            for i in range(24):
                text = f"item {i} holds {int(seq > 10 and i < 4)}"
                memory.remember(text, kind="synthetic", room="test", sequence=seq)
        writes = dict(calls=spy.calls, unique=len(spy.inputs), under_lock=spy.locked)
        keep = {f"item {i} holds {int(i < 4)}" for i in range(24)}
        memory.mark_stale(kind="synthetic", room="test", keep=keep, sequence=21)
        return writes, [memory.recall(q) for q in sorted(keep)]


def compare(directory):
    baseline, exact = measure(directory / "control", None)
    candidate, check = measure(directory / "candidate", "synthetic-1")
    if (
        check != exact
        or candidate["calls"] != candidate["unique"]
        or candidate["under_lock"]
    ):
        raise RuntimeError(
            "an exact result, inference count or write lock invariant changed"
        )
    spy = Fixture()
    with Memory(
        directory / "candidate", embedder=spy, embedding_revision="synthetic-1"
    ) as memory:
        spy.memory = memory
        hits = total = 0
        for q in sorted(f"item {i} holds {int(i < 4)}" for i in range(24)):
            full = {r["fact"] for r in memory.recall(q)}
            bounded = {r["fact"] for r in memory.recall(q, candidate_limit=12)}
            hits += len(full & bounded)
            total += len(full)
    return {
        "writes": 480,
        "control": baseline,
        "candidate": candidate,
        "exact_matching_queries": len(exact),
        "shortlist_size": 12,
        "top5_overlap": hits,
        "top5_total": total,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(compare(Path(tmp)), sort_keys=True))
