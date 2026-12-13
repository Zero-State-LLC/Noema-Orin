"""Only real, settled post-service draws can offset the steward's energy bill."""
from copy import deepcopy
import importlib.util
import json
import unittest

if importlib.util.find_spec("noema_client") is None:
    raise unittest.SkipTest("requires SDK")

if __package__:
    from .test_renew_policy import request, settle, lapse, GEN
else:
    from test_renew_policy import request, settle, lapse, GEN

from noema_orin import balance_policy as policy, renew_policy


def repaired(p):
    for i in range(5):
        action = policy.decide(p)
        if not action["proposal"]:
            raise AssertionError((i, action["reason"]))
        p = settle(p, action, i)
    p["observation"]["affordances"].append(dict(action="RECHARGE", operation="RECHARGE", verb="COMMIT",
                                                target_id=GEN, target_label="generator", available=True))
    return p


def draw(p, action):
    o = deepcopy(p["observation"])
    o["sequence"] += 1
    o["budgets"]["energy"] += 4
    machine = o["location"]["entities"][0]
    before = machine["condition"]
    machine["condition"] -= 2
    event = dict(event_type="ENTITY_UPDATE", sequence=o["sequence"],
                 payload=dict(operation="RECHARGE", entity_id=GEN, actor_id=o["player_id"], field="condition",
                              to=before-2, energy_delta=4, **{"from": before}))
    outcome = dict(request_id=action["request_id"], ok=True, settled=True, events=[event],
                   observation=deepcopy(o), provenance=dict(player_id=o["player_id"]))
    return dict(p, observation=o, memory=action["memory"], outcome=outcome)


def tick(p, cycles):
    p = deepcopy(p)
    p["observation"]["cycle"] += cycles
    p["observation"]["sequence"] += 2*cycles
    return p


