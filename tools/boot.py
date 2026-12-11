#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Runs the boot harness (runtime/boot.c) on your executable and records the result.

usage: boot.py [--elf EBOOT.elf] [--param-sfo PARAM.SFO] [--nids NID_DB.xml] [--timeout S] [--trace] [--no-record]

The game's own system modules listed in game/modules.csv with action "map" are mapped next to the
executable (from the same directory: NAME.elf), and the executable's imports they export are
bound to them. Those with action "stub" (shipped, nothing imported from them) or "runtime" (a
system module whose functions the runtime provides) are not mapped: each is passed with its system
module id (the "sysmodule" column), and a request to load it at run time is reported as done.
The title's application parameters come from game/app_params.csv: a row with source "sfo" takes
its value from your own copy's parameter file (--param-sfo, default $BB_PARAM_SFO, then
$BB_DATA_ROOT/merged/sce_sys/param.sfo), a row with source "unread" is passed as such. --app0
(default $BB_APP0, then $BB_DATA_ROOT/merged) is your copy's application directory, which the
runtime serves read-only as /app0. Each run also gets a new empty folder, served writable as /data
(the game's scratch mount), and removed with the run.

Each row of game/module_hooks.csv replaces a function inside a mapped module before any guest code
runs: action "return" makes it return at once, "stop" ends the run there by name. Its first_bytes
are the function's first bytes as the mapped module holds them; a module holding others there is
refused.

Writes, from the run:
  symbols/boot.json           where the boot stops, the furthest boot milestone, the import
                              counts (read by tools/progress.py) and which stub modules the
                              guest loaded
  symbols/boot_history.csv    a dated row whenever boot progress or its failure location changes;
                              includes the outcome, phase, return site, and guest fault details
  symbols/imports.csv         every import of the executable and the mapped modules: importer,
                              library, symbol, kind, provider (a module, "runtime",
                              "runtime-unresolved", or empty);
                              tools/runtime_issues.py groups it
  symbols/module_functions.csv the mapped modules' functions the executable or another module
                              uses: tracked like game functions (status original), replaceable later
Prints "milestone reached: NAME" when the run gets further than the last recorded one.

--capture DIR records the inputs of the game's own functions into the capture library DIR
(docs/VERIFY.md, "Where inputs come from"): the game library's hooks become recording thunks that
trace sampled calls of each original (docs/capture-architecture.md) and write schema-1 cases to
DIR/<function>/: a recorded call always runs the game's original code. Other calls run the
replacements, as in any boot with --game-lib (the renderer needs some of them); with
--capture-originals no replacement runs at all.
--capture-functions picks which: all-edge-verified (default: every edge-verified function of
symbols/functions.csv), all (every hook), or a comma-separated list. With a --display, the
functions whose replacements report to the renderer are never recorded and their replacements run
for every call, even inside a recorded call of a caller, whose trace then ends there: the renderer
would otherwise miss that state and stop. --capture-cases caps the
distinct cases kept per function and run. A case identical to one DIR already holds is not
written again. A capture boot fails (exit 3) when the runtime never prints "capture: N of M
hooked function(s) can be recorded", or prints 0 of M: such a boot records nothing.

--clip FILE writes presented frames of the run to a silent video at full resolution: FILE ends in
.webm (VP9) or .mp4 (H.264), and must be outside the repository (it holds your own game's frames;
never commit it). --clip-start is the first presented frame (numbered from 0, as --display-capture
names them) and --clip-frames how many follow. The clip plays them at --clip-fps (30, the game's
presentation rate), one presented frame per step, however fast the run itself went. It has no
audio track and is never scaled (an odd width or height gets one row or column of black padding,
which the encoders need). The frames come from the display capture: into --display-capture's DIR
if given, else into a scratch folder next to FILE that keeps only the frames in range while the
run goes and is removed afterwards. Needs ffmpeg ($BB_FFMPEG, else on PATH). The wiki's media rule
caps a clip at 8 MiB; a larger result is written with a warning.

--elf defaults to $BB_ELF, then $BB_DATA_ROOT/elf/eboot.elf. --nids (a public NID database, for
names) defaults to $BB_NID_DB, then GhidraOrbis's nid_db.xml under ../tools. The harness binary
is $BB_PBBOOT or build/runtime/pbboot.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import glob
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_FIELDS = ('date', 'milestone', 'milestone_index', 'imports_total', 'imports_bundled', 'imports_implemented',
                  'imports_remaining', 'stops_at', 'outcome', 'phase', 'returns_to', 'fault_at', 'fault_signal',
                  'fault_address')
KEPT = ('phase', 'outcome', 'milestone', 'milestone_index', 'milestones', 'imports_total', 'imports_implemented',
        'imports_bundled', 'imports_unresolved', 'imports_remaining', 'imports_called', 'modules',
        'stub_modules', 'module_hooks', 'first_unimplemented', 'stopped_by_hook', 'runtime_stop', 'fault')
MODULE_HOOK_ACTIONS = ('return', 'stop')
IMPORT_FIELDS = ('importer', 'library', 'symbol', 'kind', 'provider')
MODULE_FIELDS = ('module', 'offset', 'size', 'symbol', 'status')
SFO_INTEGER = 0x0404


def default_elf() -> str:
    root = os.environ.get('BB_DATA_ROOT') or os.path.join(ROOT, '..', 'data')
    return os.environ.get('BB_ELF') or os.path.join(root, 'elf', 'eboot.elf')


def default_nids() -> str | None:
    if os.environ.get('BB_NID_DB'):
        return os.environ['BB_NID_DB']
    hits = sorted(glob.glob(os.path.join(ROOT, '..', 'tools', 'ghidra_*', 'Ghidra', 'Extensions', 'GhidraOrbis',
                                         'data', 'nid_db.xml')))
    return hits[-1] if hits else None


def module_rows(root: str) -> list[dict]:
    path = os.path.join(root, 'game', 'modules.csv')
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def mapped_modules(root: str) -> list[str]:
    return [r['module'] for r in module_rows(root) if r['action'] == 'map']


def stub_module_args(root: str) -> list[str]:
    """--stub-module ID:NAME for every module with action "stub" (shipped, not mapped) or "runtime"
    (a system module the runtime provides): a load of either is answered as done without mapping
    anything. One without an id is an error."""
    args = []
    for r in module_rows(root):
        if r['action'] not in ('stub', 'runtime'):
            continue
        sysmodule = (r.get('sysmodule') or '').strip()
        if not sysmodule:
            raise ValueError(f"game/modules.csv: {r['module']}: a stub module needs its sysmodule id")
        args += ['--stub-module', f"{sysmodule}:{r['module']}"]
    return args


def default_app0() -> str:
    """Your own copy's application directory, which the runtime serves read-only as /app0."""
    root = os.environ.get('BB_DATA_ROOT') or os.path.join(ROOT, '..', 'data')
    return os.environ.get('BB_APP0') or os.path.join(root, 'merged')


def default_param_sfo() -> str:
    root = os.environ.get('BB_DATA_ROOT') or os.path.join(ROOT, '..', 'data')
    return os.environ.get('BB_PARAM_SFO') or os.path.join(root, 'merged', 'sce_sys', 'param.sfo')


def sfo_integers(path: str) -> dict[str, int]:
    """The 32-bit integer entries of a parameter file (PSF: a header, an index of keys, the data)."""
    with open(path, 'rb') as f:
        data = f.read()
    magic, _version, key_table, data_table, count = struct.unpack_from('<4sIIII', data, 0)
    if magic != b'\0PSF':
        raise ValueError(f'{path}: not a parameter file')
    integers = {}
    for i in range(count):
        key_at, fmt, length, _max, data_at = struct.unpack_from('<HHIII', data, 20 + 16 * i)
        key_start = key_table + key_at
        key = data[key_start:data.index(b'\0', key_start)].decode('ascii')
        if fmt == SFO_INTEGER and length == 4:
            integers[key] = struct.unpack_from('<i', data, data_table + data_at)[0]
    return integers


def app_param_args(root: str, sfo_path: str) -> list[str]:
    """--app-param for every row of game/app_params.csv: "sfo" rows take the value of their key in
    the title's own parameter file (which must hold it), "unread" rows pass through."""
    path = os.path.join(root, 'game', 'app_params.csv')
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    integers = sfo_integers(sfo_path) if any(r['source'] == 'sfo' for r in rows) else {}
    args = []
    for r in rows:
        if r['source'] == 'unread':
            args += ['--app-param', f"{r['id']}=unread"]
        elif r['source'] == 'sfo':
            if r['key'] not in integers:
                raise ValueError(f"{sfo_path}: no integer {r['key']} (game/app_params.csv, id {r['id']})")
            args += ['--app-param', f"{r['id']}={integers[r['key']]}"]
        else:
            raise ValueError(f"game/app_params.csv: id {r['id']}: source must be sfo or unread")
    return args


# The console's system settings the runtime answers (sceSystemServiceParamGetInt): id 1 is the
# language, 1 English (United States) in the public id list. Your own choice overrides it:
# --system-param ID=VALUE.
SYSTEM_PARAM_DEFAULTS = {1: 1}


def system_param_args(overrides: list[str]) -> list[str]:
    """--system-param for every default, each replaced by an override of the same id."""
    params = dict(SYSTEM_PARAM_DEFAULTS)
    for item in overrides:
        key, _, value = item.partition('=')
        try:
            params[int(key, 0)] = int(value, 0)
        except ValueError:
            raise ValueError(f'--system-param {item}: want ID=VALUE')
    return [a for k in sorted(params) for a in ('--system-param', f'{k}={params[k]}')]


def module_hook_args(root: str) -> list[str]:
    """--module-hook MODULE.elf:OFFSET:SIZE:BYTES:ACTION:NAME for every row of game/module_hooks.csv.
    A row for a module game/modules.csv does not map, an unknown action, a non-numeric offset or
    size, first bytes that are not 5 to 16 lowercase hex bytes within the size, or an empty name is
    an error."""
    path = os.path.join(root, 'game', 'module_hooks.csv')
    if not os.path.isfile(path):
        return []
    mapped = set(mapped_modules(root))
    args = []
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            where = f"game/module_hooks.csv: {r['module']} {r['offset']}"
            if r['module'] not in mapped:
                raise ValueError(f'{where}: the module is not mapped (game/modules.csv)')
            if r['action'] not in MODULE_HOOK_ACTIONS:
                raise ValueError(f"{where}: action {r['action']!r} is neither return nor stop")
            if not r['name']:
                raise ValueError(f'{where}: no name')
            try:
                offset, size = int(r['offset'], 0), int(r['size'], 0)
            except ValueError:
                raise ValueError(f'{where}: offset and size must be numbers') from None
            first = r['first_bytes']
            if not re.fullmatch(r'(?:[0-9a-f]{2}){5,16}', first) or len(first) // 2 > size:
                raise ValueError(f'{where}: first_bytes must be 5 to 16 lowercase hex bytes, no more than the size')
            args += ['--module-hook', f"{r['module']}.elf:{offset:#x}:{size}:{first}:{r['action']}:{r['name']}"]
    return args


def reports_to_renderer(root: str, name: str) -> bool:
    """Whether the replacement tells the runtime's renderer what it emitted (runtime/render_observer.h).
    A recorded call runs the original instead, which tells nothing: with a display, the renderer
    would then miss that call's state and stop."""
    sys.path.insert(0, os.path.join(root, 'tools'))
    import verification
    # the replacement's own sources: a test that calls it may include the observer to check it
    return 'runtime/include/runtime/render_observer.h' in verification.source_files(root, name, tests=False)


def renderer_reporting(root: str) -> list[str]:
    """Every hooked function whose replacement reports to the renderer (game/hooks.csv)."""
    with open(os.path.join(root, 'game', 'hooks.csv'), newline='') as f:
        names = [r['replacement'].removeprefix('bb_') for r in csv.DictReader(f)]
    return [n for n in names if reports_to_renderer(root, n)]


def capture_functions(root: str, which: str, renderer: bool = False) -> str:
    """BB_CAPTURE_ONLY for --capture-functions: names, or "" for every hook. With the renderer
    running, all-edge-verified leaves out the functions whose replacements report to it."""
    if which == 'all':
        return ''
    if which != 'all-edge-verified':
        return ','.join(n.strip() for n in which.split(',') if n.strip())
    with open(os.path.join(root, 'symbols', 'functions.csv'), newline='') as f:
        names = [r['name'] for r in csv.DictReader(f) if r['status'] == 'edge-verified']
    return ','.join(n for n in names if not (renderer and reports_to_renderer(root, n)))


def capture_environment(root: str, directory: str, which: str, cases: int, elf: str,
                        originals: bool = False, renderer: bool = False) -> dict[str, str]:
    """The runtime's capture settings (runtime/capture.h, runtime/capture_hooks.c) for --capture."""
    env = {'BB_CAPTURE_DIR': os.path.abspath(directory), 'BB_CAPTURE_TRACE': '1',
           'BB_CAPTURE_ORIGINAL': '1' if originals else '0',
           'BB_CAPTURE_MAX': str(cases), 'BB_ELF': os.path.abspath(elf),
           'BB_CAPTURE_IMPORTS': os.path.join(root, 'symbols', 'imports.csv'),
           'BB_CAPTURE_ONLY': capture_functions(root, which, renderer)}
    if renderer:
        # Their replacements run for every call, also inside a recorded call of a caller (whose
        # trace then ends there): the renderer needs each report.
        env['BB_CAPTURE_NATIVE'] = ','.join(renderer_reporting(root))
    return env


# The runtime's report once it has prepared the hooks (runtime/capture_hooks.c). A capture boot
# without it, or with no hook it can record, records nothing however long it runs.
CAPTURE_BANNER = re.compile(r'capture: (\d+) of (\d+) hooked function\(s\) can be recorded')


def run_watching_capture(cmd: list[str], timeout: float, env: dict[str, str] | None) -> tuple[int, int | None]:
    """Runs the harness with its stderr passed through; returns its exit status and how many hooked
    functions the runtime said it can record (None when it never said)."""
    recordable: list[int] = []
    with subprocess.Popen(cmd, env=env, stderr=subprocess.PIPE, text=True, errors='replace') as p:

        def forward() -> None:
            for line in p.stderr:
                sys.stderr.write(line)
                banner = CAPTURE_BANNER.search(line)
                if banner:
                    recordable.append(int(banner.group(1)))

        reader = threading.Thread(target=forward, daemon=True)
        reader.start()
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            raise
        finally:
            reader.join(timeout=5)
    return p.returncode, (recordable[-1] if recordable else None)


def capture_problem(recordable: int | None) -> str | None:
    """Why a capture boot recorded nothing, from the runtime's report (None: it could record)."""
    if recordable is None:
        return ('the runtime never said how many hooked functions it can record (no "capture: N of M '
                'hooked function(s)" line): nothing was recorded')
    if recordable == 0:
        return 'the runtime can record none of the hooked functions: nothing was recorded'
    return None


# --clip: presented frames to a silent video (docs/ENEMY_OVERLAY.md, "Recording clips").
CLIP_ENCODERS = {
    '.webm': ['-c:v', 'libvpx-vp9', '-crf', '30', '-b:v', '0', '-row-mt', '1', '-deadline', 'good'],
    '.mp4': ['-c:v', 'libx264', '-crf', '18', '-preset', 'slow', '-movflags', '+faststart'],
}
CLIP_SIZE_CAP = 8 * 1024 * 1024
FRAME_NAME = re.compile(r'frame-(\d+)\.ppm$')


def clip_frames(directory: str, start: int, count: int) -> list[str]:
    """The capture's frames start..start+count-1 in order; an error names the first one missing."""
    paths = [os.path.join(directory, f'frame-{n:06d}.ppm') for n in range(start, start + count)]
    for n, path in enumerate(paths, start):
        if not os.path.isfile(path):
            have = sorted(int(m.group(1)) for m in map(FRAME_NAME.match, os.listdir(directory)) if m)
            got = f'frames {have[0]}..{have[-1]}' if have else 'no frames'
            raise ValueError(f'--clip: frame {n} was never presented (the capture has {got}); '
                             'lower --clip-start or --clip-frames, or raise --timeout')
    return paths


def clip_command(ffmpeg: str, pattern: str, fps: int, out: str) -> list[str]:
    """ffmpeg reading numbered PPM frames (pattern, e.g. DIR/clip-%06d.ppm) into a silent clip at the
    frames' own size: no scaling, only padding an odd dimension to the even size 4:2:0 needs."""
    encoder = CLIP_ENCODERS[os.path.splitext(out)[1].lower()]
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-framerate', str(fps), '-i', pattern,
            '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-pix_fmt', 'yuv420p', *encoder, '-an', out]


