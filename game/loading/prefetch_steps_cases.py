#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the CSPrefetchForSlowStorageStep push and cache steps
(game/loading/prefetch_steps.cpp), for tools/verify.py run.

usage: prefetch_steps_cases.py OUT_DIR push|init_cache|wait_cache

push: the list is an invented engine list (sentinel at +8, size at +0x10, allocator at +0x18) over
nodes laid out in one buffer (sentinel first, each node 0x18 bytes, linked both ways), or null; the
path is an invented wide string, or null. The SprjFile global (0x0593b118) points at an invented
SprjFile or is null: a missing one is reported through the fatal error call (0x024b55b0, a stub
compared with the file, the line's low 32 bits, the message and the name), whose stub may store
one (the global is read again). The request (0x01826510) is a stub compared with the file and the
path's text, answering an invented handle or null. The allocator's slot +0x58 is a stub compared
with the size and alignment, answering a new node. The request's stub may move the list's
sentinel (the push reads it after the request). Sizes up to one below the largest are cased; a
list at its largest size throws and a failed allocation faults or jumps out of a transaction, so
neither is cased (as in list_push_back_cases.py).

init_cache: the two paths (0x05528960, 0x055289c0) start as invented wide text (their digit places
blank or already holding other digits); the push (0x023df960) is a stub compared with the step's
list and the path's text at each call, so the six digits written before each of the 64 pushes
show. The two number tables (0x04b371d0, 38 entries; 0x04b37270, 26) are in the image's read-only
data, which a case cannot write: the numbers are the image's own, read at run time and not stored
here. Then the step count (0x023e3290, a stub compared with the step) and the step's slot +0x38 (a
stub), on the vtable read after the count; the count's stub may switch the vtable.

wait_cache: the step's list holds zero to four nodes (a ring through the sentinel); each node's
handle is an invented buffer with a state byte at +0x78, or null. Any non-null handle whose state is
not 4 makes the step return; otherwise every non-null handle is released through the SprjFile's
slot +0x30 (a stub compared with the file and the handle), each node is unlinked and freed through
the allocator's slot +0x70 (a stub compared with the allocator and the node) and the size lowered;
then +0xe8 is set, the count and slot +0x38 called. The release's stub may empty the list and its
size behind the step (no unlink, no free; its first spare free sets the size to 1, so a drain that
frees the sentinel ends), or unlink its own node and lower the size (the step frees the node it
reads after the release, not the one it released). A missing SprjFile is reported as in push, with
a report stub that stores one (with none stored the release goes through a null object and faults:
not cased); it is not looked at while a handle is not ready.

Every case also scripts spare calls per callee (one; eight in wait_cache), so an unexpected call
is recorded instead of running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'push': '0x023df960', 'init_cache': '0x023dfac0', 'wait_cache': '0x023dfd20'}

ALLOCATE, FREE, RELEASE, NEXT_SLOT = '0x00400100', '0x00400110', '0x00400120', '0x00400130'  # invented
NEXT_OTHER = '0x00400140'
SPRJ_FILE = '0x0593b118'
REQUEST, PUSH, COUNT, FATAL = '0x01826510', '0x023df960', '0x023e3290', '0x024b55b0'
FIRST_PATH, SECOND_PATH = 0x05528960, 0x055289c0
FIRST_COUNT, SECOND_COUNT = 38, 26
FIRST_PATH_BYTES, SECOND_PATH_BYTES = 0x4c, 0x20   # through the last digit and the character after it

NODE = 0x18
LIST_SENTINEL, LIST_SIZE, LIST_ALLOCATOR = 0x8, 0x10, 0x18
HANDLES, DONE, STATE = 0xc8, 0xe8, 0x78
MAX_SIZE = ((1 << 64) - 1) // NODE - 1


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def base(variant, cid):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
            'buffers': {}, 'args': {}, 'memory': [], 'imports': [], 'stubs': []}


def spares(c, callees, count=1):
    """`count` more scripted calls per callee (as in delay_delete_cases.py)."""
    c['stubs'] += [{'address': a, 'argc': n, 'ret': 0} for a, n in callees] * count
    return c