class Balance(unittest.TestCase):
    def test_recover_each_paid_visit_across_serialized_turns(self):
        p = request()
        for visit in range(1, 4):
            p = repaired(p if visit == 1 else lapse(p, visit))
            for i in range(4):
                action = policy.decide(p)
                self.assertEqual(action["proposal"], dict(command="RECHARGE", arguments={"entity_id": GEN}))
                self.assertEqual(action["memory"]["call"]["phase"], "complete")
                p = json.loads(json.dumps(draw(p, action)))
                paid = policy.decide(p)
                self.assertEqual(paid["reason"], "call_complete")
                p.update(memory=paid["memory"], outcome=None)
                self.assertEqual(p["memory"]["call"]["gained"], (i+1)*4)
                if i < 3:
                    self.assertIsNone(policy.decide(tick(p, 2))["proposal"])
                    p = tick(p, 3)
            current = p["memory"]["call"]
            self.assertEqual(current["balance"]["energy"], 76)
            self.assertEqual(current["gained"], current["spent"])
            self.assertEqual(len(current["recharges"]), 4)
            self.assertEqual(len(p["memory"]["call_history"]), visit-1)
            self.assertIsNone(policy.decide(tick(p, 3))["proposal"])

    def test_default_policy_never_requests_a_post_service_draw(self):
        p = repaired(request())
        self.assertEqual(renew_policy.decide(p)["reason"], "call_complete")
        self.assertIsNone(renew_policy.decide(p)["proposal"])

    def test_one_open_request_survives_restart_without_duplicate(self):
        p = repaired(request())
        action = policy.decide(p)
        held = policy.decide(dict(p, memory=action["memory"], outcome=None))
        self.assertIsNone(held["proposal"])
        self.assertEqual(held["reason"], "pending")
        for case in ("actor", "request", "unsettled", "wrong_wear", "credit", "sequence",
                     "other_generator", "duplicate", "office", "budget", "late"):
            attempt = draw(p, action)
            result = attempt["outcome"]
            event = result["events"][0]
            if case == "actor":
                result["provenance"]["player_id"] = "player.Guest"
            elif case == "request":
                result["request_id"] = "stale"
            elif case == "unsettled":
                result["settled"] = False
            elif case == "wrong_wear":
                event["payload"]["to"] += 1
            elif case == "credit":
                event["payload"]["energy_delta"] = 5
            elif case == "sequence":
                event["sequence"] -= 1
            elif case == "other_generator":
                event["payload"]["entity_id"] = "entity.other"
            elif case == "duplicate":
                result["events"].append(event)
            elif case == "office":
                event["payload"]["acting_for"] = "org.other"
            elif case == "budget":
                result["observation"]["budgets"]["energy"] -= 1
            else:
                result["observation"]["cycle"] += 12
                attempt["observation"]["cycle"] += 12
            decision = policy.decide(attempt)
            self.assertEqual(decision["memory"], action["memory"], case)
            self.assertIsNone(decision["proposal"], case)

    def test_guest_wear_never_credited_and_floor_protected(self):
        p = repaired(request())
        first = policy.decide(p)
        settled = draw(p, first)
        # A visitor draws between Atlas's receipt and its next observation.
        settled["observation"]["sequence"] += 1
        settled["observation"]["location"]["entities"][0]["condition"] -= 2
        paid = policy.decide(settled)
        self.assertEqual(paid["memory"]["call"]["gained"], 4)
        p = dict(settled, outcome=None, memory=paid["memory"])
        self.assertIsNone(policy.decide(tick(p, 2))["proposal"])
        ready = tick(p, 3)
        self.assertEqual(policy.decide(ready)["reason"], "balance_recharge")
        for case in ("expired", "low", "unclaimed", "not_offered", "changed", "lost_office"):
            blocked = deepcopy(ready)
            o = blocked["observation"]
            if case == "expired":
                blocked = tick(p, 12)
            elif case == "low":
                o["location"]["entities"][0]["condition"] = 34
            elif case == "unclaimed":
                o["unclaimed_lines"].append("The generator is unclaimed.")
            elif case == "not_offered":
                o["affordances"][-1]["available"] = False
            elif case == "changed":
                o["affordances"][-1]["requires"] = {"compute": 1}
            else:
                o["organizations"][0]["offices"][0]["status"] = "VACANT"
            self.assertIsNone(policy.decide(blocked)["proposal"], case)

    def test_partial_credits_are_carried_once_and_archive_is_revalidated(self):
        p = repaired(request())
        first = policy.decide(p)
        paid_input = draw(p, first)
        paid = policy.decide(paid_input)
        p = dict(paid_input, memory=paid["memory"], outcome=None)
        replay = policy.decide(dict(p, outcome=paid_input["outcome"]))
        self.assertIsNone(replay["proposal"])
        self.assertEqual(replay["memory"], p["memory"])
        second_visit = lapse(p, 2)
        renew = policy.decide(second_visit)
        self.assertEqual(renew["reason"], "call_harvest")
        self.assertEqual(renew["memory"]["call"]["initial"]["energy"], 64)
        self.assertEqual(renew["memory"]["call_history"][0]["gained"], 4)
        p = settle(second_visit, renew, 0)
        for key, value in (("gained", 8), ("recharges", []), ("spent", 0)):
            bad = deepcopy(p)
            bad["memory"]["call_history"][0][key] = value
            self.assertIsNone(policy.decide(bad)["proposal"])
        for key, value in (("gained", 8), ("before", 28), ("generator", "other"),
                           ("request_id", "unsupported"), ("cycle", 0)):
            bad = deepcopy(p)
            bad["memory"]["call_history"][0]["recharges"][0][key] = value
            self.assertIsNone(policy.decide(bad)["proposal"], key)

    def test_exact_pending_request_and_failed_recharge_never_pay(self):
        p = repaired(request())
        first = policy.decide(p)
        attempt = draw(p, first)
        attempt["memory"]["call"]["pending"]["id"] = "restart." + "0"*32
        attempt["outcome"]["request_id"] = "restart." + "0"*32
        self.assertEqual(policy.decide(attempt)["memory"], attempt["memory"])
        first = policy.decide(p)
        refusal = dict(ok=False, settled=False, request_id=first["request_id"],
                       provenance=dict(player_id="player.Atlas"), events=[])
        stopped = policy.decide(dict(p, outcome=refusal, memory=first["memory"]))
        self.assertIsNone(stopped["proposal"])
        self.assertEqual(stopped["memory"]["call"]["gained"], 0)
        self.assertIsNone(policy.decide(tick(dict(p, outcome=None, memory=stopped["memory"]), 3))["proposal"])
