"""D-124 authority: owner decisions plus the 9462493 quote, pinned by SHA-256.

The D-124 entry is checked line by line against an allowlist of known line
types; every other line fails:

- the exact `## D-124:` heading (pinned as D124_HEADING, also by SHA-256);
- one exact Authority bullet (pinned as AUTHORITY_LINE, also by SHA-256)
  that records the 2026-12-01 owner confirmations and cites commit
  `9462493`;
- one exact header for the terminal-proof rule (owner decision, text verbatim
  from commit `9462493`), then a blank line, then exactly one `  > ` quote
  line holding that commit's text, then a blank line;
- the exact owner-decision bullets listed in KNOWN_OWNER_DECISION_LINES (11
  bullets; with the 9462493 quote this is 12 owner decisions), in
  that order. Each bullet's body (the text after the stamp) is also pinned by
  SHA-256.

A plain bullet, a bold name that labels itself an owner statement, an extra
quote line, a leftover PROPOSED marker, a body edit, or any other line fails.
The quoted text is pinned by its SHA-256, which equals the SHA-256 of the
rule line added in commit `9462493` with its leading "- " removed (checked
when the #343 guard was written; CI checkouts are shallow, so the commit is
not read here).
"""
from hashlib import sha256
from pathlib import Path
import re
import unittest

DECISIONS = Path(__file__).resolve().parents[1] / 'DECISIONS.md'
OWNER_RULE = ('**Terminal proof received before backend death (operator confirmed).** A peer may commit a fully '
              'received terminal frame after the backend dies if it received the whole frame before death, '
              'authenticates it for the exact request, verifies the matching batch fence and closure, and holds the '
              'current-writer guard through the #333 commit. A lost ACK does not invalidate that proof. Process exit '
              'alone, a partial or uncertain frame, or a revoked writer does not release the hold. Applies to the '
              'off-board `COMPLETED` path under #330; no new cancellation proof or process-exit recovery rule.')
OWNER_RULE_SHA256 = '8bd19f5787e83e351b53e36c2e58af96ebf4e29573e5e7d699c82f8b9784203a'
STAMP_731 = 'Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat).'
STAMP_734 = 'Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat).'
RECORDED_HEADER = ("- **Terminal proof received before backend death. "
                   "Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). "
                   "Text verbatim from commit `9462493`:**")
D124_HEADING = '## D-124: native CPU receipt lab boundaries for #337 (2026-12-01)'
D124_HEADING_SHA256 = '37528a1922c92b51effb6f2a98ec7c89ac3267d38289e98fdcdfeaefebafc69a'
AUTHORITY_LINE = (
    '- **Authority (ADVERSARY M2).** The terminal-proof rule and the five bullets that follow it are owner '
    'decisions (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). The Timeout hold release, Crash after receipt, '
    'NEVER_STARTED tombstones, #337 closure, Global single hold, and Enforcement timing bullets are owner '
    'decisions (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). The terminal-proof text is copied verbatim from '
    'commit `9462493` ("Record owner-confirmed D-124 rule for terminal frames received before death", '
    '2026-12-01 6:03 AM PT, on PR #340), which the owner confirmed as his own decision. A later change to these '
    'bullets needs a new owner confirmation cited here.'
)
AUTHORITY_LINE_SHA256 = '7e7e67f61dc29a018fddc11e75952b39e2558bcd30e57a186421ff32216d558f'
OWNER_DECISION = re.compile(r"^- \*\*([A-Za-z0-9_ ,`#()-]+)\.\*\* "
                            r"(Owner decision \(Danny, 2026-12-01 7:3[14] AM PT, confirmed in chat\)\.) \S.*$")
