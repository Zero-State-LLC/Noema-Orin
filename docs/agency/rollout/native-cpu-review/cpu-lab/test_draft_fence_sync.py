"""D1/F6 seam test: per-context sync counts at the draft fence, call presence only.

On CPU, llama_synchronize waits on nothing observable, so run_cpu_draft_fence.py
cannot tell whether the draft context was synchronized. This test replaces
llama_synchronize with a counter, compiles the lab's real fence() from the
patched tree against it, and checks that each fence synchronizes the target
once and, when present, the draft once. A source check then requires every
fence site in server-context.cpp, and the header's receipt path, to pass the
draft context. Each check is also run against a mutant without the draft sync,
and must fail there.

This proves call presence per context, not drain: whether a draft context with
queued accelerator work is actually drained stays NOT_COMPUTABLE on CPU.
Needs g++ and SQLite headers (the lab build already requires both). Layout as
the other cpu-lab scripts: the patched llama.cpp tree is ../llama-receipt-lab.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
LAB = HERE.parent / 'llama-receipt-lab'
SERVER = LAB / 'tools/server'
HEADER = SERVER / 'noema-cpu-receipt-lab.h'
CONTEXT = SERVER / 'server-context.cpp'
DRAFT_SYNC = 'if (draft) { llama_synchronize(draft); }'

PROBE = r'''
#include "noema-cpu-receipt-lab.h"
#include <cstdio>
#include <map>

static std::map<const llama_context *, int> syncs;
extern "C" void llama_synchronize(llama_context * ctx) { ++syncs[ctx]; }

int main() {
    auto * target = reinterpret_cast<llama_context *>(0x1000);
    auto * draft = reinterpret_cast<llama_context *>(0x2000);
    noema_cpu_lab::fence(target, draft);
    std::printf("with_draft target=%d draft=%d contexts=%zu\n", syncs[target], syncs[draft], syncs.size());
    syncs.clear();
    noema_cpu_lab::fence(target, nullptr);
    std::printf("without_draft target=%d contexts=%zu\n", syncs[target], syncs.size());
    return 0;
}
'''

# Every lab fence entry point in server-context.cpp, with the number of sites.
SITES = {'fence': 3, 'retired': 1, 'close_batch': 2}


def sync_counts(header_dir):
    """Compile the probe against the given header directory and return its output lines."""
    with tempfile.TemporaryDirectory(prefix='nm-draft-sync-') as scratch:
        source, binary = Path(scratch) / 'probe.cpp', Path(scratch) / 'probe'
        source.write_text(PROBE)
        subprocess.run(['g++', '-std=c++17', '-O0', '-w', f'-I{header_dir}', f'-I{LAB / "include"}',
                        f'-I{LAB / "ggml/include"}', str(source), '-o', str(binary), '-lsqlite3'],
                       check=True, capture_output=True, timeout=120)
        return subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=10).stdout.split('\n')


def counts_ok(lines):
    return lines[:2] == ['with_draft target=1 draft=1 contexts=2', 'without_draft target=1 contexts=1']


def site_problems(context_text, header_text):
    """Return a list of fence sites that do not hand the draft context to the fence."""
    problems = []
    for name, expected in SITES.items():
        calls = re.findall(r'noema_cpu_lab::' + name + r'\(([^;]*?)\);', context_text)
        if len(calls) != expected:
            problems.append(f'{name}: {len(calls)} sites, expected {expected}')
        problems += [f'{name}({args})' for args in calls if args.split(',')[-1].strip() != 'ctx_dft']
    # Header receipt path: retired() and close_batch() must reach fence(target, draft).
    if len(re.findall(r'\n    fence\(target, draft\);', header_text)) != 1:
        problems.append('retired(): fence(target, draft) missing')
    if 'retired(task, target, draft);' not in header_text:
        problems.append('close_batch(): draft not passed to retired()')
    if DRAFT_SYNC not in header_text:
        problems.append('fence(): draft sync missing')
    return problems


class DraftFenceSyncTests(unittest.TestCase):
    def test_fence_synchronizes_target_and_draft_once_each(self):
        self.assertTrue(counts_ok(sync_counts(SERVER)), sync_counts(SERVER))

    def test_every_fence_site_passes_the_draft_context(self):
        self.assertEqual(site_problems(CONTEXT.read_text(), HEADER.read_text()), [])

    def test_count_fails_on_mutant_without_draft_sync(self):
        header = HEADER.read_text()
        self.assertEqual(header.count(DRAFT_SYNC), 1)
        with tempfile.TemporaryDirectory(prefix='nm-draft-mutant-') as scratch:
            for name in ('noema-cpu-receipt-lab.h',):
                shutil.copy(SERVER / name, scratch)
            (Path(scratch) / 'noema-cpu-receipt-lab.h').write_text(header.replace(DRAFT_SYNC, ''))
            lines = sync_counts(scratch)
        self.assertFalse(counts_ok(lines), lines)
        self.assertEqual(lines[0], 'with_draft target=1 draft=0 contexts=1')

    def test_site_check_fails_on_mutants(self):
        context, header = CONTEXT.read_text(), HEADER.read_text()
        dropped = context.replace('noema_cpu_lab::fence(ctx_tgt, ctx_dft);', 'noema_cpu_lab::fence(ctx_tgt, nullptr);', 1)
        self.assertNotEqual(dropped, context)
        self.assertTrue(site_problems(dropped, header))
        removed = context.replace('noema_cpu_lab::fence(ctx_tgt, ctx_dft);', 'llama_synchronize(ctx_tgt);', 1)
        self.assertTrue(site_problems(removed, header))
        self.assertTrue(site_problems(context, header.replace(DRAFT_SYNC, '')))
        self.assertTrue(site_problems(context, header.replace('retired(task, target, draft);', 'retired(task, target, nullptr);')))


if __name__ == '__main__':
    unittest.main()