def write_clip(ffmpeg: str, directory: str, start: int, count: int, fps: int, out: str) -> int:
    """Encode frames start..start+count-1 of a display capture to out; returns its size in bytes."""
    frames = clip_frames(directory, start, count)
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(out))) as staged:
        for i, path in enumerate(frames):
            os.symlink(os.path.abspath(path), os.path.join(staged, f'clip-{i:06d}.ppm'))
        subprocess.run(clip_command(ffmpeg, os.path.join(staged, 'clip-%06d.ppm'), fps, out), check=True)
    return os.path.getsize(out)


class FramePruner:
    """Keeps a scratch display capture to the clip's frames while the run goes: every half second it
    removes the frames outside start..start+count-1, so a long boot never fills the disk. (Removing
    a frame the writer still has open is safe: its data goes when the writer closes it.)"""

    def __init__(self, directory: str, start: int, count: int):
        self.directory, self.start, self.end = directory, start, start + count
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def prune(self) -> None:
        for name in os.listdir(self.directory):
            m = FRAME_NAME.match(name)
            if m and not self.start <= int(m.group(1)) < self.end:
                try:
                    os.unlink(os.path.join(self.directory, name))
                except FileNotFoundError:
                    pass

    def run(self) -> None:
        while not self.stop.wait(0.5):
            self.prune()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
        self.prune()


