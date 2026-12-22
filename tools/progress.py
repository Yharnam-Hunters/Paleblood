#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Progress numbers, derived only from files under symbols/.

Denominator: symbols/ghidra_functions.csv (address,size), the functions Ghidra
finds in the executable blocks of the target eboot (see tools/ghidra/).
Numerator: rows of symbols/functions.csv and members of the function families
(symbols/families.csv, symbols/families/; tools/families.py) by status. Families are many tiny
functions that share one replacement each, so they are also counted on their own ("families"):
they move the function count far more than the byte count. Each level includes the next:
replaced (hooked and builds) > edge-verified (verify.py passes on the generated edge cases)
> verified (and on inputs recorded in the game).
Scope: symbols/source_files.csv tags each function with the library it was compiled from, and
game/library_scope.csv says whether a library is the engine (the completion target, with the code
no library claims yet), open source (matched as blocks) or proprietary (licensed middleware that
stays original); the scopes are counted on their own.
Runtime: symbols/boot.json, written by tools/boot.py from a run of the boot harness
(runtime/boot.c): of the executable's imports, how many the game's own bundled modules provide,
how many the runtime implements and how many remain; the furthest boot milestone; where the
boot stops.

usage: progress.py [--root DIR] [--out FILE] [--update-readme] [--check] [--status-line]
  (no flag)        print the progress JSON
  --out FILE       write the JSON to FILE
  --status-line    print the current-status sentence (plain text, for issues and descriptions)
  --update-readme  rewrite the generated blocks (GENERATED_MARKDOWN): the progress block of
                   STATUS.md, the status block of CONTRIBUTING.md and the target block of
                   docs/OVERVIEW.md. The README has no generated text: its progress map and badges
                   are not committed; .github/workflows/progress-map.yml builds them on every push
                   to main (tools/progress_map.py) and publishes them on GitHub Pages
  --check          exit 1 if those blocks differ from the generated ones (main:
                   .github/workflows/progress.yml; the regeneration PR from tools/progress_pr.py)
  --check-touched [REF ...]
                   the same, but only for generated text this tree changed: text equal to its
                   version in one of the REFs (default: origin/main and the merge base with it)
                   passes. Pull requests, hooks and tests check this; progress itself is
                   regenerated on main by tools/progress_pr.py, never in feature branches.
  --check-blocks   structure only: the required blocks exist (REQUIRED_BLOCKS)
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import os
import re
import subprocess
import sys

import families as fam

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMPLEMENTED = ('replaced', 'edge-verified', 'verified')
EDGE = ('edge-verified', 'verified')
BLOCKS = ('progress', 'target')
SCOPES = ('engine', 'open-source', 'proprietary')
SCOPE_NAMES = {'engine': 'Engine and game code (with code not yet attributed to a library)',
               'open-source': 'Open-source libraries', 'proprietary': 'Licensed middleware (stays original)'}


