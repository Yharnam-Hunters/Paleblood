#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""runtime/, test/ and tools/ must contain nothing specific to the game: no
title identity, no tracked function names, no tracked addresses. All of that
lives under game/ and symbols/.

usage: check_agnostic.py [--root DIR]
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCOPE = ('runtime', 'test', 'tools')
SKIP_EXT = {'.pyc'}


WORD = re.compile(r'[0-9A-Za-z_]+')


def words(root: str) -> list[tuple[str, str, bool]]:
    """What must not appear: (label, text, whole word). The free-text words of
    game/agnostic_words.txt match anywhere; tracked names, addresses and module bytes only as a
    whole word (no letter, digit or _ on either side). Case is ignored."""
    out = []
    path = os.path.join(root, 'game', 'agnostic_words.txt')
    if os.path.isfile(path):
        with open(path) as f:
            for ln in f:
                w = ln.strip()
                if w and not w.startswith('#'):
                    out.append((w, w, False))
    for rel, col, label in (('symbols/functions.csv', 'name', 'function name'),
                            ('symbols/functions.csv', 'address', 'address'),
                            ('game/hooks.csv', 'address', 'address'),
                            ('game/module_hooks.csv', 'offset', 'module offset'),
                            ('game/module_hooks.csv', 'first_bytes', 'module bytes')):
        p = os.path.join(root, rel)
        if not os.path.isfile(p):
            continue
        with open(p, newline='') as f:
            for r in csv.DictReader(f):
                v = r[col]
                out.append((f'{label} {v}', v, True))
    return out


def matcher(entries: list[tuple[str, str, bool]]):
    """The labels of the entries a line contains, in the entries' order. A whole-word entry made
    of word characters only (a function name, an address: thousands of them) matches exactly when
    a maximal run of word characters in the line equals it, so it is a dictionary lookup per token
    rather than a regex per line; the few others are regexes."""
    exact: dict[str, list[int]] = {}
    patterns = []
    for index, (_, text, whole_word) in enumerate(entries):
        if whole_word and WORD.fullmatch(text):
            exact.setdefault(text.lower(), []).append(index)
        elif whole_word:
            patterns.append((index, re.compile(rf'(?<![0-9A-Za-z_]){re.escape(text)}(?![0-9A-Za-z_])', re.I)))
        else:
            patterns.append((index, re.compile(re.escape(text), re.I)))

    def labels(line: str) -> list[str]:
        hits = {i for token in WORD.findall(line) for i in exact.get(token.lower(), ())}
        hits.update(i for i, pattern in patterns if pattern.search(line))
        return [entries[i][0] for i in sorted(hits)]
    return labels


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    root = ap.parse_args().root
    check = matcher(words(root))
    errs = []
    for top in SCOPE:
        for dp, _, fs in os.walk(os.path.join(root, top)):
            if '__pycache__' in dp:
                continue
            for fn in fs:
                if os.path.splitext(fn)[1] in SKIP_EXT:
                    continue
                path = os.path.join(dp, fn)
                rel = os.path.relpath(path, root)
                try:
                    text = open(path, encoding='utf-8').read()
                except (UnicodeDecodeError, OSError):
                    continue
                for n, ln in enumerate(text.splitlines(), 1):
                    for label in check(ln):
                        errs.append(f'{rel}:{n}: game-specific ({label})')
    for e in errs:
        print(f'agnostic: {e}', file=sys.stderr)
    return 1 if errs else 0

if __name__ == '__main__':
    sys.exit(main())
