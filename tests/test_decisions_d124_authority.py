"""ADVERSARY M2 (#343 A1, A2): D-124 either cites the recorded rule or says PROPOSED.

The D-124 entry is checked line by line against an allowlist of known line
types; every other line fails:

- the `## D-124:` heading and blank lines;
- one Authority bullet;
- one exact header for the rule recorded as operator-confirmed in commit
  `9462493`, then a blank line, then exactly one `  > ` quote line holding that
  commit's text, then a blank line;
- bullets of the form `- **<name>.** PROPOSED, pending the owner's own words. ...`.

A plain bullet, a bold name that labels itself an owner statement, an extra
quote line, or any other line fails. The quoted text is pinned by its SHA-256,
which equals the SHA-256 of the rule line added in commit `9462493` with its
leading "- " removed (checked when this test was written; CI checkouts are
shallow, so the commit is not read here). Promoting a PROPOSED bullet needs the
owner's own words, which this guard cannot supply.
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
RECORDED_HEADER = ("- **Terminal proof received before backend death. Recorded as operator-confirmed in commit "
                   "`9462493` (the owner's own words are not in this repository); text verbatim from that commit:**")
AUTHORITY = re.compile(r'^- \*\*Authority \(ADVERSARY M2\)\.\*\* Only the terminal-proof rule below is recorded as '
                       r'operator-confirmed\. .*commit `9462493`.*not the owner\'s own words.*$')
PROPOSED = re.compile(r"^- \*\*([A-Za-z0-9 ,`#()-]+)\.\*\* PROPOSED, pending the owner's own words\. \S.*$")
KNOWN_PROPOSED = {'Normative model', 'HTTP is not completion', 'Empty prompts', 'Server time limit', 'Boundaries'}


def d124(text=None):
    text = DECISIONS.read_text() if text is None else text
    start = text.index('## D-124:')
    following = text.find('\n## ', start + 1)
    return text[start:following if following != -1 else len(text)]


def violations(entry):
    """Every line of the D-124 entry that is not an allowed line type, plus structure errors."""
    lines = entry.rstrip('\n').split('\n')
    problems, proposed = [], []
    authority = recorded = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        if index == 0 and line.startswith('## D-124: '):
            pass
        elif line == '':
            pass
        elif AUTHORITY.match(line):
            authority += 1
        elif line == RECORDED_HEADER:
            recorded += 1
            if lines[index + 1:index + 3] != ['', '  > ' + OWNER_RULE]:
                problems.append('recorded rule header not followed by exactly the 9462493 quote')
            index += 2  # the blank line and the quote line are part of this block
        elif PROPOSED.match(line):
            proposed.append(PROPOSED.match(line).group(1))
        else:
            problems.append('line not allowed in D-124: ' + line[:80])
        index += 1
    if authority != 1:
        problems.append(f'expected one Authority bullet, found {authority}')
    if recorded != 1:
        problems.append(f'expected one recorded rule block, found {recorded}')
    if sum(line.lstrip().startswith('>') for line in lines) != 1:
        problems.append('D-124 must hold exactly one quote line')
    missing = KNOWN_PROPOSED - set(proposed)
    if missing:
        problems.append('PROPOSED bullets missing: ' + ', '.join(sorted(missing)))
    return problems


class D124AuthorityTests(unittest.TestCase):
    def test_quoted_rule_is_the_9462493_text(self):
        self.assertEqual(sha256(OWNER_RULE.encode()).hexdigest(), OWNER_RULE_SHA256)
        self.assertIn('\n  > ' + OWNER_RULE + '\n', d124())

    def test_every_d124_line_is_an_allowed_type(self):
        self.assertEqual(violations(d124()), [])

    def test_rule_is_not_labelled_as_the_owners_words(self):
        entry = d124()
        self.assertNotIn('Owner statement', entry)
        self.assertNotIn('owner commit', entry)

    # Each mutant must be caught (ADVERSARY #343 A2 bypasses i to iv, plus others).
    def test_guard_fails_on_mutants(self):
        entry = d124()
        proposed_line = next(line for line in entry.split('\n') if line.startswith('- **Empty prompts.**'))
        mutants = {
            'plain bullet': entry + '- Live admission is approved for Orin.\n',
            'self-labelled owner bullet': entry + '- **Live admission. Owner statement, verbatim:** approved.\n',
            'bold name with an asterisk': entry + '- **Live *admission*.** approved.\n',
            'extra quote line': entry.replace('  > ' + OWNER_RULE + '\n', '  > ' + OWNER_RULE + '\n  > Process exit is proof.\n'),
            'one word of the quote edited': entry.replace('A lost ACK does not', 'A lost ACK does'),
            'PROPOSED marker removed': entry.replace(proposed_line, proposed_line.replace(
                " PROPOSED, pending the owner's own words.", '')),
            'second Authority bullet': entry + '- **Authority (ADVERSARY M2).** Only the terminal-proof rule below is '
                                       'recorded as operator-confirmed. commit `9462493` not the owner\'s own words.\n',
            'old owner label': entry.replace(RECORDED_HEADER, '- **Terminal proof received before backend death. '
                                             'Owner statement, verbatim (commit `9462493`):**'),
            'PROPOSED bullet deleted': entry.replace(proposed_line + '\n', ''),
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
