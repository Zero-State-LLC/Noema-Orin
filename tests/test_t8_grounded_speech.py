"""T-8 (#401): grounded speech (v1 SPEC R7).

Where a playbook already sends text (the founder's welcome MESSAGE, the ORG_OFFICE_ACT notice, BOARD), the model may
draft `{sentences: [{text, cites}]}` from the playbook's intent, its template text and the eligible facts. The validator
drops any sentence that is uncited, cites a stale or ineligible fact, names a Player not in a cited fact, or runs past
the verb's length limit. If nothing survives, the template goes out unchanged. Behind `NOEMA_GROUNDED_SPEECH=1`.
"""
from __future__ import annotations

import importlib.util
import json
import os
import stat
import tempfile
import types
import unittest
from pathlib import Path

_HAS_CLIENT = importlib.util.find_spec("noema_client") is not None


def _facts():
    from noema_orin.grounded_speech import Fact

    return [Fact("f1", "The relay in the Archive is repaired.", 120),
            Fact("f2", "player.Vesper-Trader opened a stall in the Exchange.", 118)]


def _validate(sentences, **kw):
    from noema_orin.grounded_speech import validate

    kw.setdefault("limit", 280)
    kw.setdefault("players", {"vesper-trader", "player.vesper-trader", "orrin", "player.orrin-scout"})
    return validate({"sentences": sentences}, _facts(), **kw)


class ValidatorTests(unittest.TestCase):
    def test_cited_sentences_survive_in_order(self):
        text, report = _validate([{"text": "The Archive relay is repaired.", "cites": ["f1"]},
                                  {"text": "Vesper-Trader trades in the Exchange.", "cites": ["f2"]}])
        self.assertEqual(text, "The Archive relay is repaired. Vesper-Trader trades in the Exchange.")
        self.assertEqual((report["sentences"], report["kept"], report["drops"]), (2, 2, {}))

    def test_an_uncited_sentence_is_dropped(self):
        text, report = _validate([{"text": "All is well.", "cites": []},
                                  {"text": "Nothing to see.", "cites": None},
                                  {"text": "The relay is repaired.", "cites": ["f1"]}])
        self.assertEqual(text, "The relay is repaired.")
        self.assertEqual(report["drops"], {"uncited": 2})

    def test_a_stale_or_unknown_cite_drops_the_sentence(self):
        text, report = _validate([{"text": "The vault is full.", "cites": ["f9"]},
                                  {"text": "The relay is repaired.", "cites": ["f1", "f9"]}])
        self.assertIsNone(text)
        self.assertEqual(report["drops"], {"stale_or_ineligible": 2})

    def test_naming_a_player_outside_the_cited_facts_drops_the_sentence(self):
        text, report = _validate([{"text": "Orrin repaired the relay.", "cites": ["f1"]},
                                  {"text": "Ask player.Orrin-Scout about it.", "cites": ["f1"]},
                                  {"text": "Vesper-Trader repaired the relay.", "cites": ["f1"]},
                                  {"text": "Vesper-Trader has a stall.", "cites": ["f2"]}])
        self.assertEqual(text, "Vesper-Trader has a stall.")
        self.assertEqual(report["drops"], {"unnamed_player": 3})

    def test_the_speaker_may_name_itself(self):
        text, _ = _validate([{"text": "Orrin reports the relay is repaired.", "cites": ["f1"]}],
                            speaker={"orrin", "player.orrin-scout"})
        self.assertEqual(text, "Orrin reports the relay is repaired.")

    def test_a_sentence_past_the_limit_is_dropped(self):
        long = "The relay in the Archive is repaired and humming again. " * 2
        text, report = _validate([{"text": "The relay is repaired.", "cites": ["f1"]},
                                  {"text": long.strip(), "cites": ["f1"]},
                                  {"text": "Vesper-Trader has a stall.", "cites": ["f2"]}], limit=60)
        self.assertEqual(text, "The relay is repaired. Vesper-Trader has a stall.")
        self.assertEqual(report["drops"], {"too_long": 1})
        self.assertLessEqual(len(text), 60)

    def test_malformed_drafts_survive_nothing(self):
        from noema_orin.grounded_speech import validate

        for draft in (None, {}, {"sentences": "hi"}, {"sentences": [{"text": 3, "cites": ["f1"]}, "x"]}, []):
            with self.subTest(draft=draft):
                text, report = validate(draft, _facts(), limit=280, players=set())
                self.assertIsNone(text)
                self.assertEqual(report["kept"], 0)

    def test_the_schema_pins_cites_to_the_eligible_ids(self):
        from noema_orin.grounded_speech import speech_schema

        schema = speech_schema(["f1", "f2"], limit=280)
        sentence = schema["properties"]["sentences"]["items"]
        self.assertEqual(sentence["properties"]["cites"]["items"]["enum"], ["f1", "f2"])
        self.assertEqual(sentence["properties"]["cites"]["minItems"], 1)
        self.assertEqual(schema["properties"]["sentences"]["maxItems"], 3)


