"""Credential-free deterministic actual-module scenarios. No live inputs or exports."""
from __future__ import annotations
import argparse
import dataclasses
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import tracemalloc
from types import SimpleNamespace as NS

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.memory import Memory, WorldMap
from noema_orin.scope import PersistenceScope
from noema_orin.institutional import assess_institution, propose_projects
from noema_orin.relationships import evaluate_relationships
from noema_orin.admission import SQLiteAdmission
from noema_orin.outcome_memory import OutcomeJournal
from noema_orin.civic_projects import SharedProjects
from noema_orin.consequence_eval import EvaluationTurn, evaluate as consequence_evaluate

MODULES = ('agenda', 'memory', 'scope', 'institutional', 'relationships', 'admission',
           'outcome_memory', 'consequence_eval', 'consequence', 'strategy', 'civic_projects')


def _scope(**changes):
    return PersistenceScope(**(dict(world_id='fixture.world', genesis_id='fixture.genesis',
        profile='hosted', protocol='fixture.v1', controller_id='fixture.controller',
        player_id='fixture.player') | changes))


def _ob(seq=1, condition=100):
    return dict(sequence=seq, world_id='fixture.world', genesis_id='fixture.genesis',
        self='fixture.player', resources={'energy': 8, 'compute': 8, 'storage': 8},
        location={'room_id': 'fixture.room', 'entities': [{'entity_id': 'fixture.target',
        'infra_type': 'relay', 'condition': condition}], 'exits': ['fixture.east']},
        organizations=[], open_contracts=[], scars=[], inventory=[])


def _step(target='fixture.target', **kw):
    return AgendaStep('REPAIR_INFRA', 'fixture.room', target, created_seq=1, expires_seq=100, **kw)


def _check(value):
    if not value:
        raise AssertionError('scenario invariant')


def _quiet(root):
    for seq in (1, 10, 20):
        c = _ob(seq)
        _check(assess_institution(c)['mode'] == 'QUIET_MONITORING')
        _check(propose_projects(c, 'custodian', options=[]) == [])
    return {'sessions': 3, 'unnecessary_repair_projects': 0}


def _restart(root):
    scope = _scope()
    with Memory.scoped(root, scope=scope) as m, WorldMap.scoped(root, scope=scope) as w:
        m.remember('FIXTURE_PRIVATE_SENTINEL', kind='observation', room='fixture.room', sequence=1)
        w.observe('fixture.room', 'Fixture', 1, ['fixture.east'], ['REPAIR'])
    a, b = _step(), _step('fixture.second')
    b.depends_on = [a.step_id]
    mgr = AgendaManager(steps=[b, a])
    _check(mgr.active_step(2) is a)
    mind = scope.private_path(root)
    mgr.save(mind)
    restored = AgendaManager.from_disk(mind)
    _check(restored.steps[0].depends_on == [a.step_id])
    restored.mark_progress(canonical=_ob(4, 40), before=_ob(3, 20), action='REPAIR',
        target_id='fixture.target', current_seq=4, outcome={'ok': True},
        evidence_id='fixture.receipt', step_id=a.step_id)
    _check(restored.active_step(5) is restored.steps[0])
    _check(restored.steps[1].status == 'done')
    with Memory.scoped(root, scope=scope) as m, WorldMap.scoped(root, scope=scope) as w:
        _check(bool(m.recall('FIXTURE_PRIVATE_SENTINEL')))
        _check(w.next_hop('fixture.room', 'fixture.east') == 'fixture.east')
    return {'sessions': 2, 'dependency_restored': True}


def _shortage(root):
    goal = _step(resource_requirements={'energy': 2}, milestones={'repair': 'pending'})
    mgr = AgendaManager(steps=[goal])
    eligibility = []
    for seq, budget in ((2, None), (3, {'energy': 1}), (4, {'energy': 2}), (5, None)):
        eligibility.append(mgr.active_step(seq, observed_budgets=budget) is not None)
        mgr.save(root)
        mgr = AgendaManager.from_disk(root)
    _check(eligibility == [False, False, True, False])
    c = _ob(condition=20)
    options = [{'action': 'REPAIR', 'target_id': 'fixture.target', 'raw': {'requires': {'energy': 2}}}]
    c['resources']['storage'] = 16
    _check(propose_projects(c, 'custodian', options=options)[0]['blocked_reason'] == 'INSUFFICIENT_MATERIAL_EVIDENCE')
    c['resources']['storage'] = 8
    _check(propose_projects(c, 'custodian', options=options)[0]['blocked_reason'] is None)
    # Bounded baseline is the actual compatibility scheduler without Phase II resource metadata.
    baseline = AgendaManager(steps=[_step()])
    baseline_eligibility = [baseline.active_step(seq, observed_budgets=b) is not None
                            for seq, b in ((2, None), (3, {'energy': 1}), (4, {'energy': 2}), (5, None))]
    return {'sessions': 4, 'phase2_eligible': eligibility, 'compatibility_eligible': baseline_eligibility,
            'comparison': 'METADATA_ABLATION_NOT_HISTORICAL_RELEASE'}