def sprj(c, present, report_stores=False):
    """The SprjFile global and, when it is missing, the report (its stub may store one)."""
    b = c['buffers']
    b['sprj'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['sprj2'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['sprj_vtable'] = {'size': 0x40, 'bytes': 'e6' * 0x40}
    c['memory'] += [{'addr': 'buf:sprj', 'pointer': 'sprj_vtable'}, {'addr': 'buf:sprj2', 'pointer': 'sprj_vtable'},
                    {'addr': 'buf:sprj_vtable+0x30', 'guest': RELEASE},
                    {'addr': SPRJ_FILE, 'pointer': 'sprj'} if present else {'addr': SPRJ_FILE, 'bytes': q(0)}]
    if present:
        return []
    writes = [{'addr': SPRJ_FILE, 'pointer': 'sprj2'}] if report_stores else []
    return [{'address': FATAL, 'argc': 4, 'argi': [0, 2, 3], 'argu32': [1], 'writes': writes}]


def ring(c, name, count, size=None):
    """An engine list at buf:name over `count` nodes in buf:name_nodes (sentinel first)."""
    b, m = c['buffers'], c['memory']
    b[name] = {'size': 0x20, 'bytes': 'a1' * 0x20}
    b[f'{name}_nodes'] = {'size': NODE * (count + 1), 'bytes': '4b' * (NODE * (count + 1))}
    for i in range(count + 1):
        after, before = NODE * ((i + 1) % (count + 1)), NODE * ((i - 1) % (count + 1))
        m += [{'addr': f'buf:{name}_nodes+{NODE * i:#x}', 'pointer': f'{name}_nodes+{after:#x}'},
              {'addr': f'buf:{name}_nodes+{NODE * i + 8:#x}', 'pointer': f'{name}_nodes+{before:#x}'}]
    m += [{'addr': f'buf:{name}+{LIST_SENTINEL:#x}', 'pointer': f'{name}_nodes+0x0'},
          {'addr': f'buf:{name}+{LIST_SIZE:#x}', 'bytes': q(count if size is None else size)},
          {'addr': f'buf:{name}+{LIST_ALLOCATOR:#x}', 'pointer': 'allocator'}]


def allocator(c):
    b = c['buffers']
    b['allocator'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['allocator_vtable'] = {'size': 0x80, 'bytes': 'e7' * 0x80}
    c['memory'] += [{'addr': 'buf:allocator', 'pointer': 'allocator_vtable'},
                    {'addr': 'buf:allocator_vtable+0x58', 'guest': ALLOCATE},
                    {'addr': 'buf:allocator_vtable+0x70', 'guest': FREE}]


def push_case(cid, path=True, has_list=True, count=2, size=None, present=True, report_stores=False,
              handle=True, request_moves_sentinel=False):
    c = base('push', cid)
    b = c['buffers']
    allocator(c)
    # 0x20 bytes of text (compared at the request) and 0x20 more after it, so a request that reads
    # from another place in the path still compares as text.
    b['path'] = {'size': 0x40, 'bytes': ''.join(struct.pack('<H', 0x61 + i).hex() for i in range(15)) + '0000'
                 + '7e' * 0x20}
    b['handle'] = {'size': 0x80, 'bytes': '9c' * 0x80}
    b['node'] = {'size': NODE, 'bytes': 'd2' * NODE}
    ring(c, 'list', count, size)
    ring(c, 'other', 1)
    c['args'] = {'rdi': 'buf:list' if has_list else 0, 'rsi': 'buf:path' if path else 0}
    if path:
        c['stubs'] += sprj(c, present, report_stores)
        writes = []
        if request_moves_sentinel:
            writes = [{'addr': f'buf:list+{LIST_SENTINEL:#x}', 'pointer': 'other_nodes+0x0'}]
        c['stubs'].append({'address': REQUEST, 'argc': 2, 'argmem': [{'arg': 1, 'size': 0x20}],
                           'ret': 'buf:handle' if handle else 0, 'writes': writes})
        if has_list:
            c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:node'})
    else:
        sprj(c, present)
    # The spare allocation answers a second node, so an extra append shows as calls and writes
    # instead of a store through null.
    b['spare_node'] = {'size': NODE, 'bytes': 'd3' * NODE}
    spares(c, [(FATAL, 4), (REQUEST, 2)])
    c['stubs'].append({'address': ALLOCATE, 'argc': 3, 'ret': 'buf:spare_node'})
    return c


def push_cases():
    return [push_case('null_path', path=False),
            # A null path returns before the singleton is required: a missing one reports nothing.
            push_case('null_path_missing_sprj', path=False, present=False),
            push_case('null_path_null_list', path=False, has_list=False),
            push_case('empty', count=0),
            push_case('one', count=1),
            push_case('two'),
            push_case('five', count=5),
            push_case('null_handle', handle=False),
            push_case('null_list', has_list=False),
            push_case('null_list_null_handle', has_list=False, handle=False),
            push_case('missing', present=False),
            push_case('missing_report_stores_one', present=False, report_stores=True),
            push_case('missing_null_list', present=False, has_list=False),
            push_case('request_moves_sentinel', request_moves_sentinel=True),
            push_case('size_below_largest', size=MAX_SIZE - 1),
            push_case('size_out_of_step', count=3, size=7)]


def step(c):
    """The step: vtable at +0 (slot +0x38 a stub), the list at +0xc8, the done byte at +0xe8."""
    b = c['buffers']
    b['step'] = {'size': 0xf0, 'bytes': 'a7' * 0xf0}
    b['step_vtable'] = {'size': 0x40, 'bytes': 'e1' * 0x40}
    b['step_vtable2'] = {'size': 0x40, 'bytes': 'e2' * 0x40}
    c['memory'] += [{'addr': 'buf:step', 'pointer': 'step_vtable'},
                    {'addr': 'buf:step_vtable+0x38', 'guest': NEXT_SLOT},
                    {'addr': 'buf:step_vtable2+0x38', 'guest': NEXT_OTHER}]
    c['args'] = {'rdi': 'buf:step'}


def move_on(c, switch_vtable=False):
    writes = [{'addr': 'buf:step', 'pointer': 'step_vtable2'}] if switch_vtable else []
    c['stubs'] += [{'address': COUNT, 'argc': 1, 'writes': writes},
                   {'address': NEXT_OTHER if switch_vtable else NEXT_SLOT, 'argc': 1}]


STEP_CALLEES = [(COUNT, 1), (NEXT_SLOT, 1), (NEXT_OTHER, 1)]


def wide(text, size):
    raw = ''.join(struct.pack('<H', ord(ch)).hex() for ch in text)
    return (raw + '5f00' * size)[:size * 2]


def init_cache_case(cid, first_text, second_text, switch_vtable=False):
    """first_text, second_text: the invented wide text the two paths start as."""
    c = base('init_cache', cid)
    step(c)
    c['memory'] += [{'addr': f'{FIRST_PATH:#010x}', 'bytes': wide(first_text, FIRST_PATH_BYTES)},
                    {'addr': f'{SECOND_PATH:#010x}', 'bytes': wide(second_text, SECOND_PATH_BYTES)}]
    c['stubs'] += [{'address': PUSH, 'argc': 2, 'argmem': [{'arg': 1, 'size': FIRST_PATH_BYTES}]}
                   for _ in range(FIRST_COUNT)]
    c['stubs'] += [{'address': PUSH, 'argc': 2, 'argmem': [{'arg': 1, 'size': SECOND_PATH_BYTES}]}
                   for _ in range(SECOND_COUNT)]
    move_on(c, switch_vtable)
    return spares(c, [(PUSH, 2)] + STEP_CALLEES)


def init_cache_cases():
    return [init_cache_case('invented_paths', 'first:/invented/path/for/case/xxxxxx.x', 'second:/xxxxxx.y'),
            init_cache_case('digits_prefilled', 'a' * 31 + '987654' + 'b', 'c' * 9 + '123456' + 'd'),
            init_cache_case('count_switches_vtable', 'first:/invented/path/for/case/zzzzzz.z', 'second:/zzzzzz.w',
                            switch_vtable=True)]


WAIT_CALLEES = [(FATAL, 4), (RELEASE, 2), (FREE, 2)] + STEP_CALLEES
# Enough spares for a wrong walk or drain over the longest list (four nodes) to be recorded and
# compared instead of running out of scripted calls.
WAIT_SPARES = 8


def wait_case(cid, states, present=True, report_stores=False, release_empties=None, release_unlinks=None,
              switch_vtable=False):
    """states: one entry per node, the handle's state byte, or None for a null handle.
    release_empties: the node whose release stub empties the list (sentinel to itself, size 0).
    release_unlinks: the node whose release stub unlinks that node itself (sentinel to the next node
    and back, size lowered): the step then frees the node it reads after the release."""
    c = base('wait_cache', cid)
    step(c)
    allocator(c)
    b, m = c['buffers'], c['memory']
    n = len(states)
    b['nodes'] = {'size': NODE * (n + 1), 'bytes': '4b' * (NODE * (n + 1))}
    for i in range(n + 1):
        m += [{'addr': f'buf:nodes+{NODE * i:#x}', 'pointer': f'nodes+{NODE * ((i + 1) % (n + 1)):#x}'},
              {'addr': f'buf:nodes+{NODE * i + 8:#x}', 'pointer': f'nodes+{NODE * ((i - 1) % (n + 1)):#x}'}]
    # The sentinel's value field: a handle in state 4, so a walk that took it for a node would
    # release it (and show).
    b['sentinel_handle'] = {'size': 0x80, 'bytes': '9d' * 0x80}
    m += [{'addr': 'buf:sentinel_handle+0x78', 'bytes': '04'},
          {'addr': 'buf:nodes+0x10', 'pointer': 'sentinel_handle'}]
    for i, state in enumerate(states):
        at = f'buf:nodes+{NODE * (i + 1) + 0x10:#x}'
        if state is None:
            m.append({'addr': at, 'bytes': q(0)})
        else:
            b[f'handle{i}'] = {'size': 0x80, 'bytes': f'{0x90 + i:02x}' * 0x80}
            m += [{'addr': f'buf:handle{i}+{STATE:#x}', 'bytes': f'{state:02x}'}, {'addr': at, 'pointer': f'handle{i}'}]
    m += [{'addr': f'buf:step+{HANDLES + LIST_SENTINEL:#x}', 'pointer': 'nodes+0x0'},
          {'addr': f'buf:step+{HANDLES + LIST_SIZE:#x}', 'bytes': q(n)},
          {'addr': f'buf:step+{HANDLES + LIST_ALLOCATOR:#x}', 'pointer': 'allocator'}]
    # A missing SprjFile is only cased with a report that stores one: the first release reports it,
    # the later ones find it (with none stored, the release would go through a null object).
    report = sprj(c, present, report_stores)
    if any(s is not None and s != 4 for s in states):
        return spares(c, WAIT_CALLEES, WAIT_SPARES)
    # The drain, simulated on the invented list: node k sits at NODE * (k + 1) of buf:nodes.
    order, size = list(range(n)), n
    while size != 0:
        assert order, 'the drain would not end'
        front = order[0]
        if states[front] is not None:
            c['stubs'] += report
            report = []
            writes = []
            if release_empties == front:
                writes = [{'addr': 'buf:nodes+0x0', 'pointer': 'nodes+0x0'},
                          {'addr': f'buf:step+{HANDLES + LIST_SIZE:#x}', 'bytes': q(0)}]
                order, size = [], 0
            elif release_unlinks == front:
                after = NODE * (order[1] + 1) if len(order) > 1 else 0
                writes = [{'addr': 'buf:nodes+0x0', 'pointer': f'nodes+{after:#x}'},
                          {'addr': f'buf:nodes+{after + 8:#x}', 'pointer': 'nodes+0x0'},
                          {'addr': f'buf:step+{HANDLES + LIST_SIZE:#x}', 'bytes': q(size - 1)}]
                order, size = order[1:], size - 1
            c['stubs'].append({'address': RELEASE, 'argc': 2, 'writes': writes})
        if not order:
            continue
        c['stubs'].append({'address': FREE, 'argc': 2})
        order, size = order[1:], size - 1
    move_on(c, switch_vtable)
    if release_empties is not None:
        # Never reached by the step: a drain that freed the sentinel anyway gets its size set to 1
        # here, so lowering it ends that drain (as a recorded extra free) instead of looping.
        c['stubs'].append({'address': FREE, 'argc': 2,
                           'writes': [{'addr': f'buf:step+{HANDLES + LIST_SIZE:#x}', 'bytes': q(1)}]})
    return spares(c, WAIT_CALLEES, WAIT_SPARES)


def with_writes(c, callee, writes, n=0):
    [s for s in c['stubs'] if s['address'] == callee][n].setdefault('writes', []).extend(writes)
    return c


def wait_cases():
    out = [wait_case('empty', []),
           wait_case('one_ready', [4]),
           wait_case('all_ready', [4, 4, 4, 4]),
           wait_case('null_handles', [None, None]),
           wait_case('mixed_null_ready', [None, 4, None, 4]),
           wait_case('count_switches_vtable', [4, 4], switch_vtable=True)]
    for state in (0, 3, 5, 0xff):
        out += [wait_case(f'first_not_ready_{state:x}', [state, 4, 4]),
                wait_case(f'middle_not_ready_{state:x}', [4, state, 4]),
                wait_case(f'last_not_ready_{state:x}', [4, 4, state])]
    out += [wait_case('not_ready_after_null', [None, 3]),
            wait_case('missing_report_stores_one', [4, 4], present=False, report_stores=True),
            wait_case('missing_not_ready', [3], present=False),
            wait_case('release_empties_list', [4, 4, 4], release_empties=1),
            wait_case('release_unlinks_first', [4, 4, 4, 4], release_unlinks=0),
            wait_case('release_unlinks_middle', [4, None, 4, 4], release_unlinks=2)]
    # The first free moves the sentinel to a second ring of one node, whose handle is released next.
    moves = wait_case('free_moves_sentinel', [4, 4])
    moves['buffers']['nodes2'] = {'size': 2 * NODE, 'bytes': '4f' * (2 * NODE)}
    moves['buffers']['handle_other'] = {'size': 0x80, 'bytes': '9e' * 0x80}
    for at, to in ((0, NODE), (8, NODE), (NODE, 0), (NODE + 8, 0)):
        moves['memory'].append({'addr': f'buf:nodes2+{at:#x}', 'pointer': f'nodes2+{to:#x}'})
    moves['memory'].append({'addr': f'buf:nodes2+{NODE + 0x10:#x}', 'pointer': 'handle_other'})
    # The free writes the size, which is lowered after it. The second release is never reached by
    # the original: it ends a wrong drain instead of letting it loop.
    size = f'buf:step+{HANDLES + LIST_SIZE:#x}'
    sizes = with_writes(wait_case('free_writes_size', [4]), FREE, [{'addr': size, 'bytes': q(1)}])
    with_writes(sizes, RELEASE, [{'addr': size, 'bytes': q(0)}], 1)
    out += [with_writes(wait_case('release_switches_sprj', [4, 4]), RELEASE,
                        [{'addr': SPRJ_FILE, 'pointer': 'sprj2'}]),
            with_writes(moves, FREE,
                        [{'addr': f'buf:step+{HANDLES + LIST_SENTINEL:#x}', 'pointer': 'nodes2+0x0'}]),
            sizes,
            with_writes(wait_case('free_writes_links', [4]), FREE,
                        [{'addr': 'buf:nodes+0x0', 'pointer': f'nodes+{NODE:#x}'}]),
            with_writes(wait_case('count_clears_done', [4]), COUNT,
                        [{'addr': f'buf:step+{DONE:#x}', 'bytes': '00'}])]
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'push': push_cases, 'init_cache': init_cache_cases, 'wait_cache': wait_cases}[sys.argv[2]]()
    ids = [c['id'] for c in out]
    assert len(ids) == len(set(ids)), 'duplicate case ids'
    os.makedirs(sys.argv[1], exist_ok=True)
    for c in out:
        with open(os.path.join(sys.argv[1], f"{c['id']}.json"), 'w') as f:
            json.dump(c, f, indent=1)
    print(f'{len(out)} cases written to {sys.argv[1]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