def sha256_file(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_csv(path: str) -> list[dict]:
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def pct(part: int, whole: int) -> float | None:
    return round(100.0 * part / whole, 2) if whole else None


def compute(root: str) -> dict:
    export = read_csv(os.path.join(root, 'symbols', 'ghidra_functions.csv'))
    funcs = read_csv(os.path.join(root, 'symbols', 'functions.csv'))
    members = fam.function_rows(root)
    funcs = funcs + members
    total_f = len(export)
    total_b = sum(int(r['size']) for r in export)

    def tally(rows: list[dict]) -> dict:
        return {'functions': len(rows), 'bytes': sum(int(r['size']) for r in rows)}

    impl = [r for r in funcs if r['status'] in IMPLEMENTED]
    edge = [r for r in funcs if r['status'] in EDGE]
    ver = [r for r in funcs if r['status'] == 'verified']
    systems: dict[str, dict] = {}
    for r in funcs:
        s = systems.setdefault(r['system'], {'tracked': 0, 'replaced': 0, 'edge_verified': 0, 'verified': 0,
                                             'replaced_bytes': 0})
        s['tracked'] += 1
        if r['status'] in IMPLEMENTED:
            s['replaced'] += 1
            s['replaced_bytes'] += int(r['size'])
        if r['status'] in EDGE:
            s['edge_verified'] += 1
        if r['status'] == 'verified':
            s['verified'] += 1
    return {
        'schema': 1,
        'slices': slices(export, funcs),
        'inputs': {
            'ghidra_functions_sha256': sha256_file(os.path.join(root, 'symbols', 'ghidra_functions.csv')),
            'functions_sha256': sha256_file(os.path.join(root, 'symbols', 'functions.csv')),
            'families_sha256': sha256_file(os.path.join(root, 'symbols', 'families.csv')),
        },
        'total': {'functions': total_f, 'bytes': total_b},
        'tracked': tally(funcs),
        'replaced': {**tally(impl), 'functions_pct': pct(len(impl), total_f),
                     'bytes_pct': pct(tally(impl)['bytes'], total_b)},
        'edge_verified': {**tally(edge), 'functions_pct': pct(len(edge), total_f),
                          'bytes_pct': pct(tally(edge)['bytes'], total_b)},
        'verified': {**tally(ver), 'functions_pct': pct(len(ver), total_f),
                     'bytes_pct': pct(tally(ver)['bytes'], total_b)},
        'systems': {k: systems[k] for k in sorted(systems)},
        'families': family_summary(root, members, total_f, total_b),
        'scopes': scope_summary(root, export, funcs),
        'runtime': runtime(root),
    }


def family_summary(root: str, members: list[dict], total_f: int, total_b: int) -> dict:
    """Family members on their own: how many, how many bytes, and per family."""
    impl = [m for m in members if m['status'] in IMPLEMENTED]
    edge = [m for m in members if m['status'] in EDGE]
    per = {}
    for f in fam.families(root):
        rows = [m for m in members if m['family'] == f['family']]
        per[f['family']] = {'shape': f['shape'], 'system': f['system'], 'members': len(rows),
                            'bytes': sum(int(m['size']) for m in rows),
                            'edge_verified': sum(m['status'] in EDGE for m in rows),
                            'verified': sum(m['status'] == 'verified' for m in rows)}
    replaced_bytes = sum(int(m['size']) for m in impl)
    return {'count': len(per), 'replaced': {'functions': len(impl), 'bytes': replaced_bytes,
                                             'functions_pct': pct(len(impl), total_f),
                                             'bytes_pct': pct(replaced_bytes, total_b)},
            'edge_verified': {'functions': len(edge), 'bytes': sum(int(m['size']) for m in edge)},
            'families': per}


def runtime(root: str) -> dict | None:
    """The boot harness's last recorded run (symbols/boot.json, from tools/boot.py), or None."""
    path = os.path.join(root, 'symbols', 'boot.json')
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        b = json.load(f)
    bundled = b.get('imports_bundled', 0)
    covered = bundled + b['imports_implemented']
    unresolved = b.get('imports_unresolved', 0)
    return {'imports_total': b['imports_total'], 'imports_implemented': b['imports_implemented'],
            'imports_bundled': bundled, 'imports_covered': covered,
            'imports_unresolved': unresolved,
            'imports_unbound': b['imports_total'] - covered - unresolved,
            'imports_remaining': b['imports_total'] - covered,
            'imports_pct': pct(covered, b['imports_total']),
            'milestone': b['milestone'], 'milestone_index': b['milestone_index'],
            'milestones': len(b['milestones']) - 1, 'first_unimplemented': b.get('first_unimplemented'),
            'stopped_by_hook': b.get('stopped_by_hook'), 'runtime_stop': b.get('runtime_stop'),
            'fault': b.get('fault'), 'outcome': b['outcome']}


SLICES = 64


def library_scopes(root: str) -> list[tuple[int, int, str]]:
    """The runs of symbols/source_files.csv as (first, last, scope), the scope from
    game/library_scope.csv; a library that table does not list counts as the engine's."""
    scope_of = {r['library']: r['scope'] for r in read_csv(os.path.join(root, 'game', 'library_scope.csv'))}
    return sorted((int(r['address'], 16), int(r['last'], 16), scope_of.get(r['library'], 'engine'))
                  for r in read_csv(os.path.join(root, 'symbols', 'source_files.csv')))


def scope_summary(root: str, export: list[dict], funcs: list[dict]) -> dict:
    """Per scope: the functions and bytes of the export, and how many of them are verified."""
    runs = library_scopes(root)
    firsts = [r[0] for r in runs]

    def scope(address: str) -> str:
        a = int(address, 16)
        i = bisect.bisect_right(firsts, a) - 1
        return runs[i][2] if i >= 0 and a <= runs[i][1] else 'engine'

    out = {s: {'functions': 0, 'bytes': 0, 'verified': 0, 'verified_bytes': 0} for s in SCOPES}
    for r in export:
        t = out[scope(r['address'])]
        t['functions'] += 1
        t['bytes'] += int(r['size'])
    for r in funcs:
        if r['status'] == 'verified':
            t = out[scope(r['address'])]
            t['verified'] += 1
            t['verified_bytes'] += int(r['size'])
    for t in out.values():
        t['functions_pct'] = pct(t['verified'], t['functions'])
        t['bytes_pct'] = pct(t['verified_bytes'], t['bytes'])
    return out


def slices(export: list[dict], funcs: list[dict]) -> list[dict]:
    """The exported code range in SLICES equal address ranges: functions and bytes in each
    (by entry address), and how many of those bytes are replaced and verified."""
    if not export:
        return []
    starts = [int(r['address'], 16) for r in export]
    lo = min(starts)
    hi = max(int(r['address'], 16) + int(r['size']) for r in export)
    step = -(-(hi - lo) // SLICES)
    out = [{'start': f'0x{lo + i * step:08x}', 'end': f'0x{min(hi, lo + (i + 1) * step):08x}',
            'functions': 0, 'bytes': 0, 'replaced_bytes': 0, 'verified_bytes': 0} for i in range(SLICES)]
    for r in export:
        sl = out[(int(r['address'], 16) - lo) // step]
        sl['functions'] += 1
        sl['bytes'] += int(r['size'])
    for r in funcs:
        a = int(r['address'], 16)
        if not lo <= a < hi:
            continue
        sl = out[(a - lo) // step]
        if r['status'] in IMPLEMENTED:
            sl['replaced_bytes'] += int(r['size'])
        if r['status'] == 'verified':
            sl['verified_bytes'] += int(r['size'])
    return out


def fmt_pct(p: float | None) -> str:
    return 'n/a' if p is None else f'{p:.2f}%'


def render_progress(d: dict) -> str:
    if not d['total']['functions']:
        return ('No Ghidra export committed yet (`symbols/ghidra_functions.csv`), '
                'so there is no denominator.\n')
    t, r, e, v = d['total'], d['replaced'], d['edge_verified'], d['verified']
    return '\n'.join([
        '| | Functions | Bytes |',
        '|---|---:|---:|',
        f"| Target (Ghidra export) | {t['functions']} | {t['bytes']} |",
        f"| Replaced | {r['functions']} ({fmt_pct(r['functions_pct'])}) | "
        f"{r['bytes']} ({fmt_pct(r['bytes_pct'])}) |",
        *family_row(d['families']),
        f"| Edge-verified | {e['functions']} ({fmt_pct(e['functions_pct'])}) | "
        f"{e['bytes']} ({fmt_pct(e['bytes_pct'])}) |",
        f"| Verified | {v['functions']} ({fmt_pct(v['functions_pct'])}) | "
        f"{v['bytes']} ({fmt_pct(v['bytes_pct'])}) |",
        '',
        'Each row includes the next: verified functions are also edge-verified and replaced.',
        *family_note(d['families']),
        '',
        *render_scopes(d['scopes']),
        *render_runtime(d['runtime']),
        'Generated by `tools/progress.py --update-readme` from `symbols/`. Do not edit.',
        '',
    ])


def family_row(f: dict) -> list[str]:
    """The family share of the replaced row, so a count that families inflate reads as such."""
    if not f['count']:
        return []
    r = f['replaced']
    families = 'function family' if f['count'] == 1 else 'function families'
    return [f"| of which in {f['count']} {families} | {r['functions']} ({fmt_pct(r['functions_pct'])}) | "
            f"{r['bytes']} ({fmt_pct(r['bytes_pct'])}) |"]


def family_note(f: dict) -> list[str]:
    if not f['count']:
        return []
    return ['Function families are many tiny identical functions (an empty method, a getter) that share one '
            'replacement each (docs/FAMILIES.md): they move the function count much more than the byte count.']


def render_scopes(scopes: dict) -> list[str]:
    """Verified functions per scope: the engine is what "complete" means (CONTRIBUTING.md, "What is in scope")."""
    rows = ['| Scope | Functions | Verified | Verified bytes |', '|---|---:|---:|---:|']
    for s in SCOPES:
        t = scopes[s]
        rows.append(f"| {SCOPE_NAMES[s]} | {t['functions']} | {t['verified']} ({fmt_pct(t['functions_pct'])}) | "
                    f"{t['verified_bytes']} of {t['bytes']} ({fmt_pct(t['bytes_pct'])}) |")
    return rows + ['']


def render_runtime(rt: dict | None) -> list[str]:
    if not rt:
        return ['Runtime: no boot run recorded yet (`tools/boot.py`).', '']
    return [
        '| Runtime | |',
        '|---|---|',
        f"| System imports implemented | {rt['imports_covered']} of {rt['imports_total']} "
        f"({fmt_pct(rt['imports_pct'])}): {rt['imports_bundled']} by the game's own modules, "
        f"{rt['imports_implemented']} by the runtime |",
        f"| Other imports | {rt['imports_unresolved']} registered fail-loud diagnostics, "
        f"{rt['imports_unbound']} unbound |",
        f"| Furthest boot milestone | {rt['milestone']} ({rt['milestone_index']} of {rt['milestones']}) |",
        f"| Boot stops at | {boot_stop(rt)} |",
        '',
    ]


def boot_stop(rt: dict) -> str:
    stop = rt['first_unimplemented']
    if stop:
        caller = stop.get('caller')
        by = f", called by {caller}" if caller and caller != 'eboot' else ''
        return f"`{stop['symbol'] or stop['nid']}` ({stop['library']}{by})"
    hook = rt.get('stopped_by_hook')
    if hook:
        return f"`{hook['name']}` (a stop hook in {hook['module']}, called from `{hook['returns_to']}`)"
    stop = rt.get('runtime_stop')
    if stop:
        return f"`{stop['function']}`, which stops by name ({stop['reason']})"
    if rt['outcome'] == 'timeout':  # where a running process was when the time ran out says nothing
        return "the run's time limit, still running (no call stopped it)"
    if rt.get('fault'):
        return f"{rt['outcome']} at `{rt['fault']['at']}`"
    return rt['outcome']


def status_sentence(d: dict, link: bool) -> str:
    """Where the project stands, in one or two sentences: the game does not run on Paleblood yet;
    how many functions are verified, and how far the executable boots on our own runtime."""
    e = d['scopes']['engine']
    text = (f"The game doesn't run on Paleblood yet: {e['verified']} of {e['functions']} engine and game "
            f"functions are verified ({fmt_pct(e['functions_pct'])}).")
    rt = d.get('runtime')
    if rt:
        runtime = '[our own runtime](runtime/)' if link else 'our own runtime'
        text += (f" On {runtime} the executable's boot gets as far as {boot_stop(rt)}, with "
                 f"{rt['imports_covered']} of {rt['imports_total']} system imports implemented.")
    return text


def render_status(d: dict) -> str:
    return status_sentence(d, True) + '\n'


def render_target(root: str) -> str:
    path = os.path.join(root, 'target.sha256')
    if not os.path.isfile(path):
        return 'No `target.sha256` yet.\n'
    with open(path) as f:
        lines = [ln.rstrip('\n') for ln in f if ln.strip()]
    return '```\n' + '\n'.join(lines) + '\n```\n'


def block_re(name: str) -> re.Pattern:
    return re.compile(rf'(<!-- {name}:start -->\n)(.*?)(<!-- {name}:end -->)', re.S)


def apply_blocks(text: str, bodies: dict[str, str]) -> str:
    for name, body in bodies.items():
        pat = block_re(name)
        if not pat.search(text):
            raise SystemExit(f'progress: no {name} block')
        text = pat.sub(lambda m: m.group(1) + body + m.group(3), text)
    return text


# The README is kept short for readers and has no generated text: the full numbers live in
# STATUS.md, the target hashes in docs/OVERVIEW.md.
GENERATED_MARKDOWN = (('STATUS.md', ('progress',)), ('CONTRIBUTING.md', ('status',)),
                      ('docs/OVERVIEW.md', ('target',)))
REQUIRED_BLOCKS = {'STATUS.md': ('progress',), 'docs/OVERVIEW.md': ('target',)}


def block_body(text: str | None, name: str) -> str | None:
    m = block_re(name).search(text) if text is not None else None
    return m.group(2) if m else None


def read_text(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return f.read()


def expected_outputs(root: str, data: dict) -> dict[str, dict[str, str] | str]:
    """Every generated output: Markdown file -> {block: body} for the blocks it has (the files in
    REQUIRED_BLOCKS must have theirs)."""
    bodies = {'status': render_status(data), 'progress': render_progress(data), 'target': render_target(root)}
    out: dict[str, dict[str, str] | str] = {}
    for name, blocks in GENERATED_MARKDOWN:
        cur = read_text(os.path.join(root, name))
        if cur is None:
            continue
        for block in REQUIRED_BLOCKS.get(name, ()):
            if block_body(cur, block) is None:
                raise SystemExit(f'progress: {name} has no {block} block')
        present = {b: bodies[b] for b in blocks if block_body(cur, b) is not None}
        if present:
            out[name] = present
    return out


def git_show(repo: str, ref: str, path: str) -> str | None:
    r = subprocess.run(['git', '-C', repo, 'show', f'{ref}:{path}'], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def git_repo_for(root: str) -> str:
    """The repository that holds ROOT, or the current directory's (the pre-commit hook checks a
    checkout of the index outside the repository)."""
    r = subprocess.run(['git', '-C', root, 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    return root if r.returncode == 0 else os.getcwd()


def default_refs(repo: str) -> list[str]:
    """origin/main and this branch's merge base with it; HEAD when there is no origin/main."""
    def rev(*args: str) -> str | None:
        r = subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    main = rev('rev-parse', '-q', '--verify', 'refs/remotes/origin/main^{commit}')
    if not main:
        return ['HEAD']
    base = rev('merge-base', 'HEAD', main)
    return [main] + ([base] if base else [])


def stale_outputs(root: str, data: dict, untouched_refs: list[str] | None = None) -> list[str]:
    """Generated outputs that differ from what this tree generates. With UNTOUCHED_REFS, an output
    that equals its version in one of those commits is not this change's and is not reported:
    progress is regenerated on main (tools/progress_pr.py), so a branch only answers for the
    generated text it changes itself."""
    repo = git_repo_for(root) if untouched_refs else root
    stale = []
    for name, want in expected_outputs(root, data).items():
        cur = read_text(os.path.join(root, name))
        if isinstance(want, str):
            parts = {None: (want, cur)}
        else:
            parts = {block: (body, block_body(cur, block)) for block, body in want.items()}
        for block, (body, have) in parts.items():
            if have == body:
                continue
            if untouched_refs:
                bases = (git_show(repo, ref, name) for ref in untouched_refs)
                if any((base if block is None else block_body(base, block)) == have
                       for base in bases if base is not None):
                    continue
            stale.append(name if block is None else f'{name} ({block} block)')
    return stale


def write_outputs(root: str, data: dict) -> None:
    for name, want in expected_outputs(root, data).items():
        path = os.path.join(root, name)
        cur = read_text(path)
        new = want if isinstance(want, str) else apply_blocks(cur, want)
        if new == cur:
            continue
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w') as f:
            f.write(new)
        print(f'progress: {name} updated')


def check_blocks(root: str) -> list[str]:
    """Structure only: the required blocks exist."""
    errs = []
    for name, blocks in REQUIRED_BLOCKS.items():
        cur = read_text(os.path.join(root, name))
        errs += [f'{name} has no {b} block' for b in blocks if cur is not None and block_body(cur, b) is None]
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--root', default=DEFAULT_ROOT)
    ap.add_argument('--out')
    ap.add_argument('--update-readme', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--check-touched', nargs='*', metavar='REF')
    ap.add_argument('--check-blocks', action='store_true')
    ap.add_argument('--status-line', action='store_true')
    a = ap.parse_args()

    if a.check_blocks:
        errs = check_blocks(a.root)
        for e in errs:
            print(f'progress: {e}', file=sys.stderr)
        return 1 if errs else 0
    data = compute(a.root)
    if a.status_line:
        print(status_sentence(data, False))
        return 0
    js = json.dumps(data, indent=2, sort_keys=True) + '\n'
    if a.out:
        with open(a.out, 'w') as f:
            f.write(js)
    if a.update_readme:
        write_outputs(a.root, data)
        return 0
    if a.check_touched is not None:
        refs = a.check_touched or default_refs(git_repo_for(a.root))
        stale = stale_outputs(a.root, data, refs)
        if stale:
            print(f"progress: generated text changed by hand or left stale in {', '.join(stale)}: leave it "
                  "as main has it (tools/remerge.py restores it; tools/progress_pr.py regenerates it on main) "
                  "or run tools/progress.py --update-readme", file=sys.stderr)
            return 1
        return 0
    if a.check:
        stale = stale_outputs(a.root, data)
        if stale:
            print(f"progress: generated block stale in {', '.join(stale)}; run tools/progress_pr.py "
                  "(or tools/progress.py --update-readme)", file=sys.stderr)
            return 1
        return 0
    if not a.out:
        sys.stdout.write(js)
    return 0


if __name__ == '__main__':
    sys.exit(main())