KNOWN_OWNER_DECISION_LINES = [
    '- **Normative model.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). The merged #333 single-hold fixture (`src/noema_orin/terminal_reservation.py`) stays normative for Orin and for #337. The two-slot ledger carried in #339 (`docs/agency/rollout/native-cpu-review/`) is a lab-only model; evidence against it does not satisfy #337 closure. Mapping: `docs/agency/rollout/native-cpu-review/MAPPING-333.md`.',
    '- **HTTP is not completion.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). Only a durable `COMPLETED` receipt counts as completion; HTTP status and tokens never do. This stays a written rule; no `src/` change until an Orin consumer exists.',
    '- **Empty prompts.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). In the lab, an empty prompt is rejected before the hold is claimed and the exact reservation is tombstoned `NEVER_STARTED`.',
    '- **Server time limit.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). A llama.cpp server-side time limit (`t_max_predict_ms`) is a local timeout under #330: no `COMPLETED` publish, the hold is retained.',
    '- **Boundaries.** Owner decision (Danny, 2026-12-01 7:31 AM PT, confirmed in chat). Review artifact only; no release, resident inference, service change or live admission. #337 remains open.',
    '- **Timeout hold release.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). After `t_max_predict_ms` fires, the hold is released automatically only after the process is confirmed dead and a durable `FAILED` receipt is written. Until an Orin consumer exists this stays a written rule with no `src/` change.',
    '- **Crash after receipt.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). If `COMPLETED` is durable and the process dies before replying, a same-key retry returns the stored result and nothing reruns.',
    '- **NEVER_STARTED tombstones.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). `NEVER_STARTED` tombstones are kept at least as long as their matching reservations; pruning is undecided.',
    '- **#337 closure.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). #337 closes only with a native CPU run on the #333 single-hold fixture producing durable `COMPLETED` receipts, plus one ADVERSARY pass on that evidence, plus Danny\'s explicit yes. CI alone never counts.',
    '- **Global single hold.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). At most one `RESERVED` or `RUNNING` hold may exist across all keys, and every gate and script must check every hold, not only the named key. It is enforced in code by the #344 gate fix (`854b715`).',
    '- **Enforcement timing.** Owner decision (Danny, 2026-12-01 7:34 AM PT, confirmed in chat). The global single-hold rule is enforced in code now, via the #344 gate fix. Auto-release stays a written rule with no `src/` change until an Orin consumer exists.',
]
KNOWN_OWNER_DECISION_BODY_SHA256 = {
    'Normative model': '34cbb8eddd12601a9bbfad52405fea3b2fc358c305b24bf0c59b0b8b7cef6214',
    'HTTP is not completion': '77067077e96b618cb34baed05aa8cd651badc3e273e835d4c2c9bdf449b7e881',
    'Empty prompts': 'ca71899e099740fa79cd3f60f78eb6f10c48d3f044a2c003377db0be271e9a4c',
    'Server time limit': '76bbaeebde9b41cf7c2ca3831d50c67463f7ed889f16f7d1ee9e04b9c2480ea6',
    'Boundaries': '62b5bbfb24221f5db145fc94f763dddeaf1bbbc8fea851e4117c234c5f6a7f3d',
    'Timeout hold release': '1eedea82bcb127edad82199cb14705d1a6576aa8cb578c597aab1b50155844c4',
    'Crash after receipt': 'e4a255a294277109f319e0b3592d46f893d6806a974c83de214a9a8537a06477',
    'NEVER_STARTED tombstones': '3e22ec3edc90d69e20c23ee912eb98122fbb21f15b2e2ef3e8e37d1205dc48ec',
    '#337 closure': '146803779e326d2d5079798fe59d2ef231e6df1edffe7bdd8db84325fa9399ef',
    'Global single hold': '16613eb15acfed88efa9928b3f310bdeb7425dc285658454416ee7f96ac8b164',
    'Enforcement timing': '1209b9b0e31c9d83c53a60983d5fa4730742a0c6a1a2103f1c462e5cffa6430f',
}


