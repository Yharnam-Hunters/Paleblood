#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Differential tester: original function vs replacement, same captured input.

Design: docs/VERIFY.md.

usage:
  verify.py run --function NAME --captures DIR [--elf EBOOT.elf] [--lib LIB.so] [--out DIR]
                [--patch FILE:NAME --env KEY=VALUE --option LABEL] [--record CASES]
  verify.py family --family NAME [--elf EBOOT.elf] [--lib LIB.so] [--mutants LIB.so] [--jobs N]
                   [--sample N] [--out FILE] [--record]
  verify.py compare ORIGINAL.json REPLACEMENT.json
  verify.py --self-test

run: every case file in DIR (*.json) goes through tools/harness.py twice, once on the
original function and once on its replacement, each in its own process; the results are
written to OUT (default DIR/results) and compared. --elf defaults to $BB_ELF (then $BB_DATA_ROOT/elf/eboot.elf), --lib to
$BB_GAME_LIB or build/game/libbbgame.so.
--record CASES (recorded, edge or option-recorded) writes the run's counts to
symbols/verification.csv, with failing cases listed in symbols/quarantine.csv counted as
quarantined (tools/verification.py); --option LABEL names the option checked (needed with
--patch or --env when recording).

family: every member of a function family (symbols/families.csv) on its edge cases, in
batches, plus the family's mutants on a sample (tools/family_verify.py, docs/FAMILIES.md);
--mutants defaults to build/libbbfamily_mutants.so, --record writes
symbols/families/NAME.verification.csv and marks passing members edge-verified.

Exit codes: 0 all cases match, 1 mismatch, 3 bad input.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys

import verification

SCHEMA = 1
SUMMARY_FILE = 'summary.json'  # what run writes beside the results: the compare summary
RETURN_REGS = ('rax', 'rdx', 'xmm0', 'xmm1')
CALLEE_SAVED = ('rbx', 'rbp', 'rsp', 'r12', 'r13', 'r14', 'r15')
MAX_REPORTED = 8


class BadInput(Exception):
    pass



def default_elf() -> str | None:
    """$BB_DATA_ROOT/elf/eboot.elf (default ../data next to the repository), when it exists."""
    root = os.environ.get('BB_DATA_ROOT') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'data')
    path = os.path.join(root, 'elf', 'eboot.elf')
    return path if os.path.isfile(path) else None

def split_addr(addr: str) -> tuple[str, int]:
    """'0x1234' -> ('', 0x1234); 'buf:out+0x4' -> ('buf:out', 4)."""
    if addr.startswith('buf:'):
        name, _, off = addr.partition('+')
        return name, int(off, 16) if off else 0
    return '', int(addr, 16)


def byte_map(writes: list[dict]) -> dict[tuple[str, int], int]:
    """Final value of every byte written; a later write replaces an earlier one."""
    m: dict[tuple[str, int], int] = {}
    for w in writes:
        try:
            base, addr = split_addr(w['addr'])
            data = bytes.fromhex(w['bytes'])
        except (KeyError, ValueError) as e:
            raise BadInput(f'bad write record {w!r}') from e
        for i, b in enumerate(data):
            m[(base, addr + i)] = b
    return m


def drop_unset_stack_copies(orig: dict, repl: dict, mo: dict, mr: dict) -> list[str]:
    """Leave out of the comparison the bytes a case declares as copies of stack bytes the original
    never wrote (docs/VERIFY.md, "Stack bytes the code never wrote"), once the original's run shows
    they are: every such byte must be written with the stack fill. The replacement's bytes there
    are not compared (it may write them or not)."""
    declared = orig.get('unset_stack_copies', [])
    if declared != repl.get('unset_stack_copies', []):
        return ['unset stack copies: the two runs declare different ranges']
    diffs = []
    for entry in declared:
        base, start = split_addr(entry['addr'])
        fill = int(entry['fill'], 16)
        keys = [(base, start + i) for i in range(entry['size'])]
        wrong = next((k for k in keys if mo.get(k) != fill), None)
        if wrong is not None:
            found = f'{mo[wrong]:02x}' if wrong in mo else 'unwritten'
            diffs.append(f'unset stack copy {wrong[0]}+0x{wrong[1]:x}: original {found}, not the stack fill {fill:02x}')
        for k in keys:
            mo.pop(k, None)
            mr.pop(k, None)
    return diffs


