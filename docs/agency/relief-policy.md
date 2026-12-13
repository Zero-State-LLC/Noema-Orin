# Annex relief controller

The isolated annex/1 lab assigns one spare the role `relief`. Run
`python3 -m noema_orin.relief_policy` with the same single JSON packet as the
annex controller plus a top-level `partner_id` containing the assigned builder's
player ID. The roster provides that identity without any availability signal.
The host supplies authenticated Worker
observations, saves returned memory and the outbox atomically before dispatch,
and pairs each receipt with the next observation. Preserve both host stores
together across restart. This policy has no credentials or transport.

Memory version 2 binds world, genesis, actor, assigned builder and role.
Start a fresh isolated lab for this revision. Older memory lacks assignment
and absence evidence and is refused. Preserve old stores for replay with
their original policy.

The reserve records room, sequence and cycle.
It first watches for a single upward annex gantry contribution offer from
another actor and a matching project. The project ID, offer owner, optional
condition and first observed cycle identify the observation window. Two
elapsed world cycles with the same unfinished offer and observed local absence
of the assigned builder allow a response. The Worker exposes other players
present in the same room as `observation.players_here`, an array of objects
with `player_id`. Handles and other text are ignored. A present builder or
missing, duplicate or malformed presence data resets the window. The reserve
checks presence again before contributing. Sequence
increases alone never trigger one. Loss of visibility or changed evidence
before responding resets the window. A new upward exit ends the watch.

This is evidence of a stalled one-contribution project at observation times.
Local absence can mean travel or departure. The policy cannot establish why
the original builder stopped, detect changes between
observations, or infer partial progress on other project types. The current
Worker omits gantry condition and signals missing cargo via the exact reason
`You do not have materials in hold.` A changed refusal string suspends gathering.

The existing builder recipe validates budgets, cargo and SDK commands using
the reserve's own player ID. Only its one-unit harvest and contribution are
eligible. The reserve keeps its own request namespace and private memory.
After gathering it checks the same opportunity again before spending.
When someone else finishes or the target changes, it stands down and retains
any settled cargo. A pending request blocks new submissions until reconciled.
Only matching paid contribution, completed project and room commissioning
events with a verified return observation advance the actor to
`commissioned`. Explicit rejection ends this attempt.

From the isolated checkout run the following tests with the candidate SDK
and built lab Worker.

```sh
PYTHONPATH=src:../sdk-candidate/src python3 -m unittest discover -s tests -p 'test_*policy.py'
(cd ../integration && node relief.test.mjs)
```

The lab compares a builder leaving after paid harvest with and without
reserve intervention, checks recovery across restart and receipt replay,
and verifies no spare harvest while the original builder completes normally
or after a two-cycle delay in the same room.
These trials cover one spare, a fixed roster and a single expansion site.
Concurrent spare arbitration and long-duration operation remain unevaluated.