def _dependencies(root):
    failures = []
    for mode in ('missing', 'cyclic', 'failed'):
        a, b = _step(), _step('fixture.second')
        if mode == 'missing':
            a.depends_on = ['missing']
            steps = [a]
        elif mode == 'cyclic':
            a.depends_on, b.depends_on = [b.step_id], [a.step_id]
            steps = [a, b]
        else:
            a.status, a.blocked_reason = 'blocked', 'expired'
            b.depends_on = [a.step_id]
            steps = [a, b]
        mgr = AgendaManager(steps=steps)
        _check(mgr.active_step(2) is None)
        mgr.save(root)
        _check(AgendaManager.from_disk(root).active_step(3) is None)
        failures.append(mode)
    return {'sessions': 2, 'blocked_controls': len(failures)}


def _receipts(root):
    with Memory.scoped(root, scope=_scope()) as memory:
        goal = _step(milestones={'repair': 'pending'})
        dependent = _step('fixture.followup', depends_on=[goal.step_id])
        dependent.expires_seq = 200
        mgr = AgendaManager(steps=[goal, dependent])
        _check(mgr.active_step(2) is goal)
        _check(dependent.status == 'suspended')
        journal = OutcomeJournal(_scope().private_path(root))
        journal.begin_session()
        mgr.attach_dependency_receipts(journal.dependency_receipts)
        proposal = NS(action='REPAIR', target_id='fixture.target', arguments={})
        journal.note(_ob(2, 20), proposal, metadata={'goal_id': goal.step_id})
        mgr.retain_for_receipt(goal.step_id)
        _check(journal.reconcile(None, memory, mgr)['unknown'] == 1)
        _check(goal.status != 'done')
        # Receipt delivered after scheduling expiry, with original canonical consequence.
        mgr.active_step(101)
        mgr.save(_scope().private_path(root))
        mgr = AgendaManager.from_disk(_scope().private_path(root))
        mgr.attach_dependency_receipts(journal.dependency_receipts)
        receipt = NS(proposal=proposal, ok=True, failure=None, reason=None,
            result=NS(observation=_ob(3, 40), settled=True, raw={}, error=None))
        _check(journal.reconcile([receipt], memory, mgr)['accepted'] == 1)
        _check(mgr.steps[0].status == 'done' and mgr.steps[0].expires_seq == 100)
        _check(mgr.steps[0].milestones['repair'] == 'observed')
        # Earlier canonical proof arrived late. Only the original, still-live dependent recovers.
        _check(mgr.active_step(102) is mgr.steps[1])
        _check(mgr.steps[1].step_id == dependent.step_id and mgr.steps[1].expires_seq == 200)
        snapshot = mgr.steps[0].to_dict()
        _check(journal.reconcile([receipt], memory, mgr)['duplicate'] == 1)
        _check(snapshot == mgr.steps[0].to_dict())
        rejected = _step()
        other = AgendaManager(steps=[rejected])
        other.mark_progress(canonical=_ob(3, 40), before=_ob(2, 20), action='REPAIR',
            target_id='fixture.target', current_seq=3, outcome={'ok': False})
        _check(rejected.status != 'done')
    return {'sessions': 2, 'accepted_original': 1, 'duplicate': 1, 'unknown': 1, 'rejected_completion': 0}