def stops_at(b: dict) -> str:
    s = b.get('first_unimplemented')
    if s:
        return f"{s['caller']}->{s['library']}:{s['symbol'] or s['nid']}"
    h = b.get('stopped_by_hook')
    if h:
        return f"{h['module']}:{h['name']} (stop hook)"
    r = b.get('runtime_stop')
    if r:
        return f"runtime:{r['function']} ({r['reason']})"
    if b.get('fault'):
        return f"{b['outcome']} at {b['fault']['at']}"
    return b['outcome']


def record(status: dict, root: str, today: str) -> str | None:
    """Writes boot.json and the history row; returns the milestone name if it advanced."""
    kept = {k: status[k] for k in KEPT if k in status}
    with open(os.path.join(root, 'symbols', 'boot.json'), 'w') as f:
        json.dump(kept, f, indent=2, sort_keys=True)
        f.write('\n')
    path = os.path.join(root, 'symbols', 'boot_history.csv')
    rows = []
    if os.path.isfile(path):
        with open(path, newline='') as f:
            rows = list(csv.DictReader(f))
    first = kept.get('first_unimplemented') or kept.get('stopped_by_hook') or {}
    fault = kept.get('fault') or {}
    row = {
        'date': today,
        'stops_at': stops_at(kept),
        'outcome': kept.get('outcome', ''),
        'phase': kept.get('phase', ''),
        'returns_to': first.get('returns_to', ''),
        'fault_at': fault.get('at', ''),
        'fault_signal': fault.get('signal', ''),
        'fault_address': fault.get('address', ''),
    }
    for k in ('milestone', 'milestone_index', 'imports_total', 'imports_bundled', 'imports_implemented',
              'imports_remaining'):
        row[k] = str(kept.get(k, 0))
    last = rows[-1] if rows else None
    if not last or any(last.get(k, '') != row[k] for k in HISTORY_FIELDS[1:]):
        rows.append(row)
        with open(path, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, lineterminator='\n', restval='')
            w.writeheader()
            w.writerows({k: r.get(k, '') for k in HISTORY_FIELDS} for r in rows)
    if last and int(row['milestone_index']) > int(last['milestone_index']):
        return row['milestone']
    return None