def _stamp_and_body(line):
    match = OWNER_DECISION.match(line)
    if not match:
        return None, None, None
    name, stamp = match.group(1), match.group(2)
    body = line.split(stamp, 1)[1].lstrip()
    return name, stamp, body


def d124(text=None):
    text = DECISIONS.read_text() if text is None else text
    start = text.index('## D-124:')
    following = text.find('\n## ', start + 1)
    return text[start:following if following != -1 else len(text)]


def violations(entry):
    """Every line of the D-124 entry that is not an allowed line type, plus structure errors."""
    lines = entry.rstrip('\n').split('\n')
    problems, decided = [], []
    authority = recorded = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if index == 0 and line == D124_HEADING:
            pass
        elif line == '':
            pass
        elif line == AUTHORITY_LINE:
            authority += 1
        elif line == RECORDED_HEADER:
            recorded += 1
            if lines[index + 1:index + 3] != ['', '  > ' + OWNER_RULE]:
                problems.append('recorded rule header not followed by exactly the 9462493 quote')
            index += 2  # the blank line and the quote line are part of this block
        elif line in KNOWN_OWNER_DECISION_LINES:
            decided.append(line)
        elif OWNER_DECISION.match(line):
            name, stamp, body = _stamp_and_body(line)
            problems.append('owner-decision text changed: ' + name)
        else:
            problems.append('line not allowed in D-124: ' + line[:80])
        index += 1
    if authority != 1:
        problems.append(f'expected one Authority bullet, found {authority}')
    if recorded != 1:
        problems.append(f'expected one recorded rule block, found {recorded}')
    if sum(line.lstrip().startswith('>') for line in lines) != 1:
        problems.append('D-124 must hold exactly one quote line')
    if decided != KNOWN_OWNER_DECISION_LINES:
        problems.append('owner-decision bullets must match the pinned lines in order')
    for line in decided:
        name, stamp, body = _stamp_and_body(line)
        expected = KNOWN_OWNER_DECISION_BODY_SHA256.get(name)
        if expected is None or sha256(body.encode()).hexdigest() != expected:
            problems.append('owner-decision body hash mismatch: ' + str(name))
    return problems


