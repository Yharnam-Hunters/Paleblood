#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The verification record: which case sets a function's replacement passed, and the quarantine.

symbols/verification.csv   one row per function, case set and option: the latest
                           `tools/verify.py run --record` of it. Counts only, never case data.
  function     the functions.csv name
  cases        recorded (recorded in a game run), edge (the generated edge cases), or
               option-recorded (recorded in a game run with the option on)
  option       the option the run checked ('' for none: unpatched, no option environment)
  total, passed, failed, quarantined
               failed counts failing cases that are not quarantined; quarantined counts failing
               cases that are (a quarantined case that passes counts as passed)
  source       a hash of the replacement's source (its defining files and every header they
               include from game/ and runtime/include/, recursively): results for other code
               are stale
  date         the day of the run

symbols/quarantine.csv     cases that cannot be used, each with the reason.
  function, cases, option, case (the case file's name without .json), reason, date

An edge-verified function needs a current edge row without an option. A function may be verified
only when it has current recorded and edge rows without an option,
and none of its current rows has a failure that is not quarantined (docs/VERIFY.md,
"Quarantine"); tools/validate_functions.py enforces it. A current byte-exact row in
symbols/matching.csv (tools/match.py, docs/MATCHING.md) may stand in for the recorded row, but only
when its targets_checked is yes: every call, jump and data reference was shown to reach the same
place as the original's. The edge row and the independent review are still required.
"""
from __future__ import annotations

import contextlib
import csv
import datetime
import fcntl
import hashlib
import io
import os
import re

VERIFICATION_HEADER = ['function', 'cases', 'option', 'total', 'passed', 'failed', 'quarantined', 'source', 'date']
QUARANTINE_HEADER = ['function', 'cases', 'option', 'case', 'reason', 'date']
CASE_SETS = ('recorded', 'edge', 'option-recorded')
SOURCE_HASH_LENGTH = 16
INCLUDE = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)


DEFINITION = re.compile(r'\bbb_(\w+)\s*\(')


class GameSources:
    """One read of the C/C++ files under game/, for a pass that changes no files (one_pass):
    the files in os.walk order, the bb_ names each one defines or calls (DEFINITION), and every
    file read through read_bytes. Answers what a fresh scan would, without reading game/ again."""

    def __init__(self, root: str):
        self.root = root
        self.files: list[str] = []                 # relative paths, in os.walk order
        self.text: dict[str, str] = {}
        self.by_name: dict[str, list[str]] = {}    # bb_ name (without bb_) -> files, walk order
        self.bytes: dict[str, bytes] = {}
        for dp, _, fns in os.walk(os.path.join(root, 'game')):
            for fn in fns:
                if fn.endswith(('.c', '.cc', '.cpp')):
                    path = os.path.join(dp, fn)
                    rel = os.path.relpath(path, root).replace(os.sep, '/')
                    with open(path, errors='replace') as f:
                        text = f.read()
                    self.files.append(rel)
                    self.text[rel] = text
                    for name in dict.fromkeys(DEFINITION.findall(text)):
                        self.by_name.setdefault(name, []).append(rel)

    def files_naming(self, name: str, family: bool = False) -> list[str]:
        """Files with bb_<name>( (with family, also bb_<name>_<anything>(), in walk order."""
        if not family:
            return list(self.by_name.get(name, []))
        prefix = name + '_'
        found = {rel for n, rels in self.by_name.items()
                 if n == name or (n.startswith(prefix) and len(n) > len(prefix)) for rel in rels}
        return [rel for rel in self.files if rel in found]

    def read_bytes(self, path: str) -> bytes:
        path = os.path.normpath(path)
        if path not in self.bytes:
            with open(path, 'rb') as f:
                self.bytes[path] = f.read()
        return self.bytes[path]


_passes: dict[str, GameSources] = {}


@contextlib.contextmanager
def one_pass(root: str):
    """Within the block, source lookups under root read game/ once instead of once per function.
    Only for passes that write no source file (a check): a file changed inside the block is not
    seen. Outside any block every lookup reads the files afresh."""
    key = os.path.abspath(root)
    outer = _passes.get(key)
    if outer is None:
        _passes[key] = GameSources(root)
    try:
        yield _passes[key]
    finally:
        if outer is None:
            del _passes[key]


def current_pass(root: str) -> GameSources | None:
    return _passes.get(os.path.abspath(root))


def read_bytes(path: str, root: str) -> bytes:
    sources = current_pass(root)
    if sources is not None:
        return sources.read_bytes(path)
    with open(path, 'rb') as f:
        return f.read()


def defining_files(root: str, name: str, family: bool = False) -> list[str]:
    """Files under game/ that define the replacement bb_<name> (with family, also the
    bb_<name>_<value> replacements of a parameterized family)."""
    sources = current_pass(root)
    if sources is not None:
        return sorted(sources.files_naming(name, family))
    out = []
    suffix = r'(?:_\w+)?' if family else ''
    pattern = re.compile(rf'\bbb_{re.escape(name)}{suffix}\s*\(')
    for dp, _, fns in os.walk(os.path.join(root, 'game')):
        for fn in sorted(fns):
            if fn.endswith(('.c', '.cc', '.cpp')):
                path = os.path.join(dp, fn)
                with open(path, errors='replace') as f:
                    if pattern.search(f.read()):
                        out.append(os.path.relpath(path, root).replace(os.sep, '/'))
    return sorted(out)


def source_files(root: str, name: str, family: bool = False) -> list[str]:
    """The defining files and every header they include from game/ or runtime/include/."""
    search = [os.path.join(root, 'game'), os.path.join(root, 'runtime', 'include')]
    seen: set[str] = set()
    todo = [os.path.join(root, p) for p in defining_files(root, name, family)]
    while todo:
        path = os.path.normpath(todo.pop())
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        # decoded as a text-mode open() would: universal newlines
        text = read_bytes(path, root).decode(errors='replace').replace('\r\n', '\n').replace('\r', '\n')
        for inc in INCLUDE.findall(text):
            for base in [os.path.dirname(path)] + search:
                candidate = os.path.normpath(os.path.join(base, inc))
                if os.path.isfile(candidate):
                    todo.append(candidate)
                    break
    return sorted(os.path.relpath(p, root).replace(os.sep, '/') for p in seen)


def source_hash(root: str, name: str, family: bool = False) -> str:
    files = source_files(root, name, family)
    if not files:
        return ''
    h = hashlib.sha256()
    for rel in files:
        h.update(rel.encode() + b'\0')
        h.update(read_bytes(os.path.join(root, rel), root) + b'\0')
    return h.hexdigest()[:SOURCE_HASH_LENGTH]


def read_csv(path: str, header: list[str]) -> list[dict]:
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != header:
        raise ValueError(f'{path}: header must be {",".join(header)}')
    return [dict(zip(header, r), _line=n) for n, r in enumerate(rows[1:], 2)]


def write_csv(path: str, header: list[str], rows: list[dict]) -> None:
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(header)
    for r in rows:
        w.writerow([r[k] for k in header])
    with open(path, 'w', newline='') as f:
        f.write(out.getvalue())


def quarantined(root: str, function: str, cases: str, option: str) -> dict[str, str]:
    """case -> reason for one function, case set and option."""
    rows = read_csv(os.path.join(root, 'symbols', 'quarantine.csv'), QUARANTINE_HEADER)
    return {r['case']: r['reason'] for r in rows
            if r['function'] == function and r['cases'] == cases and r['option'] == option}


def record(root: str, function: str, cases: str, option: str, case_names: list[str], failing: list[str]) -> dict:
    """Writes the row for one run; returns it."""
    if cases not in CASE_SETS:
        raise ValueError(f'case set must be one of {", ".join(CASE_SETS)}')
    q = quarantined(root, function, cases, option)
    failed = [c for c in failing if c not in q]
    row = {'function': function, 'cases': cases, 'option': option, 'total': str(len(case_names)),
           'passed': str(len(case_names) - len(failing)), 'failed': str(len(failed)),
           'quarantined': str(len(failing) - len(failed)), 'source': source_hash(root, function),
           'date': datetime.date.today().isoformat()}
    path = os.path.join(root, 'symbols', 'verification.csv')
    # Runs may record at the same time (one per function): read, update and write under a lock.
    with open(path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = [r for r in read_csv(path, VERIFICATION_HEADER)
                if (r['function'], r['cases'], r['option']) != (function, cases, option)]
        rows.append(row)
        rows.sort(key=record_order)
        write_csv(path, VERIFICATION_HEADER, rows)
    return row


def record_order(r: dict) -> tuple:
    """The order record() keeps the rows in: by function, case set and option. One row per key,
    one row per line, so pull requests that record different functions merge without conflicts
    (CONTRIBUTING.md, "Generated progress and merging main")."""
    return (r['function'], CASE_SETS.index(r['cases']) if r['cases'] in CASE_SETS else 99, r['option'])


def order_errors(rows: list[dict], rel: str, key) -> list[str]:
    errs = []
    for prev, r in zip(rows, rows[1:]):
        if key(r) <= key(prev):
            errs.append(f"{rel}:{r['_line']}: rows must be unique and in order (tools/verify.py run --record "
                        "keeps them so; tools/remerge.py restores it after a merge)")
    return errs


def check(root: str, funcs: list[dict]) -> list[str]:
    """Errors for verified functions without a clean, current record, for edge-verified functions
    without a current edge result, for results of any function that are for other code, and for
    malformed rows."""
    errs: list[str] = []
    try:
        results = read_csv(os.path.join(root, 'symbols', 'verification.csv'), VERIFICATION_HEADER)
        quarantine = read_csv(os.path.join(root, 'symbols', 'quarantine.csv'), QUARANTINE_HEADER)
    except ValueError as e:
        return [str(e)]
    names = {f['name'] for f in funcs}
    for q in quarantine:
        where = f"symbols/quarantine.csv:{q['_line']}"
        if q['function'] not in names:
            errs.append(f"{where}: {q['function']} is not in symbols/functions.csv")
        if q['cases'] not in CASE_SETS:
            errs.append(f"{where}: cases must be one of {', '.join(CASE_SETS)}")
        if not q['reason'].strip():
            errs.append(f"{where}: a quarantined case needs its reason")
        if not q['case'].strip():
            errs.append(f"{where}: case is empty")
    errs += order_errors(results, 'symbols/verification.csv', record_order)
    errs += order_errors(quarantine, 'symbols/quarantine.csv',
                         lambda q: (*record_order(q), q['case']))
    counts: dict[tuple, int] = {}
    for q in quarantine:
        key = (q['function'], q['cases'], q['option'])
        counts[key] = counts.get(key, 0) + 1
    by_function: dict[str, list[dict]] = {}
    for r in results:
        where = f"symbols/verification.csv:{r['_line']}"
        if r['cases'] not in CASE_SETS:
            errs.append(f"{where}: cases must be one of {', '.join(CASE_SETS)}")
            continue
        try:
            total, passed, failed, held = (int(r[k]) for k in ('total', 'passed', 'failed', 'quarantined'))
        except ValueError:
            errs.append(f'{where}: total, passed, failed and quarantined must be numbers')
            continue
        if passed + failed + held != total:
            errs.append(f'{where}: passed + failed + quarantined must equal total')
        if held > counts.get((r['function'], r['cases'], r['option']), 0):
            errs.append(f'{where}: {held} quarantined, but symbols/quarantine.csv lists fewer cases for it')
        by_function.setdefault(r['function'], []).append(r)
    import match
    matched = match.byte_exact_functions(root)       # byte_exact=yes and targets_checked=yes, source current
    for f in funcs:
        if f['status'] != 'verified':
            continue
        where = f"symbols/functions.csv:{f['_line']}: {f['name']} is verified"
        current = source_hash(root, f['name'])
        rows = by_function.get(f['name'], [])
        stale = [r for r in rows if r['source'] != current]
        fresh = [r for r in rows if r['source'] == current]
        for need in ('recorded', 'edge'):
            if need == 'recorded' and f['name'] in matched:
                continue        # a current, target-checked byte-exact match stands in (docs/MATCHING.md)
            if not any(r['cases'] == need and r['option'] == '' for r in fresh):
                errs.append(f"{where} without a current {need} result in symbols/verification.csv "
                            f"(tools/verify.py run --record {need})")
        for r in fresh:
            if int(r['failed']) or int(r['total']) == 0:
                label = r['cases'] + (f" with {r['option']}" if r['option'] else '')
                errs.append(f"{where} with {r['failed']} unexplained failure(s) in its {label} cases "
                            f"(symbols/verification.csv:{r['_line']}): fix them or quarantine them with the reason")
        for r in stale:
            label = r['cases'] + (f" with {r['option']}" if r['option'] else '')
            errs.append(f"{where} but its {label} result (symbols/verification.csv:{r['_line']}) is for other code: "
                        f"run it again with --record")
    errs += stale_errors(root, by_function, {f['name'] for f in funcs if f['status'] == 'verified'})
    errs += missing_edge_errors(root, funcs, by_function)
    return errs


def missing_edge_errors(root: str, funcs: list[dict], by_function: dict[str, list[dict]]) -> list[str]:
    """An edge-verified function without a current, passing edge result without an option. The
    status says its edge cases pass; the row is the evidence, for the code as it is (check() reports
    verified functions with the rest of what verified needs)."""
    errs = []
    for f in funcs:
        if f['status'] != 'edge-verified':
            continue
        current = source_hash(root, f['name'])
        if not any(r['cases'] == 'edge' and r['option'] == '' and r['source'] == current
                   and int(r['total']) > 0 and int(r['failed']) == 0
                   for r in by_function.get(f['name'], [])):
            errs.append(f"symbols/functions.csv:{f['_line']}: {f['name']} is edge-verified without a current, "
                        f"passing edge result in symbols/verification.csv: run its edge cases with "
                        f"tools/verify.py run --record edge (docs/VERIFY.md, \"Recorded results and quarantine\")")
    return errs


def stale_errors(root: str, by_function: dict[str, list[dict]], verified: set[str]) -> list[str]:
    """A result for other code, of a function that is not verified (check() reports those with what
    verified needs). A change to a file a replacement includes leaves its results stale; caught here,
    in the pull request that makes the change, they cannot pile up on main unnoticed."""
    errs = []
    for name, rows in by_function.items():
        if name in verified:
            continue
        current = source_hash(root, name)
        for r in rows:
            if r['source'] != current:
                label = r['cases'] + (f" with {r['option']}" if r['option'] else '')
                errs.append(f"symbols/verification.csv:{r['_line']}: the {label} result of {name} is for other "
                            f"code (its source or a header it includes changed): run it again with "
                            f"tools/verify.py run --record {r['cases']}, or remove the row if you cannot run "
                            f"those cases (docs/VERIFY.md, \"Recorded results and quarantine\")")
    return errs