def _roles(root):
    c = _ob(condition=20)
    c['organizations'] = [{'org_id': 'fixture.org', 'my_role': 'founder', 'offices': []}]
    c['scars'] = [{'scar_id': 'fixture.scar'}]
    options = [{'action': verb, 'target_id': target, 'raw': {'requires': {'energy': 1}}}
        for verb, target in [('CONTRACT_POST', 'fixture.org'), ('REPAIR', 'fixture.target'),
                             ('ATTEST', 'fixture.scar'), ('BOARD', 'fixture.room'), ('INSPECT', 'fixture.room')]]
    c['resources']['storage'] = 0
    c['location']['entities'].append({'entity_id': 'fixture.stall', 'infra_type': 'barter_stall', 'condition': 100})
    c['inventory'] = [{'item_id': 'fixture.item1', 'archetype': 'power_cell', 'condition': 100},
                      {'item_id': 'fixture.item2', 'archetype': 'power_cell', 'condition': 100}]
    options.append({'action': 'TRADE', 'target_id': 'fixture.stall', 'raw': {'requires': {'energy': 1}}})
    roles = ('founder', 'quartermaster', 'custodian', 'archivist', 'speaker', 'surveyor')
    projects = [propose_projects(c, role, options=options) for role in roles]
    _check(all(projects))
    _check(len({p[0]['project_id'] for p in projects}) == len(roles))
    ids = [p[0]['project_id'] for p in projects]
    c['sequence'] = 20
    _check(ids == [propose_projects(c, r, options=options)[0]['project_id'] for r in roles])
    for role, proposals in zip(roles, projects):
        goals = [AgendaStep.from_dict(g) for g in proposals[0]['goals']]
        manager = AgendaManager(steps=goals)
        directory = root / role
        directory.mkdir()
        manager.save(directory)
        restored = AgendaManager.from_disk(directory)
        _check(restored.steps[0].project['role'] == role)
        _check(restored.steps[0].status != 'done')
    return {'sessions': 2, 'complementary_roles': len(roles), 'world_actions_executed': 0}


def _routes(root):
    with WorldMap.scoped(root, scope=_scope()) as w:
        w.observe('fixture.room', 'Fixture', 1, ['fixture.east', 'fixture.west'], [])
        w.observe('fixture.east', 'East', 2, ['fixture.room'], [])
        _check(w.least_recent(['fixture.east', 'fixture.west']) == 'fixture.west')
        _check(w.next_hop('fixture.east', 'fixture.west') == 'fixture.room')
        w.observe('fixture.west', 'West', 3, ['fixture.room'], [])
        _check(w.least_recent(['fixture.east', 'fixture.west']) == 'fixture.east')
    return {'sessions': 3, 'frontier_changed_after_observation': True}


def _relationships(root):
    with Memory.scoped(root, scope=_scope()) as m:
        m.note_player('fixture.peer', 'fixture evidence', sign=1, sequence=1)
        rows = list(m.db.execute('SELECT player_id,note,sign,sequence FROM relations'))
        fresh = evaluate_relationships(rows + rows, sequence=2, max_age=8)
        stale = evaluate_relationships(rows, sequence=20, max_age=8)
        _check(fresh[0]['supporting'] == 1)
        _check(stale[0]['category'] == 'HISTORICAL_ONLY')
        _check(stale[0]['supporting'] == 1)
    return {'sessions': 2, 'idempotent_support': 1, 'aged_not_erased': True}


def _institution(root):
    c = _ob()
    c['open_contracts'] = [{'contract_id': 'fixture.contract', 'status': 'OPEN'}]
    _check(assess_institution(c)['commitments']['status'] == 'OBSERVED')
    c['sequence'] = 20
    c['open_contracts'] = []  # Caller-observed disappearance, not inferred expiry.
    _check(assess_institution(c)['commitments']['open'] == [])
    del c['organizations']
    _check(assess_institution(c)['evidence_status'] == 'NOT_COMPUTABLE')
    return {'sessions': 3, 'expiry_cause': 'NOT_COMPUTABLE', 'unknown_not_healthy': True}


def _switch(root):
    original = _scope()
    with Memory.scoped(root, scope=original) as m, WorldMap.scoped(root, scope=original) as w:
        m.remember('FIXTURE_PRIVATE_SENTINEL', kind='observation', room='fixture.room', sequence=1)
        w.observe('fixture.room', 'Fixture', 1, ['fixture.east'], [])
    for changes in ({'profile': 'isolated-fixture'}, {'world_id': 'fixture.other'}, {'genesis_id': 'fixture.other'},
                    {'protocol': 'fixture.other'}, {'player_id': 'fixture.other'}):
        scope = dataclasses.replace(original, **changes)
        with Memory.scoped(root, scope=scope) as m:
            _check(not m.recall('FIXTURE_PRIVATE_SENTINEL'))
        if 'player_id' not in changes:
            with WorldMap.scoped(root, scope=scope) as w:
                _check(w.next_hop('fixture.room', 'fixture.east') is None)
    return {'sessions': 6, 'isolation_controls': 5}