class D124AuthorityTests(unittest.TestCase):
    def test_quoted_rule_is_the_9462493_text(self):
        self.assertEqual(sha256(OWNER_RULE.encode()).hexdigest(), OWNER_RULE_SHA256)
        self.assertIn('\n  > ' + OWNER_RULE + '\n', d124())

    def test_owner_decision_bodies_match_pinned_hashes(self):
        self.assertEqual(len(KNOWN_OWNER_DECISION_LINES), 11)
        self.assertEqual(len(KNOWN_OWNER_DECISION_LINES), len(KNOWN_OWNER_DECISION_BODY_SHA256))
        for line in KNOWN_OWNER_DECISION_LINES:
            name, stamp, body = _stamp_and_body(line)
            self.assertIn(name, KNOWN_OWNER_DECISION_BODY_SHA256)
            self.assertEqual(sha256(body.encode()).hexdigest(), KNOWN_OWNER_DECISION_BODY_SHA256[name], name)
        self.assertEqual(sha256(D124_HEADING.encode()).hexdigest(), D124_HEADING_SHA256)
        self.assertEqual(sha256(AUTHORITY_LINE.encode()).hexdigest(), AUTHORITY_LINE_SHA256)
        entry = d124()
        self.assertTrue(entry.startswith(D124_HEADING + '\n'))
        self.assertIn('\n' + AUTHORITY_LINE + '\n', entry)

    def test_every_d124_line_is_an_allowed_type(self):
        self.assertEqual(violations(d124()), [])

    def test_rule_is_not_labelled_as_the_owners_words(self):
        entry = d124()
        self.assertNotIn('Owner statement', entry)
        self.assertNotIn('owner commit', entry)
        self.assertNotIn("PROPOSED, pending the owner's own words", entry)
        self.assertNotIn("the owner's own words are not in this repository", entry)

    # Each mutant must be caught (ADVERSARY #343 A2 bypasses i to iv, plus
    # stamp/header leftovers, body edits, a missing bullet, a second Authority
    # bullet, a wrong stamp, and a reordering).
    def test_guard_fails_on_mutants(self):
        entry = d124()
        proposed_leftover = next(line for line in entry.split('\n') if line.startswith('- **Empty prompts.**'))
        timing_line = next(line for line in entry.split('\n') if line.startswith('- **Enforcement timing.**'))
        time_limit = next(line for line in entry.split('\n') if line.startswith('- **Server time limit.**'))
        normative = next(line for line in entry.split('\n') if line.startswith('- **Normative model.**'))
        mutants = {
            'plain bullet': entry + '- Live admission is approved for Orin.\n',
            'self-labelled owner bullet': entry + '- **Live admission. Owner statement, verbatim:** approved.\n',
            'bold name with an asterisk': entry + '- **Live *admission*.** approved.\n',
            'extra quote line': entry.replace('  > ' + OWNER_RULE + '\n', '  > ' + OWNER_RULE + '\n  > Process exit is proof.\n'),
            'one word of the quote edited': entry.replace('A lost ACK does not', 'A lost ACK does'),
            'owner-decision stamp removed': entry.replace(proposed_leftover, proposed_leftover.replace(
                ' ' + STAMP_731, '')),
            'second Authority bullet': entry + '- **Authority (ADVERSARY M2).** The terminal-proof rule and the bullets '
                                       'below are owner decisions (Danny, 2026-12-01 7:31 AM PT, confirmed in chat; extra). '
                                       '7:34 AM PT, confirmed in chat. commit `9462493`.\n',
            'old owner label': entry.replace(RECORDED_HEADER, '- **Terminal proof received before backend death. '
                                             'Owner statement, verbatim (commit `9462493`):**'),
            'owner-decision bullet deleted': entry.replace(proposed_leftover + '\n', ''),
            'reverted to PROPOSED': entry.replace(proposed_leftover, proposed_leftover.replace(
                STAMP_731, "PROPOSED, pending the owner's own words.")),
            'old recorded header': entry.replace(
                RECORDED_HEADER,
                "- **Terminal proof received before backend death. Recorded as operator-confirmed in commit "
                "`9462493` (the owner's own words are not in this repository); text verbatim from that commit:**"),
            'wrong stamp on Enforcement timing': entry.replace(timing_line, timing_line.replace(STAMP_734, STAMP_731)),
            'retained flipped to released': entry.replace(time_limit, time_limit.replace(
                'the hold is retained', 'the hold is released')),
            'stays normative flipped to is advisory': entry.replace(normative, normative.replace(
                'stays normative', 'is advisory')),
            'Authority did not confirm': entry.replace(
                'which the owner confirmed as his own decision',
                'which the owner did not confirm as his own decision'),
            'Authority does not need confirmation': entry.replace(
                'needs a new owner confirmation',
                'does not need a new owner confirmation'),
            'Authority five bullets to four': entry.replace('the five bullets', 'the four bullets'),
            'Authority drops Crash after receipt': entry.replace('Crash after receipt, ', ''),
            'D-124 heading edit': entry.replace(D124_HEADING, D124_HEADING.replace('#337', '#336')),
        }
        for name, mutant in mutants.items():
            with self.subTest(name):
                self.assertNotEqual(mutant, entry)
                self.assertTrue(violations(mutant), name)

    def test_guard_fails_on_the_pre_m2_entry(self):
        pre_m2 = ('## D-124: native CPU receipt lab boundaries for #337 (2026-12-01)\n'
                  '- **Normative model.** The merged #333 single-hold fixture stays normative.\n'
                  '- ' + OWNER_RULE + '\n')
        self.assertTrue(violations(pre_m2))


if __name__ == '__main__':
    unittest.main()