def write_listing(listing: str, root: str) -> None:
    """imports.csv and module_functions.csv from `pbboot --imports` (tab-separated: importer,
    library, symbol, kind, provider, provider offset, size)."""
    imports, functions = set(), {}
    for line in listing.splitlines():
        if not line:
            continue
        importer, library, symbol, kind, provider, offset, size = line.split('\t')
        imports.add((importer, library, symbol, kind, provider))
        if provider and provider not in ('runtime', 'runtime-unresolved'):
            functions[(provider, offset)] = (provider, offset, size, symbol, 'original')
    with open(os.path.join(root, 'symbols', 'imports.csv'), 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(IMPORT_FIELDS)
        w.writerows(sorted(imports))
    path = os.path.join(root, 'symbols', 'module_functions.csv')
    # a status other than original (a replacement, later) is kept
    old = {}
    if os.path.isfile(path):
        with open(path, newline='') as f:
            old = {(r['module'], r['offset']): r['status'] for r in csv.DictReader(f)}
    with open(path, 'w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(MODULE_FIELDS)
        for key in sorted(functions):
            m, off, size, sym, status = functions[key]
            w.writerow((m, off, size, sym, old.get(key, status)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--elf', default=None)
    ap.add_argument('--nids', default=None)
    ap.add_argument('--timeout', type=int, default=30)
    ap.add_argument('--trace', action='store_true')
    ap.add_argument('--param-sfo', default=None, help="your own copy's sce_sys/param.sfo")
    ap.add_argument('--app0', default=None, help="your own copy's application directory (served read-only as /app0)")
    ap.add_argument('--savedata', default=None, metavar='DIR',
                    help='keep the game\'s save data in DIR (default: a new empty folder for each run)')
    ap.add_argument('--savedata-from', default=None, metavar='DIR',
                    help='start the run\'s new save folder as a copy of DIR (a checkpoint in the runtime\'s layout, '
                         '<user id>/<directory>/...); DIR itself is never changed')
    ap.add_argument('--system-param', action='append', default=[], metavar='ID=VALUE',
                    help='a console system setting, e.g. 1=18 for English (United Kingdom)')
    ap.add_argument('--addcont', action='append', default=[], metavar='LABEL',
                    help="an add-on you own, by its entitlement label (e.g. the game's expansion); default: none")
    ap.add_argument('--no-record', action='store_true', help='run and print only')
    ap.add_argument('--display', choices=('none', 'headless', 'window'), default='none',
                    help='show the frames: none (default), headless, or a window (needs Vulkan and SDL3)')
    ap.add_argument('--display-capture', default=None, metavar='DIR', help='write each presented frame to DIR as PPM')
    ap.add_argument('--clip', default=None, metavar='FILE',
                    help='write presented frames to a silent full-resolution clip FILE (.webm or .mp4, outside the '
                         'repository; needs ffmpeg). Not for recorded boots')
    ap.add_argument('--clip-start', type=int, default=0, metavar='N', help='with --clip: the first presented frame (default 0)')
    ap.add_argument('--clip-frames', type=int, default=None, metavar='N', help='with --clip: how many frames (required)')
    ap.add_argument('--clip-fps', type=int, default=30, metavar='N', help='with --clip: frames per second of the clip (default 30)')
    ap.add_argument('--frame-log', default=None, metavar='FILE',
                    help='write a line per presented frame to FILE (port, frame, monotonic ns): tools/frame_stats.py reads it')
    ap.add_argument('--game-lib', default=None, metavar='LIBRARY',
                    help="run the decompilation's replacements (the built game library, build/game/libbbgame.so) "
                         'in place of the originals; not for recorded boots')
    ap.add_argument('--audio', choices=('none', 'host'), default='none',
                    help='play the game\'s sound on this computer (host; needs SDL3) or not at all (none, default)')
    ap.add_argument('--input', choices=('none', 'host'), default='none',
                    help='read the controller from this computer\'s gamepad and keyboard (host; needs SDL3 and '
                         '--display window) or keep it at rest (none, default)')
    ap.add_argument('--input-script', default=None, metavar='SPEC',
                    help='play the controller from a timed script instead (SPEC, or @FILE), e.g. "45:down,47:cross" '
                         '(seconds; 700f for presented frames); the format is in runtime/include/runtime/input_host.h. '
                         'Not for recorded boots')
    ap.add_argument('--keyboard-text', default=None, metavar='TEXT',
                    help='answer each on-screen keyboard as if TEXT was typed and Done pressed (e.g. a name '
                         'for the character creation contract); without it the keyboard is canceled. Not for recorded boots')
    ap.add_argument('--capture', default=None, metavar='DIR',
                    help='record the inputs of the game\'s own functions into the capture library DIR (outside the '
                         'repository). Not for recorded boots')
    ap.add_argument('--capture-functions', default='all-edge-verified', metavar='WHICH',
                    help='with --capture: all-edge-verified (default), all, or NAME[,NAME...]')
    ap.add_argument('--capture-cases', type=int, default=200, metavar='N',
                    help='with --capture: distinct cases kept per function and run (default 200)')
    ap.add_argument('--capture-originals', action='store_true',
                    help='with --capture: no replacement runs, recorded or not (BB_CAPTURE_ORIGINAL)')
    a = ap.parse_args()
    if a.capture and not a.no_record:
        ap.error('--capture traces the game\'s functions: such a boot is not recorded (add --no-record)')
    if a.capture and a.capture_cases < 1:
        ap.error('--capture-cases: at least 1')
    if a.capture and os.path.realpath(a.capture).startswith(os.path.realpath(ROOT) + os.sep):
        ap.error('--capture: the capture library holds inputs from your own dump; keep it outside the repository')
    if a.savedata_from and a.savedata:
        ap.error('--savedata-from starts a new save folder: leave out --savedata')
    if a.savedata_from and not a.no_record:
        ap.error('--savedata-from starts from a checkpoint: such a boot is not recorded (add --no-record)')
    if a.savedata_from and not os.path.isdir(a.savedata_from):
        ap.error(f'--savedata-from {a.savedata_from}: not a folder')
    if a.keyboard_text is not None and not a.no_record:
        ap.error('--keyboard-text answers the title\'s keyboard: such a boot is not recorded (add --no-record)')
    if a.input_script and a.input == 'host':
        ap.error('--input-script plays the controller: leave out --input host')
    if a.input_script and not a.no_record:
        ap.error('--input-script presses buttons: such a boot is not recorded (add --no-record)')
    if a.input == 'host' and a.display != 'window':
        ap.error('--input host reads the gamepad and keyboard through the window: add --display window')
    if a.game_lib and not a.no_record:
        ap.error('--game-lib runs replacements in place of the originals: such a boot is not recorded (add --no-record)')
    ffmpeg = None
    if a.clip:
        if not a.no_record:
            ap.error('--clip records a video of the run: such a boot is not recorded (add --no-record)')
        if os.path.splitext(a.clip)[1].lower() not in CLIP_ENCODERS:
            ap.error('--clip: the file must end in .webm or .mp4')
        if os.path.realpath(a.clip).startswith(os.path.realpath(ROOT) + os.sep):
            ap.error('--clip: the clip holds frames of your own game; keep it outside the repository')
        if not os.path.isdir(os.path.dirname(os.path.abspath(a.clip))):
            ap.error(f'--clip {a.clip}: its folder does not exist')
        if a.clip_frames is None or a.clip_frames < 1 or a.clip_start < 0 or a.clip_fps < 1:
            ap.error('--clip needs --clip-frames N >= 1, --clip-start >= 0 and --clip-fps >= 1')
        ffmpeg = os.environ.get('BB_FFMPEG') or shutil.which('ffmpeg')
        if not ffmpeg:
            ap.error('--clip needs ffmpeg: install it or set BB_FFMPEG')
    elif a.clip_frames is not None:
        ap.error('--clip-frames goes with --clip FILE')
    elf = a.elf or default_elf()
    pbboot = os.environ.get('BB_PBBOOT') or os.path.join(ROOT, 'build', 'runtime', 'pbboot')
    for path, what in ((elf, 'executable (your own dump\'s eboot.elf)'), (pbboot, 'boot harness: build the repository')):
        if not os.path.isfile(path):
            print(f'boot: {path}: no {what}', file=sys.stderr)
            return 3
    objects = [elf]
    for name in mapped_modules(ROOT):
        path = os.path.join(os.path.dirname(elf), f'{name}.elf')
        if not os.path.isfile(path):
            print(f'boot: {path}: no module (tools/prepare_dump.sh writes the game\'s modules next to eboot.elf)',
                  file=sys.stderr)
            return 3
        objects += ['--module', path]
    try:
        stubs = stub_module_args(ROOT)
        stubs += app_param_args(ROOT, a.param_sfo or default_param_sfo())
        stubs += system_param_args(a.system_param)
        for label in a.addcont:
            stubs += ['--addcont', label]
        stubs += ['--app0', a.app0 or default_app0()]
        hooks = module_hook_args(ROOT)
    except (ValueError, OSError) as e:
        print(f'boot: {e}', file=sys.stderr)
        return 3
    nids = a.nids or default_nids()
    names = ['--nids', nids] if nids else []
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'status.json')
        # /data, the title's writable scratch mount: a new empty folder for each run, so every boot
        # starts alike and nothing the game writes outlives the run.
        data = os.path.join(d, 'data')
        os.mkdir(data)
        # Save data, the same way unless --savedata names a folder to keep saves in across runs.
        savedata = a.savedata or os.path.join(d, 'savedata')
        if a.savedata_from:
            shutil.copytree(a.savedata_from, savedata, symlinks=False)
        os.makedirs(savedata, exist_ok=True)
        cmd = [pbboot, *objects, *stubs, *hooks, '--data', data, '--savedata', savedata, '--status', out,
               '--timeout', str(a.timeout), *names,
               '--display', a.display, '--audio', a.audio, '--input', a.input]
        frames_dir = a.display_capture
        scratch = None
        if a.clip and not frames_dir:
            # A scratch capture next to the clip (not in the temporary folder, which may be memory).
            scratch = tempfile.TemporaryDirectory(prefix='.frames-', dir=os.path.dirname(os.path.abspath(a.clip)))
            frames_dir = scratch.name
        if frames_dir:
            cmd += ['--display-capture', frames_dir]
        if a.frame_log:
            cmd += ['--frame-log', os.path.abspath(a.frame_log)]
        if a.input_script:
            spec = a.input_script
            cmd += ['--input-script', '@' + os.path.abspath(spec[1:]) if spec.startswith('@') else spec]
        if a.keyboard_text is not None:
            cmd += ['--keyboard-text', a.keyboard_text]
        if a.trace:
            cmd.append('--trace')
        env = None
        if a.capture:
            # The hooks are where recording happens: the game library is loaded even without --game-lib.
            game_lib = a.game_lib or os.path.join(ROOT, 'build', 'game', 'libbbgame.so')
            if not a.game_lib:
                cmd += ['--game-lib', game_lib]
            env = {**os.environ, **capture_environment(ROOT, a.capture, a.capture_functions, a.capture_cases, elf,
                                                          a.capture_originals, a.display != 'none')}
        if a.game_lib:
            cmd += ['--game-lib', a.game_lib]
        # The guest runs in this process's child; a hard limit covers a runaway harness.
        def run_harness() -> tuple[int, int | None]:
            if a.capture:
                return run_watching_capture(cmd, a.timeout + 60, env)
            return subprocess.run(cmd, timeout=a.timeout + 60, env=env).returncode, None

        try:
            if scratch:
                with FramePruner(frames_dir, a.clip_start, a.clip_frames):
                    returncode, recordable = run_harness()
            else:
                returncode, recordable = run_harness()
            if returncode != 0 or not os.path.isfile(out):
                print(f'boot: harness failed (exit {returncode})', file=sys.stderr)
                return 3
            problem = capture_problem(recordable) if a.capture else None
            if problem:
                print(f'boot: --capture: {problem}', file=sys.stderr)
                return 3
            with open(out) as f:
                status = json.load(f)
            if a.clip:
                try:
                    size = write_clip(ffmpeg, frames_dir, a.clip_start, a.clip_frames, a.clip_fps, a.clip)
                except (ValueError, subprocess.CalledProcessError) as e:
                    print(f'boot: {e}', file=sys.stderr)
                    return 3
                print(f'clip: {a.clip}: frames {a.clip_start}..{a.clip_start + a.clip_frames - 1}, '
                      f'{a.clip_frames / a.clip_fps:.2f} s at {a.clip_fps} fps, {size} bytes, silent')
                if size > CLIP_SIZE_CAP:
                    print('clip: larger than the 8 MiB the wiki allows a clip; use fewer frames', file=sys.stderr)
        finally:
            if scratch:
                scratch.cleanup()
    if a.no_record:
        return 0
    listing = subprocess.run([pbboot, *objects, '--imports', *names], capture_output=True, text=True, timeout=120)
    if listing.returncode:
        print(f'boot: listing imports failed: {listing.stderr.strip()}', file=sys.stderr)
        return 3
    write_listing(listing.stdout, ROOT)
    reached = record(status, ROOT, datetime.date.today().isoformat())
    if reached:
        print(f'milestone reached: {reached}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