def _admission(root):
    clock = [10.0]
    with WorldMap.scoped(root, scope=_scope()) as w:
        gate = SQLiteAdmission(w.db, scope='fixture.shared', clock=lambda: clock[0])
        _check(not gate.acquire('inference', 'fixture.a', 'fixture.a', pressure=None).granted)
        _check(not gate.acquire('inference', 'fixture.a', 'fixture.a', pressure=1).granted)
        first = gate.acquire('inference', 'fixture.a', 'fixture.a', pressure=0)
        _check(first.granted)
        _check(not gate.acquire('inference', 'fixture.b', 'fixture.b', pressure=0).granted)
        clock[0] += 4
        _check(not gate.acquire('inference', 'fixture.c', 'fixture.c', priority=3, pressure=0).granted)
        gate.release(first.lease)
        _check(not gate.acquire('inference', 'fixture.c', 'fixture.c', priority=3, pressure=0).granted)
        second = gate.acquire('inference', 'fixture.b', 'fixture.b', pressure=0)
        _check(second.granted)
        gate.release(second.lease)
        stop = threading.Event()
        stop.set()
        _check(not gate.acquire('inference', 'fixture.d', 'fixture.d', pressure=0, stop=stop).granted)
    return {'sessions': 3, 'older_waiter_admitted': True, 'stop_denied': True, 'unknown_pressure_denied': True}


def _consequence(root):
    scope = ('hosted', 'fixture.world', 'fixture.genesis', 'fixture.v1', 'fixture.controller', 'fixture.player')
    def row(session, stamp, index, outcome):
        return EvaluationTurn(session, index, stamp, scope, 1,
            (_ob(), {'action': 'WAIT', 'arguments': {'private': 'FIXTURE_PRIVATE_SENTINEL'}}, _ob(2), outcome))
    rows = [row('fixture.train', 1, i, {'ok': True}) for i in range(6)]
    rows += [row('fixture.test', 10, 0, {'ok': False}),
             row('fixture.test', 11, 1, {'ok': False, 'code': 'STALE_HEAD'}),
             row('fixture.test', 12, 2, None)]
    report = consequence_evaluate(rows)
    _check(report['status'] == 'SCORED' and report['unknown_outcomes'] == 2)
    _check(report['predicted'] >= 1 and report['rollout_metrics'] == 'NOT_COMPUTABLE')
    admission = _admission(root)
    return {'sessions': 2, 'stage1': report, 'backpressure': admission}


def _shared_projects(root):
    scope = _scope()
    shared_hash = scope.shared_path(root).parent.name
    def observation(seq, condition, blocked=False):
        canonical = _ob(seq, condition)
        canonical['location']['entities'][0]['entity_type'] = 'INFRASTRUCTURE'
        canonical['private'] = 'FIXTURE_PRIVATE_SENTINEL'
        canonical['affordances'] = [{'action': 'REPAIR', 'target_id': 'fixture.target',
            'available': not blocked, 'reason': 'MATERIALS_REQUIRED' if blocked else ''}]
        return canonical
    def evidence(receipt, before_seq, after_seq, before_condition, after_condition):
        return {'label': 'OBSERVED', 'status': 'accepted', 'settled': True, 'scope': shared_hash,
            'receipt_id': receipt, 'target_id': 'fixture.target', 'action': 'REPAIR',
            'before_sequence': before_seq, 'after_sequence': after_seq,
            'before_condition': before_condition, 'after_condition': after_condition}
    with WorldMap.scoped(root, scope=scope) as world:
        projects = SharedProjects(world.db, scope=shared_hash)
        _check(projects.observe(observation(10, 20, True), 'custodian') == 1)
        row = projects.current_rows(10)[0]
        project_id = row['project_id']
        _check(row['dependencies']['materials'] == 'required')
        _check(projects.snapshot(10)['contributions'] == 0)
    # Independent compatible actor connection sees the same public need after restart.
    other_actor = dataclasses.replace(scope, controller_id='fixture.quartermaster', player_id='fixture.quartermaster')
    with WorldMap.scoped(root, scope=other_actor) as world:
        projects = SharedProjects(world.db, scope=shared_hash)
        _check(projects.current_rows(10)[0]['project_id'] == project_id)
        projects.observe(observation(11, 20), 'quartermaster')
        _check(projects.current_rows(11)[0]['dependencies']['materials'] == 'not_evidenced')
        partial = evidence('fixture.partial', 11, 12, 20, 60)
        for changed in ({'status': 'rejected'}, {'settled': False}, {'label': 'INFERRED'},
                        {'target_id': 'fixture.other'}, {'scope': '0' * 64}):
            _check(not projects.record_outcome(project_id, 'custodian', partial | changed))
        _check(projects.record_outcome(project_id, 'custodian', partial))
        _check(not projects.record_outcome(project_id, 'custodian', partial))
        _check(not projects.record_outcome(project_id, 'custodian', partial | {'receipt_id': 'fixture.overlap'}))
        _check(projects.snapshot(12)['active'] == 1)
        _check(projects.snapshot(12)['contributions'] == 1)
    with WorldMap.scoped(root, scope=scope) as world:
        projects = SharedProjects(world.db, scope=shared_hash)
        projects.observe(observation(13, 100), 'founder')
        observed_only = projects.snapshot(13)
        _check(observed_only['restored_observed'] == 1 and observed_only['completed'] == 0)
        _check(observed_only['contributions'] == 1)
        complete = evidence('fixture.complete', 12, 13, 60, 100)
        _check(projects.record_outcome(project_id, 'custodian', complete))
        completed = projects.snapshot(13)
        _check(completed['completed'] == 1 and completed['contributions'] == 2)
        _check(len(projects.current_rows(13)[0]['roles']) == 3)
        projects.observe(observation(14, 10), 'custodian')
        _check(projects.snapshot(14)['active'] == 1)
        _check(not projects.record_outcome(project_id, 'custodian', complete | {'receipt_id': 'fixture.old-replay'}))
        _check(projects.current_rows(200) == [])
    changed = dataclasses.replace(scope, genesis_id='fixture.other')
    with WorldMap.scoped(root, scope=changed) as world:
        isolated = SharedProjects(world.db, scope=changed.shared_path(root).parent.name)
        _check(isolated.current_rows(14) == [])
    return {'sessions': 5, 'compatible_role_observers': 3, 'accepted_contributions': completed['contributions'],
        'observed_only_completed': observed_only['completed'], 'accepted_completed': completed['completed'],
        'reopened_need_rejects_old_receipt': True, 'scope_isolated': True,
        'comparison': 'OBSERVATION_ONLY_VERSUS_NORMALIZED_ACCEPTED_EVIDENCE_NOT_CAUSAL_IMPROVEMENT'}


