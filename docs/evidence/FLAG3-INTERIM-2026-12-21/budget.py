"""Synthetic contention sensitivity. Run with Python 3.12 and the deployed Orin src on PYTHONPATH."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import itertools
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from noema_orin import inference_scheduler as sched

SOURCE = "0e1d10090edde33fd8f5158c6c73857871f0b20ea8204ccc92d2c161cfef00a4"
URGENT = {"survival": (2.,.848), "turn": (5.,.957)}
# Virtual seconds. The fourth workload is a deliberately longer stress case.
WORK = (5.197, 6.9935, 8.4632, 11.)
DEADLINES = (6, 8, 9, 12)


def wait(ev):
    if not ev.wait(5):
        raise RuntimeError("fixture stalled")


def exercise(pool, db, budget, work, arrival, cls):
    now = 100.
    entered, release, queued, resume = (threading.Event() for _ in range(4))
    def parked(_):
        queued.set()
        wait(resume)
    def scheduler(member):
        return sched.InferenceScheduler(db, member=member, admission=lambda: "GREEN",
            limits=sched.class_limits({"NOEMA_SCHED_GOAL_DEADLINE_S":str(budget),
                                         "NOEMA_SCHED_TURN_DEADLINE_S":"5"}),
            clock=lambda: now, sleep=parked, stall_probe=None)
    def goal(timeout, tokens):
        assert timeout == budget and tokens == 400
        entered.set()
        wait(release)
        return "synthetic" if work <= timeout else None
    def urgent(timeout, tokens):
        nonlocal now
        service = URGENT[cls][1]
        now += min(service, timeout+.008)
        return "synthetic" if service <= timeout else None
    def invoke(name, call):
        try:
            scheduler(name).run(name,call,max_tokens=400 if name=="goal" else 60)
        except sched.SchedulerAbstain:
            pass
    holder = pool.submit(invoke,"goal",goal)
    wait(entered)
    now = 100 + arrival
    other = pool.submit(invoke,cls,urgent)
    wait(queued)
    end = 100 + min(work, budget+.008)
    expires = now + URGENT[cls][0]
    if expires <= end:
        now = expires
        resume.set()
        other.result(timeout=5)
    now = end
    release.set()
    holder.result(timeout=5)
    resume.set()
    other.result(timeout=5)
    with closing(sqlite3.connect(db)) as con:
        rows = dict(con.execute("SELECT cls,state FROM sched_v1"))
    assert len(rows)==2
    expect = lambda ok: "DONE" if ok else "DEADLINE_MISSED"
    assert rows["goal"] == expect(work <= budget)
    assert rows[cls] == expect(end + URGENT[cls][1] <= expires)
    return dict(budget_s=budget, goal_service_s=work, queued_at_s=arrival, urgent=cls,
                goal_result=rows["goal"], urgent_result=rows[cls])


def main():
    if __debug__ is False or hashlib.sha256(Path(sched.__file__).read_bytes()).hexdigest() != SOURCE:
        raise RuntimeError("use the pinned scheduler with assertions enabled")
    with tempfile.TemporaryDirectory() as root, ThreadPoolExecutor(2) as pool:
        rows = [exercise(pool,Path(root)/f"{n}.db",*args) for n,args in enumerate(
            itertools.product(DEADLINES,WORK,(1,3,5),URGENT))]
    totals = {}
    for budget in DEADLINES:
        group = [r for r in rows if r["budget_s"]==budget]
        totals[budget] = {"goal_done_of_24":sum(r["goal_result"]=="DONE" for r in group),
            **{c+"_done_of_12":sum(r["urgent_result"]=="DONE" for r in group if r["urgent"]==c) for c in URGENT}}
    print(json.dumps(dict(scope="synthetic virtual time, no model or device",scheduler_sha256=SOURCE,
                          totals=totals,cases=rows),indent=2))


if __name__ == "__main__":
    main()
