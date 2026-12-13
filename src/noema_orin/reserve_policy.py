"""Opt-in reserve experiment with a second earned maintenance opportunity."""

from . import grid_policy as grid
from .annex_policy import _matches, _one
from .construction_policy import _number, run_stdio


def _fuel_plan(g, obs, ready):
    # One equipped harvest costs one energy and yields three cargo. The
    # following three paid fuel waits can therefore close at most five units.
    deficit = grid.RESERVE - g["balance"]["energy"]
    if (
        not 1 <= deficit <= 5
        or (ready and deficit <= 4)
        or g["loaded"]
        or g["harvests"] >= 2
        or g["draws"] < 6
        or g["condition"] <= 3
        or g["balance"]["free"] < 3
        or _number(obs["budgets"]["compute"]) < 1
        or any(r.get("purpose") == "fuel_top_up" for r in g["receipts"])
    ):
        return
    draws = [r for r in g["receipts"] if _matches(r, op="RECHARGE", generator=g["generator"], gained=4)]
    if len(draws) != g["draws"] or g["gained"] != 4 * len(draws):
        return
    sequence, cycle = 0, -3
    for draw in draws:
        if not (
            sequence < _number(draw["sequence"]) <= g["sequence"]
            and cycle + 3 <= _number(draw["cycle"]) <= g["cycle"]
        ):
            return
        sequence, cycle = draw["sequence"], draw["cycle"]
    if cycle != g["last_draw"] or g["cycle"] - cycle >= 6:
        return
    proposal = grid.foundry.harvest(g, obs, "apply")
    if proposal:
        op, args, cost, details = proposal
        return op, args, cost, dict(details, purpose="fuel_top_up", deficit=deficit)


def _renewed_wear(g, machine):
    # Each eligible draw wears the generator by two. Three new personal draws
    # since the first repair must be visible in the local receipt history.
    if grid.RESERVE - g["balance"]["energy"] <= 5:
        return False
    target = machine["entity_id"]
    repair = _one(g["receipts"], op="REPAIR", generator=target, cost=grid.REPAIR)
    if not repair or not _number(repair["before"]) < _number(repair["condition"]) <= 100:
        return False
    cycle = _number(repair["cycle"])
    sequence = _number(repair["sequence"])
    condition = repair["condition"]
    count = 0
    for row in g["receipts"][g["receipts"].index(repair) + 1 :]:
        if row["op"] != "RECHARGE":
            continue
        if (
            not _matches(row, generator=target, gained=4)
            or not sequence < _number(row["sequence"]) <= g["sequence"]
            or not cycle + (3 if count else 0) <= _number(row["cycle"]) <= g["cycle"]
            or _number(row["condition"]) > condition - 2
        ):
            return False
        sequence, cycle, condition = row["sequence"], row["cycle"], row["condition"]
        count += 1
    return (
        count >= 3
        and g["draws"] >= 3 + count
        and cycle == g["last_draw"]
        and machine["condition"] <= condition <= 94
    )


def decide(data):
    return grid.decide(
        data,
        limits=grid.Limits(
            profile="reserve/1", draws=9, cycles=36, second_service=_renewed_wear, fuel_plan=_fuel_plan
        ),
    )


if __name__ == "__main__":
    run_stdio(decide)