SCENARIOS = {'shared_cross_role_project_longitudinal': _shared_projects, 'quiet_stable': _quiet, 'restoration_across_restart': _restart,
    'shortage_then_materials': _shortage, 'failed_missing_cyclic_dependencies': _dependencies,
    'exact_delayed_acceptance_rejection_unknown': _receipts, 'complementary_roles': _roles,
    'route_frontier_novelty': _routes, 'relationship_aging': _relationships,
    'agreement_expiry_unknown_institution': _institution, 'scope_profile_switch': _switch,
    'world_outage_backpressure': _consequence, 'queue_fairness_stop': _admission}


def module_digest():
    import noema_orin
    base = Path(noema_orin.__file__).parent
    digest = hashlib.sha256()
    for name in MODULES:
        digest.update(name.encode())
        digest.update((base / (name + '.py')).read_bytes())
    return digest.hexdigest()


def evaluate():
    scenarios = []
    for name, run in SCENARIOS.items():
        try:
            with tempfile.TemporaryDirectory(prefix='phase2-eval-') as tmp:
                metrics = run(Path(tmp))
            scenarios.append({'name': name, 'status': 'PASS', 'metrics': metrics})
        except Exception:
            # Fixed reason only. Paths, SQL, receipt details and private text never escape.
            scenarios.append({'name': name, 'status': 'FAIL', 'reason': 'MODULE_SCENARIO_INVARIANT'})
    failed = sum(s['status'] == 'FAIL' for s in scenarios)
    return {'schema': 1, 'status': 'FAIL' if failed else 'PASS', 'evidence': 'OBSERVED_LOCAL_FIXTURE',
        'module_digest': module_digest(), 'scenarios': scenarios,
        'totals': {'scenarios': len(scenarios), 'passed': len(scenarios) - failed, 'failed': failed},
        'live_effectiveness': 'NOT_COMPUTABLE', 'causal_improvement': 'NOT_COMPUTABLE',
        'action_ranking': 'NOT_PERFORMED', 'exports': 'NONE', 'world_simulator': 'NONE',
        'session_count_semantics': 'SCRIPTED_OBSERVATION_STAGES_NOT_LIVE_SESSIONS'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measure', action='store_true')
    args = parser.parse_args(argv)
    if args.measure:
        tracemalloc.start()
    started = time.perf_counter()
    report = evaluate()
    if args.measure:
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        report['measurement'] = {'scope': 'LOCAL_EVALUATOR_PROCESS_NOT_FLEET_OR_RSS',
            'elapsed_ms': round((time.perf_counter() - started) * 1000, 3), 'python_peak_bytes': peak}
    print(json.dumps(report, sort_keys=True, separators=(',', ':'), allow_nan=False))
    return int(report['totals']['failed'] > 0)


if __name__ == '__main__':
    raise SystemExit(main())
