"""ADVERSARY M2: D-124 cites owner authority or says it is only proposed.

Every D-124 bullet must either be the owner statement quoted verbatim or be
marked PROPOSED. Promoting a bullet requires quoting the owner's own words,
which this guard cannot supply.
"""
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


def d124():
    text = DECISIONS.read_text()
    start = text.index('## D-124:')
    following = text.find('\n## ', start + 1)
    return text[start:following if following != -1 else len(text)]


class D124AuthorityTests(unittest.TestCase):
    def test_owner_rule_is_quoted_verbatim_with_its_commit(self):
        entry = d124()
        self.assertIn('\n  > ' + OWNER_RULE + '\n', entry)
        self.assertIn('commit `9462493`', entry)

    def test_every_other_bullet_is_marked_proposed(self):
        bullets = re.findall(r'^- \*\*([^*]+)\*\*(.*)$', d124(), re.M)
        names = [name for name, _ in bullets]
        self.assertIn('Authority (ADVERSARY M2).', names)
        unconfirmed = [(name, rest) for name, rest in bullets
                       if not name.startswith('Authority') and 'Owner statement, verbatim' not in name]
        self.assertGreaterEqual(len(unconfirmed), 5)
        for name, rest in unconfirmed:
            self.assertTrue(rest.lstrip().startswith("PROPOSED, pending the owner's own words."), name)


if __name__ == '__main__':
    unittest.main()