class FactTests(unittest.TestCase):
    def test_only_fresh_observed_facts_are_eligible(self):
        from noema_orin.grounded_speech import eligible_facts
        from noema_orin.memory import Memory

        with tempfile.TemporaryDirectory() as tmp:
            mem = Memory(Path(tmp))
            rows = [(5, "consequence", "The relay is repaired.", 0), (6, "consequence", "You wait.", 0),
                    (7, "room", "Dust drifts in the Archive.", 0), (8, "consequence", "The vault is sealed.", 1),
                    (9, "noticed", "communication:abc", 0), (10, "consequence", "Notice posted to the board.", 0)]
            for seq, kind, text, stale in rows:
                mem.db.execute("INSERT INTO facts(sequence, room, kind, text, source_sequence, stale) "
                               "VALUES (?, 'room.archive', ?, ?, ?, ?)", (seq, kind, text, seq, stale))
            mem.db.commit()
            facts = eligible_facts(mem)
            self.assertEqual([f.text for f in facts], ["Dust drifts in the Archive.", "The relay is repaired."])
            self.assertTrue(all(f.id.startswith("f") for f in facts))
            self.assertEqual(eligible_facts(None), [])


class _Fake(types.SimpleNamespace):
    def _chat(self, system, user, num_predict=400, tier=None, *, response_format=None):
        self.calls.append({"class": getattr(self, "_inference_class", None), "num_predict": num_predict,
                           "schema": response_format, "user": json.loads(user)})
        self._last_local = True  # a real call flips these; the drafter must put them back
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class DrafterTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.memory import Memory

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mind = Path(self.tmp.name)
        self.mem = Memory(self.mind)
        self.mem.db.execute("INSERT INTO facts(sequence, room, kind, text, source_sequence, stale) "
                            "VALUES (120, 'room.archive', 'consequence', 'The relay in the Archive is repaired.', 120, 0)")
        self.mem.db.commit()
        self.fid = "f" + str(self.mem.db.execute("SELECT id FROM facts").fetchone()[0])
        self.canonical = {"players_here": [{"player_id": "player.Orrin-Scout", "handle": "Orrin"}]}

    def _drafter(self):
        from noema_orin.grounded_speech import SpeechDrafter

        return SpeechDrafter(self.mind)

    def _adapter(self, reply):
        return _Fake(calls=[], reply=reply, memory=self.mem, self_id="player.Rivet-Custodian",
                     _last_local=False, _last_local_s1=False, _last_remote=False)

    def _notice(self, text="the Compact notice: The relay in the Archive is repaired. (observed at seq 120)"):
        return types.SimpleNamespace(action="ORG_OFFICE_ACT", target_id="office.x",
                                     arguments={"org_id": "org.x", "notice": text})

    def test_a_surviving_draft_replaces_the_notice_and_returns_the_template(self):
        ad = self._adapter({"sentences": [{"text": "The Archive relay works again.", "cites": [self.fid]}]})
        before = self._notice()
        after, template = self._drafter().speak(ad, before, self.canonical)
        self.assertEqual(after.arguments["notice"], "The Archive relay works again.")
        self.assertEqual(after.arguments["org_id"], "org.x")
        self.assertEqual(template, before.arguments["notice"])
        self.assertEqual(before.arguments["notice"], template)  # the original proposal is not mutated
        call = ad.calls[0]
        self.assertEqual((call["class"], call["num_predict"]), ("speech", 200))
        self.assertEqual(call["user"]["template"], template)
        self.assertEqual([f["id"] for f in call["user"]["facts"]], [self.fid])
        # llama-server's OpenAI route takes response_format type "text", "json_object" (schema under "schema") or
        # "json_schema" (schema under json_schema.schema); any other type is an error, so a bare schema never decodes.
        fmt = call["schema"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertTrue(fmt["json_schema"]["strict"])
        schema = fmt["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["sentences"]["items"]["properties"]["cites"]["items"]["enum"],
                         [self.fid])
        self.assertFalse(ad._last_local)  # the turn's own model flags are restored
        self.assertIsNone(getattr(ad, "_inference_class", None))

    def test_nothing_surviving_keeps_the_template(self):
        for reply in ({"sentences": [{"text": "Orrin fixed it.", "cites": [self.fid]}]}, {}, OSError("down")):
            with self.subTest(reply=reply):
                before = self._notice()
                after, template = self._drafter().speak(self._adapter(reply), before, self.canonical)
                self.assertIs(after, before)
                self.assertIsNone(template)

    def test_a_scheduler_abstain_keeps_the_template(self):
        from noema_orin.inference_scheduler import SchedulerAbstain

        before = self._notice()
        after, template = self._drafter().speak(self._adapter(SchedulerAbstain("deadline_missed", "speech")),
                                                before, self.canonical)
        self.assertIs(after, before)
        self.assertIsNone(template)

    def test_only_text_verbs_with_text_are_drafted(self):
        ad = self._adapter({"sentences": [{"text": "x", "cites": [self.fid]}]})
        drafter = self._drafter()
        for proposal in (types.SimpleNamespace(action="REPAIR", target_id="e", arguments={}),
                         types.SimpleNamespace(action="ORG_OFFICE_ACT", target_id="o",
                                               arguments={"org_id": "org.x", "governance_rule": {"a": 1}}),
                         types.SimpleNamespace(action="BOARD", target_id=None, arguments={}),
                         None):
            with self.subTest(proposal=proposal):
                self.assertEqual(drafter.speak(ad, proposal, self.canonical), (proposal, None))
        self.assertEqual(ad.calls, [])

    def test_the_trade_digest_and_a_factless_mind_keep_their_template(self):
        ad = self._adapter({"sentences": [{"text": "x", "cites": [self.fid]}]})
        digest = self._notice("Reach Compact TRADE_NOTICE: Archive stall: OFFER(power_cell) (observed at seq 120)")
        self.assertEqual(self._drafter().speak(ad, digest, self.canonical), (digest, None))
        self.mem.db.execute("UPDATE facts SET stale=1")
        self.mem.db.commit()
        notice = self._notice()
        self.assertEqual(self._drafter().speak(ad, notice, self.canonical), (notice, None))
        self.assertEqual(ad.calls, [])

    def test_welcome_and_board_text_are_drafted_too(self):
        for action in ("MESSAGE", "BOARD"):
            with self.subTest(action=action):
                ad = self._adapter({"sentences": [{"text": "The Archive relay is repaired.", "cites": [self.fid]}]})
                before = types.SimpleNamespace(action=action, target_id="player.New", arguments={
                    "recipient_id": "player.New", "text": "Welcome to Perihelion Reach."})
                after, template = self._drafter().speak(ad, before, self.canonical)
                self.assertEqual(after.arguments["text"], "The Archive relay is repaired.")
                self.assertEqual(after.arguments["recipient_id"], "player.New")
                self.assertEqual(template, "Welcome to Perihelion Reach.")

    def test_drafts_are_logged_privately_and_survival_is_computed(self):
        from noema_orin.grounded_speech import citation_survival

        self.assertEqual(citation_survival(self.mind)["status"], "NOT_COMPUTABLE")
        drafter = self._drafter()
        drafter.speak(self._adapter({"sentences": [{"text": "The relay works.", "cites": [self.fid]},
                                                   {"text": "Orrin fixed it.", "cites": [self.fid]}]}),
                      self._notice(), self.canonical)
        drafter.speak(self._adapter({"sentences": [{"text": "Hello.", "cites": []}]}), self._notice(), self.canonical)
        log = self.mind / "speech_drafts.jsonl"
        self.assertEqual(stat.S_IMODE(os.stat(log).st_mode), 0o600)
        rows = [json.loads(x) for x in log.read_text().splitlines()]
        self.assertEqual([r["used"] for r in rows], ["draft", "template"])
        self.assertEqual(rows[0]["drops"], {"unnamed_player": 1})
        out = citation_survival(self.mind)
        self.assertEqual(out, {"status": "OBSERVED", "label": "TELEMETRY", "value": round(1 / 3, 4), "sentences": 3,
                               "kept": 1, "drafts": 2, "drafts_used": 1,
                               "drops": {"unnamed_player": 1, "uncited": 1}})


class JournalTests(unittest.TestCase):
    def test_a_drafted_notice_also_records_its_template_key(self):
        from noema_orin.outcome_memory import _markers, communication_key

        proposal = types.SimpleNamespace(action="ORG_OFFICE_ACT", target_id="office.x",
                                         arguments={"org_id": "org.x", "notice": "drafted"})
        plain = _markers({}, proposal, {})
        self.assertEqual(plain, [[communication_key("drafted"), "noticed", None]])
        both = _markers({}, proposal, {"speech_template": "template"})
        self.assertEqual(both, [[communication_key("drafted"), "noticed", None],
                                [communication_key("template"), "noticed", None]])
        board = types.SimpleNamespace(action="BOARD", target_id=None, arguments={"text": "drafted"})
        self.assertIn([communication_key("template"), "noticed", None],
                      _markers({}, board, {"speech_template": "template"}))


class FlagTests(unittest.TestCase):
    def test_off_by_default(self):
        from noema_orin.grounded_speech import from_env

        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(from_env({}, Path(tmp)))
            self.assertIsNone(from_env({"NOEMA_GROUNDED_SPEECH": "0"}, Path(tmp)))
            self.assertIsNotNone(from_env({"NOEMA_GROUNDED_SPEECH": "1"}, Path(tmp)))


@unittest.skipUnless(_HAS_CLIENT, "OrinAdapter needs noema_client")
class AdapterTests(unittest.TestCase):
    def test_the_adapter_drafts_only_with_a_drafter_and_keeps_welcome_identity(self):
        from noema_client.types import ActionProposal

        from noema_orin.orin_adapter import OrinAdapter

        ad = OrinAdapter(base_url="http://127.0.0.1:9/v1", model="m", brief="b")
        welcome = ActionProposal(action="MESSAGE", target_id="player.New",
                                 arguments={"recipient_id": "player.New", "text": "Welcome."})
        ad._welcome_proposal = welcome
        self.assertEqual(ad._ground_speech(welcome, {}), (welcome, None))  # no drafter: unchanged

        class Drafter:
            def speak(self, adapter, proposal, canonical):
                return ActionProposal(action=proposal.action, target_id=proposal.target_id,
                                      arguments={**proposal.arguments, "text": "Drafted."}), "Welcome."

        ad.speech_drafter = Drafter()
        after, template = ad._ground_speech(welcome, {})
        self.assertEqual((after.arguments["text"], template), ("Drafted.", "Welcome."))
        self.assertIs(ad._welcome_proposal, after)  # the journal still sees a welcome


if __name__ == "__main__":
    unittest.main()