def compare_case(orig: dict, repl: dict) -> list[str]:
    diffs: list[str] = []
    for side, d in (('original', orig), ('replacement', repl)):
        trace = d.get('instruction_trace')
        if trace and (trace.get('skipped_host_calls') or trace.get('external_transitions') or
                      trace.get('import_observations')):
            diffs.append(f'{side}: untraced external execution; import boundary observations '
                         'do not establish instruction-memory or CFG coverage')
        if trace and not trace.get('complete', False):
            gaps = trace.get('gaps', [])
            if gaps:
                gap = gaps[0]
                diffs.append(
                    f'{side}: instruction trace incomplete at {gap.get("instruction", "unknown address")} '
                    f'{gap.get("mnemonic", "<unknown>")} '
                    f'[{gap.get("capability", "unknown capability")}]: '
                    f'{gap.get("reason", trace.get("stop_reason", "unsupported access class"))}')
            else:
                diffs.append(f'{side}: instruction trace incomplete: '
                             f'{trace.get("stop_reason", "unsupported access class")}')
        if 'fault' in d:
            diffs.append(f"{side}: {d['fault']}")
        for e in d.get('errors', []):
            diffs.append(f'{side}: {e}')
    if any('fault' in d for d in (orig, repl)):
        return diffs
    if orig.get('stopped_at') != repl.get('stopped_at'):
        diffs.append(f"stopped_at (a call that does not return): original {orig.get('stopped_at')} "
                     f"replacement {repl.get('stopped_at')}")
    for group, regs in (('ret', RETURN_REGS), ('preserved', CALLEE_SAVED)):
        for r in regs:
            a = orig.get(group, {}).get(r)
            b = repl.get(group, {}).get(r)
            if a != b:
                diffs.append(f'{group}.{r}: original {a} replacement {b}')
    original_observed = set(orig.get('observed_registers', []))
    replacement_observed = set(repl.get('observed_registers', []))
    if original_observed != replacement_observed:
        diffs.append('registers: compared-register declarations differ')
    for reg in sorted(original_observed & replacement_observed):
        a = orig.get('registers', {}).get(reg)
        b = repl.get('registers', {}).get(reg)
        if a != b:
            diffs.append(f'registers.{reg}: original {a} replacement {b}')
    mo, mr = byte_map(orig.get('writes', [])), byte_map(repl.get('writes', []))
    diffs += drop_unset_stack_copies(orig, repl, mo, mr)
    bad = sorted(a for a in set(mo) | set(mr) if mo.get(a) != mr.get(a))
    for a in bad[:MAX_REPORTED]:
        o = f'{mo[a]:02x}' if a in mo else 'unwritten'
        r = f'{mr[a]:02x}' if a in mr else 'unwritten'
        diffs.append(f'memory {a[0]}+0x{a[1]:x}: original {o} replacement {r}')
    if len(bad) > MAX_REPORTED:
        diffs.append(f'memory: {len(bad) - MAX_REPORTED} more differing bytes')
    if orig.get('calls', []) != repl.get('calls', []):
        diffs.append('calls: external call sequence or arguments differ')
    original_accesses = orig.get('access_trace', [])
    replacement_accesses = repl.get('access_trace', [])
    if original_accesses != replacement_accesses:
        index = next((i for i, pair in enumerate(zip(original_accesses, replacement_accesses))
                      if pair[0] != pair[1]), min(len(original_accesses), len(replacement_accesses)))
        original_event = original_accesses[index] if index < len(original_accesses) else '<no event>'
        replacement_event = replacement_accesses[index] if index < len(replacement_accesses) else '<no event>'
        diffs.append(f'mediated memory access trace first difference at event {index}: '
                     f'original {original_event}; replacement {replacement_event}')
    if orig.get('redzone_writes', []) != repl.get('redzone_writes', []):
        diffs.append(f'buffer redzones: original {orig.get("redzone_writes", [])}; '
                     f'replacement {repl.get("redzone_writes", [])}')
    for side, result in (('original', orig), ('replacement', repl)):
        trace = result.get('instruction_trace')
        if trace:
            invalid = [event for event in trace.get('events', []) if not event.get('valid_region', False)]
            if invalid:
                diffs.append(f'{side}: instruction memory bounds violation at {invalid[0].get("instruction")} '
                             f'{invalid[0].get("access")} {invalid[0].get("address")}+{invalid[0].get("width")}')
    if bool(orig.get('instruction_trace')) != bool(repl.get('instruction_trace')):
        diffs.append('instruction memory trace is missing from one execution side')
    return diffs


def compare(orig: dict, repl: dict) -> dict:
    for name, d in (('original', orig), ('replacement', repl)):
        if d.get('schema') != SCHEMA or 'cases' not in d:
            raise BadInput(f'{name}: not a schema {SCHEMA} result file')
    if orig.get('address') != repl.get('address'):
        raise BadInput('results are for different addresses')
    oc = {c['id']: c for c in orig['cases']}
    rc = {c['id']: c for c in repl['cases']}
    failures = []
    diagnostics = []
    for cid in sorted(set(oc) | set(rc)):
        if cid not in oc or cid not in rc:
            failures.append({'case': cid, 'diffs': ['case missing from one side']})
            continue
        d = compare_case(oc[cid], rc[cid])
        original_trace = oc[cid].get('instruction_trace')
        replacement_trace = rc[cid].get('instruction_trace')
        if original_trace or replacement_trace:
            oe = (original_trace or {}).get('events', [])
            re = (replacement_trace or {}).get('events', [])
            signature = lambda event: tuple(event.get(key) for key in
                                             ('access', 'region', 'region_offset', 'width', 'before', 'after'))
            first = next((index for index, (left, right) in enumerate(zip(oe, re))
                          if signature(left) != signature(right)), min(len(oe), len(re)))
            has_difference = first < max(len(oe), len(re))
            if has_difference:
                left = oe[first] if first < len(oe) else None
                right = re[first] if first < len(re) else None
                detail = {'classification': 'bounded_memory_trace_difference', 'event_index': first,
                          'observable_result_mismatch': bool(d), 'original': left, 'replacement': right,
                          'note': ('This is the earliest differing recorded memory event, not PC alignment. '
                                   'When final observable outputs match, it can represent an equivalent internal path.')}
            elif d:
                detail = {'classification': 'observable_mismatch_without_memory_trace_difference',
                          'observable_result_mismatch': True,
                          'compared_state_differences': d,
                          'note': 'The mismatch is in compared final state/calls; no earlier differing memory event was observed.'}
            else:
                detail = {'classification': 'no_observable_divergence', 'observable_result_mismatch': False,
                          'note': 'Final compared state agrees; differing instruction counts or PCs are not treated as failures.'}
            detail['trace_complete'] = bool(original_trace and replacement_trace and
                                             original_trace.get('complete') and replacement_trace.get('complete'))
            diagnostics.append({'case': cid, 'first_divergence': detail})
        if d:
            failures.append({'case': cid, 'diffs': d})
    n = len(set(oc) | set(rc))
    return {'schema': SCHEMA, 'address': orig.get('address'), 'cases': n,
            'passed': n - len(failures), 'failed': len(failures), 'failures': failures,
            'instruction_diagnostics': diagnostics}


def load(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise BadInput(f'{path}: {e}') from e


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.join(ROOT, 'tools', 'harness.py')
CASE_TIMEOUT = 20


def lookup(name: str) -> tuple[str, str]:
    """(address, replacement symbol) of a function, from symbols/ and game/hooks.csv."""
    with open(os.path.join(ROOT, 'symbols', 'functions.csv'), newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['name'] == name]
    if not rows:
        raise BadInput(f'{name} is not in symbols/functions.csv')
    address = rows[0]['address']
    with open(os.path.join(ROOT, 'game', 'hooks.csv'), newline='') as f:
        hooks = [r for r in csv.DictReader(f) if r['address'] == address]
    if not hooks:
        raise BadInput(f'{name} has no replacement in game/hooks.csv')
    return address, hooks[0]['replacement']


def run_side(boot: str, case: str, address: str, symbol: str | None, lib: str | None,
             timeout: int = CASE_TIMEOUT, trace_instructions: bool = False,
             trace_limit: int = 100_000) -> dict:
    cmd = [sys.executable, HARNESS, '--elf', boot, '--case', case, '--address', address]
    if symbol:
        cmd += ['--replacement', symbol, '--lib', lib]
    if trace_instructions:
        cmd += ['--trace-instructions', '--trace-instruction-limit', str(trace_limit)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {'fault': f'timeout after {timeout} s'}
    if r.returncode == 3:
        raise BadInput(f'{os.path.basename(case)}: {r.stderr.strip()}')
    if r.returncode != 0:
        how = f'signal {-r.returncode}' if r.returncode < 0 else f'exit {r.returncode}'
        return {'fault': f'{how}: {r.stderr.strip()[-300:]}'}
    return json.loads(r.stdout)


def run_cases(boot: str, captures: str, address: str, symbol: str, lib: str,
              patch: str | None = None, env: dict | None = None, function: str | None = None,
              timeout: int = CASE_TIMEOUT, trace_instructions: bool = False,
              trace_limit: int = 100_000) -> dict:
    """Both sides of every case file in CAPTURES: {'original': [...], 'replacement': [...]}.
    One harness process per side maps the image once and forks per case."""
    cases = sorted(p for p in glob.glob(os.path.join(captures, '*.json')) if os.path.basename(p) != 'abi.json')
    if not cases:
        raise BadInput(f'no case files in {captures}')
    for path in cases:
        with open(path) as f:
            case = json.load(f)
        if case.get('address') != address:
            raise BadInput(f'{os.path.basename(path)} is for {case.get("address")}, not {address}')
        capture = case.get('capture')
        if capture is not None:
            if not isinstance(capture, dict):
                raise BadInput(f'{os.path.basename(path)} has invalid capture provenance')
            captured_function = capture.get('function')
            if not isinstance(captured_function, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,127}', captured_function) or captured_function in ('.', '..'):
                raise BadInput(f'{os.path.basename(path)} has invalid capture function')
            if function is not None and captured_function != function:
                raise BadInput(f'{os.path.basename(path)} records {capture.get("function")!r}, not {function!r}')
            run_id = capture.get('run_id')
            if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,63}', run_id) or run_id in ('.', '..'):
                raise BadInput(f'{os.path.basename(path)} has invalid capture run_id')
    results: dict[str, list] = {}
    for side, sym in (('original', None), ('replacement', symbol)):
        cmd = [sys.executable, HARNESS, '--elf', boot, '--cases', captures, '--address', address]
        side_env = None
        if sym:
            cmd += ['--replacement', sym, '--lib', lib]
            side_env = dict(os.environ, **(env or {}))
        if patch:
            # Both sides run on an image with a community patch applied (FILE:NAME): in the game an
            # option runs together with the patch, whose edits elsewhere (shared constants, other
            # functions) stay in place; its edits inside the replaced function never run.
            path, _, name = patch.partition(':')
            cmd += ['--patch', path, '--patch-name', name]
        cmd += ['--timeout', str(timeout)]
        if trace_instructions:
            cmd += ['--trace-instructions', '--trace-instruction-limit', str(trace_limit)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, env=side_env,
                               timeout=timeout * len(cases) + 30)
        except subprocess.TimeoutExpired as error:
            raise BadInput(f'{side}: total harness timeout exceeded') from error
        if r.returncode != 0:
            raise BadInput(f'{side}: {r.stderr.strip()[-400:]}')
        by_file = json.loads(r.stdout)
        # The file name is the case's identity: ids inside files can repeat across runs.
        results[side] = [by_file[k] for k in sorted(by_file)]
    return results


def run(name: str, captures: str, boot: str | None, lib: str | None, out: str | None,
        patch: str | None = None, env: list | None = None, record: str | None = None,
        option: str = '', timeout: int = CASE_TIMEOUT, trace_instructions: bool = False,
        trace_limit: int = 100_000) -> int:
    boot = boot or os.environ.get('BB_ELF') or default_elf()
    lib = lib or os.environ.get('BB_GAME_LIB') or os.path.join(ROOT, 'build', 'game', 'libbbgame.so')
    if not boot or not os.path.isfile(boot):
        raise BadInput('no executable: pass --elf or set BB_ELF (your dump\'s eboot.elf, from tools/prepare_dump.sh)')
    if not os.path.isfile(lib):
        raise BadInput(f'no game library at {lib}: build the repository or pass --lib')
    address, symbol = lookup(name)
    extra = dict(e.split('=', 1) for e in (env or []))
    results = run_cases(boot, captures, address, symbol, lib, patch, extra, name, timeout,
                        trace_instructions, trace_limit)
    out = out or os.path.join(captures, 'results')
    os.makedirs(out, exist_ok=True)
    files = {}
    for side, cases_out in results.items():
        doc = {'schema': SCHEMA, 'address': address, 'function': name, 'cases': cases_out}
        files[side] = os.path.join(out, f'{side}.json')
        with open(files[side], 'w') as f:
            json.dump(doc, f, indent=1, sort_keys=True)
    summary = compare(load(files['original']), load(files['replacement']))
    summary['function'] = name
    if record:
        names = [os.path.basename(p)[:-len('.json')] for p in sorted(glob.glob(os.path.join(captures, '*.json')))
                 if os.path.basename(p) != 'abi.json']
        failing = [f['case'] for f in summary['failures']]
        row = verification.record(ROOT, name, record, option, names, failing)
        summary['recorded'] = {k: row[k] for k in ('cases', 'option', 'failed', 'quarantined', 'source')}
    print(json.dumps(summary, indent=2, sort_keys=True))
    # beside the two sides' results, for tools/session_report.py --verify OUT
    with open(os.path.join(out, SUMMARY_FILE), 'w') as f:
        json.dump(summary, f, indent=1, sort_keys=True)
    if record:
        # quarantined cases (listed with their reason) do not fail a recorded run
        return 1 if int(row['failed']) else 0
    return 1 if summary['failed'] else 0


def self_test() -> int:
    def case(cid, rax='0x1', writes=None, calls=None):
        return {'id': cid, 'ret': {'rax': rax}, 'preserved': {'rbx': '0x5'},
                'writes': writes or [], 'calls': calls or []}

    def res(*cases):
        return {'schema': SCHEMA, 'address': '0x00001000', 'cases': list(cases)}

    w1 = [{'addr': '0x100', 'bytes': '0102'}, {'addr': 'buf:out+0x0', 'bytes': '07'}]
    w1_split = [{'addr': '0x100', 'bytes': '01'}, {'addr': '0x101', 'bytes': '02'}, {'addr': 'buf:out+0x0', 'bytes': '07'}]
    w_over = [{'addr': '0x100', 'bytes': 'ff'}, {'addr': '0x100', 'bytes': '01'}, {'addr': '0x101', 'bytes': '02'},
              {'addr': 'buf:out', 'bytes': '07'}]
    ok = compare(res(case('a', writes=w1)), res(case('a', writes=w1_split)))
    ok2 = compare(res(case('a', writes=w1)), res(case('a', writes=w_over)))
    bad_ret = compare(res(case('a')), res(case('a', rax='0x2')))
    bad_mem = compare(res(case('a', writes=w1)), res(case('a', writes=[{'addr': '0x100', 'bytes': '0103'}])))
    bad_call = compare(res(case('a', calls=[{'target': '0x1', 'args': []}])), res(case('a')))
    missing = compare(res(case('a'), case('b')), res(case('a')))
    fault = compare(res(case('a')), res(dict(case('a'), fault='signal 11')))
    checks = [ok['failed'] == 0, ok2['failed'] == 0, bad_ret['failed'] == 1,
              bad_mem['failed'] == 1, bad_call['failed'] == 1, missing['failed'] == 1,
              fault['failed'] == 1]
    if not all(checks):
        print(f'verify: self-test failed {checks}', file=sys.stderr)
        return 1
    print('verify: self-test ok')
    return 0


def run_family(a) -> int:
    import family_verify
    boot = a.boot or os.environ.get('BB_ELF') or default_elf()
    lib = a.lib or os.environ.get('BB_GAME_LIB') or os.path.join(ROOT, 'build', 'game', 'libbbgame.so')
    mutants = a.mutants or os.path.join(ROOT, 'build', 'libbbfamily_mutants.so')
    try:
        for what, path in (('executable', boot), ('game library', lib), ('mutant library', mutants)):
            if not path or not os.path.isfile(path):
                raise BadInput(f'no {what} at {path}: build the repository or pass it explicitly')
        if not 1 <= a.jobs <= 64:
            raise BadInput('--jobs must be between 1 and 64')
        report = family_verify.verify_family(a.family, boot, os.path.abspath(lib), os.path.abspath(mutants),
                                             jobs=a.jobs, sample=a.sample, timeout=a.timeout,
                                             record=a.record, compare=compare)
    except (BadInput, family_verify.FamilyError, OSError, KeyError, json.JSONDecodeError) as e:
        print(f'verify: {e}', file=sys.stderr)
        return 3
    text = json.dumps(report, indent=2, sort_keys=True)
    print(text)
    if a.out:
        with open(a.out, 'w') as f:
            f.write(text + '\n')
    survived = any(m['killed'] != m['members'] for m in report['mutants'])
    return 1 if report['failed'] or survived else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--self-test', action='store_true')
    sub = ap.add_subparsers(dest='cmd')
    c = sub.add_parser('compare')
    c.add_argument('original')
    c.add_argument('replacement')
    r = sub.add_parser('run')
    r.add_argument('--function', required=True)
    r.add_argument('--captures', required=True)
    r.add_argument('--elf', dest='boot', help='the executable (eboot.elf); default $BB_ELF, then $BB_DATA_ROOT/elf/eboot.elf')
    r.add_argument('--lib')
    r.add_argument('--out')
    r.add_argument('--timeout', type=int, default=CASE_TIMEOUT, help='per case timeout in seconds')
    r.add_argument('--trace-instructions', action='store_true',
                   help='single-step guest memory operands (Linux x86-64, Capstone 5 required)')
    r.add_argument('--trace-instruction-limit', type=int, default=100_000,
                   help='bounded single-step instruction limit per fixture')
    r.add_argument('--patch', metavar='FILE:NAME',
                   help='run both sides on an image with this community patch applied (checks an option against it)')
    r.add_argument('--env', action='append', metavar='KEY=VALUE', help='environment for the replacement side')
    r.add_argument('--record', choices=verification.CASE_SETS,
                   help='write the counts to symbols/verification.csv as this case set')
    r.add_argument('--option', default='', help='the option this run checks, for --record (e.g. 30, uncapped)')
    fa = sub.add_parser('family')
    fa.add_argument('--family', required=True)
    fa.add_argument('--elf', dest='boot')
    fa.add_argument('--lib')
    fa.add_argument('--mutants', help='the mutant library (default build/libbbfamily_mutants.so)')
    fa.add_argument('--jobs', type=int, default=8)
    fa.add_argument('--sample', type=int, default=64, help='members the mutants run on (about)')
    fa.add_argument('--timeout', type=int, default=CASE_TIMEOUT)
    fa.add_argument('--out', help='also write the summary JSON here (for tools/session_report.py --verify)')
    fa.add_argument('--record', action='store_true')
    a = ap.parse_args()

    if a.self_test:
        return self_test()
    if a.cmd == 'compare':
        try:
            out = compare(load(a.original), load(a.replacement))
        except BadInput as e:
            print(f'verify: {e}', file=sys.stderr)
            return 3
        print(json.dumps(out, indent=2, sort_keys=True))
        return 1 if out['failed'] else 0
    if a.cmd == 'family':
        return run_family(a)
    if a.cmd == 'run':
        try:
            if a.record and (a.patch or a.env) and not a.option:
                raise BadInput('--record with --patch or --env needs --option LABEL')
            if a.timeout < 1 or a.timeout > 3600:
                raise BadInput('--timeout must be between 1 and 3600 seconds')
            if a.trace_instruction_limit < 1 or a.trace_instruction_limit > 10_000_000:
                raise BadInput('--trace-instruction-limit must be between 1 and 10000000')
            return run(a.function, a.captures, a.boot, a.lib, a.out, a.patch, a.env, a.record,
                       a.option, a.timeout, a.trace_instructions, a.trace_instruction_limit)
        except (BadInput, OSError, json.JSONDecodeError) as e:
            print(f'verify: {e}', file=sys.stderr)
            return 3
    ap.print_help()
    return 3


if __name__ == '__main__':
    sys.exit(main())
