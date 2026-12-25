#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Edge cases for the delay delete manager and steps (game/engine/delay_delete.cpp), for
tools/verify.py run.

usage: delay_delete_cases.py OUT_DIR update|step_update|step_finish

update: the manager is a buffer whose +0x4a0 points at an invented list (sentinel at +8, size at
+0x10, allocator at +0x18); the sentinel and one to four nodes are buffers linked both ways in a
ring. Each node holds an object (a buffer whose vtable slot +0x10 is a stub compared with the object
and the argument), an argument (a buffer pointer or a number) and a frame count. Counts 2, 1, 0, -1,
0x7fffffff and 0x80000000 (only 0 or less is due; every count is lowered by one, the lowest one
wrapping). The list's allocator slot +0x70 is a stub compared with the allocator and the node.
The delete stub may switch +0x4a0 to a second list whose sentinel field names a node of the first
(the unlink, the free and the size go to the second list and the walk ends at that node), switch it
to a third list whose sentinel field names the current node (no unlink, no free; the walk then
passes the first list's own sentinel, whose count is positive, and ends back at the node; a walk
that freed the node anyway would call the third list's allocator, whose stub moves +0x4a0 to a
list that ends that walk too, so the difference shows as a call), or
rewrite the current node's next node (the walk and the unlink follow the value read after it).

step_update: the singleton global (0x058b1d10) points at a manager buffer or is null; the update
(0x0135d200) is a stub compared with the manager; a missing manager is reported through the fatal
error call (0x024b55b0, a stub compared with the file, the line's low 32 bits, the message and the
name 0x04d3aed3), and the report's stub may store a manager (the global is read again).

step_finish: the global null (only the state is stored) or a manager: the owner lookup (0x0247b720)
is a stub compared with the manager and answering an invented allocator, the destructor
(0x0135d040) a stub compared with the manager, the allocator's slot +0x70 a stub compared with the
allocator and the manager; the global ends null. The destructor's stub may rewrite the global (it
is cleared after the free) or switch the allocator's vtable (the slot is read after the destructor);
the free's stub may rewrite the global. The state at +0x5c starts at 0, 2, -1 or 0x7fffffff and
ends at -1.

Every case also scripts one spare call per callee, so an unexpected call is recorded instead of
running the real function. Generated fixtures, not inputs recorded in a game run.
"""
import json
import os
import struct
import sys

ADDRESSES = {'update': '0x0135d200', 'step_update': '0x02427250', 'step_finish': '0x024272a0'}

DESTROY, FREE, FREE_2 = '0x00400100', '0x00400110', '0x00400120'   # invented slots, stubbed
FREE_OTHER = '0x00400130'
INSTANCE = '0x058b1d10'
UPDATE, MANAGER_DESTROY, HEAP_OWNING, FATAL = '0x0135d200', '0x0135d040', '0x0247b720', '0x024b55b0'
SINGLETON_FILE, SINGLETON_MESSAGE, SINGLETON_LINE, MANAGER_NAME = '0x04d3b369', '0x04d3b3bd', 0xb1, '0x04d3aed3'

PENDING = 0x4a0
NODE_SIZE = 0x28
NEXT, PREV, OBJECT, ARGUMENT, FRAMES = 0x0, 0x8, 0x10, 0x18, 0x20
SENTINEL, SIZE, ALLOCATOR = 0x8, 0x10, 0x18


def q(v):
    return struct.pack('<Q', v & 0xffffffffffffffff).hex()


def i32(v):
    return struct.pack('<I', v & 0xffffffff).hex()


def base(variant, cid):
    return {'schema': 1, 'address': ADDRESSES[variant], 'id': cid, 'returns': 'void',
            'buffers': {}, 'args': {}, 'memory': [], 'imports': [], 'stubs': []}


def spares(c, callees):
    """One more scripted call per callee (as in text_input_steps_cases.py)."""
    c['stubs'] += [{'address': a, 'argc': n, 'ret': 0} for a, n in callees]
    return c


UPDATE_CALLEES = [(DESTROY, 2), (FREE, 2), (FREE_2, 2)]


def update_case(cid, counts, arguments=None, switch=None, rewrite_next=None, size=None):
    """counts: the frame counts of the nodes, in list order. switch: (node index, 'second'|'third')
    for the delete of that node. rewrite_next: (node index, new next index) for the delete of that
    node. size: the list's size field (default: the node count)."""
    c = base('update', cid)
    b, m = c['buffers'], c['memory']
    n = len(counts)
    arguments = arguments or [f'buf:argument{i}' for i in range(n)]
    b['manager'] = {'size': 0x4a8, 'bytes': '3c' * 0x4a8}
    b['list'] = {'size': 0x20, 'bytes': '4b' * 0x20}
    b['allocator'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['allocator_vtable'] = {'size': 0x80, 'bytes': 'e1' * 0x80}
    b['sentinel'] = {'size': NODE_SIZE, 'bytes': '5d' * NODE_SIZE}
    b['object_vtable'] = {'size': 0x20, 'bytes': 'e2' * 0x20}
    m += [{'addr': f'buf:manager+{PENDING:#x}', 'pointer': 'list'},
          {'addr': f'buf:list+{SENTINEL:#x}', 'pointer': 'sentinel'},
          {'addr': f'buf:list+{SIZE:#x}', 'bytes': q(n if size is None else size)},
          {'addr': f'buf:list+{ALLOCATOR:#x}', 'pointer': 'allocator'},
          {'addr': 'buf:allocator', 'pointer': 'allocator_vtable'},
          {'addr': 'buf:allocator_vtable+0x70', 'guest': FREE},
          {'addr': 'buf:object_vtable+0x10', 'guest': DESTROY},
          # The sentinel's own count is positive: a walk that reaches it as a node only lowers it.
          {'addr': f'buf:sentinel+{FRAMES:#x}', 'bytes': i32(5)}]
    names = ['sentinel'] + [f'node{i}' for i in range(n)]
    third_free = None
    for i in range(n):
        b[f'node{i}'] = {'size': NODE_SIZE, 'bytes': f'{0x60 + i:02x}' * NODE_SIZE}
        b[f'object{i}'] = {'size': 0x10, 'bytes': '00' * 0x10}
        b[f'argument{i}'] = {'size': 0x10, 'bytes': f'{0x70 + i:02x}' * 0x10}
        m += [{'addr': f'buf:object{i}', 'pointer': 'object_vtable'},
              {'addr': f'buf:node{i}+{OBJECT:#x}', 'pointer': f'object{i}'},
              {'addr': f'buf:node{i}+{FRAMES:#x}', 'bytes': i32(counts[i])}]
        arg = arguments[i]
        m.append({'addr': f'buf:node{i}+{ARGUMENT:#x}', 'pointer': arg[4:]} if isinstance(arg, str)
                 else {'addr': f'buf:node{i}+{ARGUMENT:#x}', 'bytes': q(arg)})
    for k, name in enumerate(names):
        m += [{'addr': f'buf:{name}+{NEXT:#x}', 'pointer': names[(k + 1) % len(names)]},
              {'addr': f'buf:{name}+{PREV:#x}', 'pointer': names[k - 1]}]
    c['args'] = {'rdi': 'buf:manager'}

    # The calls the original makes, in order (the walk is simulated on the invented ring).
    nxt = {names[k]: names[(k + 1) % len(names)] for k in range(len(names))}
    frames = {f'node{i}': counts[i] for i in range(n)}
    frames['sentinel'] = 5
    end, free = 'sentinel', FREE
    node = nxt['sentinel']
    steps = 0
    while node != end:
        steps += 1
        assert steps < 20, 'walk does not end'
        before = frames[node]
        frames[node] = before - 1
        if before > 0:
            node = nxt[node]
            continue
        i = int(node[4:])
        writes = []
        if switch and switch[0] == i:
            kind = switch[1]
            lst = f'{kind}_list'
            b[lst] = {'size': 0x20, 'bytes': '4c' * 0x20}
            b[f'{kind}_allocator'] = {'size': 0x10, 'bytes': '00' * 0x10}
            b[f'{kind}_allocator_vtable'] = {'size': 0x80, 'bytes': 'e3' * 0x80}
            target = f'node{i + 1}' if kind == 'second' else node
            m += [{'addr': f'buf:{lst}+{SENTINEL:#x}', 'pointer': target},
                  {'addr': f'buf:{lst}+{SIZE:#x}', 'bytes': q(7)},
                  {'addr': f'buf:{lst}+{ALLOCATOR:#x}', 'pointer': f'{kind}_allocator'},
                  {'addr': f'buf:{kind}_allocator', 'pointer': f'{kind}_allocator_vtable'},
                  {'addr': f'buf:{kind}_allocator_vtable+0x70', 'guest': FREE_2}]
            writes.append({'addr': f'buf:manager+{PENDING:#x}', 'pointer': lst})
            end, free = target, FREE_2
            if kind == 'third':
                # Only a walk that frees the node calls this allocator: its stub then switches +0x4a0
                # to a fourth list whose sentinel field names the next node, so that walk still ends.
                after_node = nxt[node]
                b['fourth_list'] = {'size': 0x20, 'bytes': '4d' * 0x20}
                m += [{'addr': f'buf:fourth_list+{SENTINEL:#x}', 'pointer': after_node},
                      {'addr': f'buf:fourth_list+{ALLOCATOR:#x}', 'pointer': 'third_allocator'}]
                third_free = {'address': FREE_2, 'argc': 2,
                              'writes': [{'addr': f'buf:manager+{PENDING:#x}', 'pointer': 'fourth_list'}]}
        if rewrite_next and rewrite_next[0] == i:
            new = names[rewrite_next[1] + 1]
            writes.append({'addr': f'buf:{node}+{NEXT:#x}', 'pointer': new})
            nxt[node] = new
        c['stubs'].append({'address': DESTROY, 'argc': 2, 'writes': writes})
        after = nxt[node]
        if node != end:
            c['stubs'].append({'address': free, 'argc': 2})
            prev = [k for k, v in nxt.items() if v == node][0]
            nxt[prev] = after
        node = after
    if third_free:
        c['stubs'].append(third_free)
    return spares(c, UPDATE_CALLEES)


def with_writes(c, callee, writes):
    next(s for s in c['stubs'] if s['address'] == callee).setdefault('writes', []).extend(writes)
    return c


def update_cases():
    out = [update_case('empty', [])]
    for count in (2, 1, 0, -1, 0x7fffffff, -0x80000000):
        out.append(update_case(f'one_{count & 0xffffffff:x}', [count]))
    out += [update_case('due_first', [0, 3, 2]),
            update_case('due_last', [3, 2, -1]),
            update_case('due_adjacent', [1, 0, -5, 2]),
            update_case('all_due', [0, 0, 0, 0]),
            update_case('none_due', [1, 2, 3, 0x7fffffff]),
            update_case('arguments_numbers', [0, 0, 1], arguments=[0, 0xffffffffffffffff, 1]),
            update_case('size_large', [0, 1], size=0x8000000000000000),
            update_case('delete_switches_list', [0, 0, 0, 1], switch=(0, 'second')),
            update_case('delete_makes_node_sentinel', [0], switch=(0, 'third')),
            update_case('delete_rewrites_next', [0, 1, 1, 0], rewrite_next=(0, 2))]
    # The free points the manager at a list whose sentinel is the next node: the walk ends there,
    # because the list pointer is read again after the free.
    moved = update_case('free_switches_list', [0, 1])
    moved['buffers']['after_free'] = {'size': 0x20, 'bytes': '4e' * 0x20}
    moved['memory'].append({'addr': f'buf:after_free+{SENTINEL:#x}', 'pointer': 'node1'})
    out += [with_writes(moved, FREE, [{'addr': f'buf:manager+{PENDING:#x}', 'pointer': 'after_free'}]),
            # The delete writes the node's count: the lowered count was stored before it.
            with_writes(update_case('delete_writes_count', [0]), DESTROY,
                        [{'addr': f'buf:node0+{FRAMES:#x}', 'bytes': i32(7)}]),
            # The free writes the size: it is lowered after it.
            with_writes(update_case('free_writes_size', [0]), FREE,
                        [{'addr': f'buf:list+{SIZE:#x}', 'bytes': q(5)}]),
            # The free writes the sentinel's next: the node was unlinked before it.
            with_writes(update_case('free_writes_links', [0]), FREE,
                        [{'addr': f'buf:sentinel+{NEXT:#x}', 'pointer': 'node0'}])]
    return out


STEP_UPDATE_CALLEES = [(UPDATE, 1), (FATAL, 4)]


def step_case(variant, cid, state=0):
    c = base(variant, cid)
    c['buffers']['step'] = {'size': 0x60, 'bytes': 'a7' * 0x60}
    c['buffers']['manager'] = {'size': 0x4a8, 'bytes': '3c' * 0x4a8}
    c['buffers']['other_manager'] = {'size': 0x4a8, 'bytes': '3d' * 0x4a8}
    c['memory'].append({'addr': 'buf:step+0x5c', 'bytes': i32(state)})
    c['args'] = {'rdi': 'buf:step'}
    return c


def step_update_case(cid, present=True, report_stores=False):
    c = step_case('step_update', cid)
    c['memory'].append({'addr': INSTANCE, 'pointer': 'manager'} if present else {'addr': INSTANCE, 'bytes': q(0)})
    if not present:
        writes = [{'addr': INSTANCE, 'pointer': 'other_manager'}] if report_stores else []
        c['stubs'].append({'address': FATAL, 'argc': 4, 'argi': [0, 2, 3], 'argu32': [1], 'writes': writes})
    c['stubs'].append({'address': UPDATE, 'argc': 1})
    return spares(c, STEP_UPDATE_CALLEES)


def step_update_cases():
    return [step_update_case('present'),
            step_update_case('missing', present=False),
            step_update_case('missing_report_stores_one', present=False, report_stores=True)]


STEP_FINISH_CALLEES = [(HEAP_OWNING, 1), (MANAGER_DESTROY, 1), (FREE, 2), (FREE_OTHER, 2)]


def step_finish_case(cid, present=True, state=0, destroy_writes=(), switch_vtable=False, free_writes=()):
    c = step_case('step_finish', cid, state)
    b = c['buffers']
    b['heap'] = {'size': 0x10, 'bytes': '00' * 0x10}
    b['heap_vtable'] = {'size': 0x80, 'bytes': 'e4' * 0x80}
    b['other_heap_vtable'] = {'size': 0x80, 'bytes': 'e5' * 0x80}
    c['memory'] += [{'addr': 'buf:heap', 'pointer': 'heap_vtable'},
                    {'addr': 'buf:heap_vtable+0x70', 'guest': FREE},
                    {'addr': 'buf:other_heap_vtable+0x70', 'guest': FREE_OTHER}]
    c['memory'].append({'addr': INSTANCE, 'pointer': 'manager'} if present else {'addr': INSTANCE, 'bytes': q(0)})
    if present:
        writes = list(destroy_writes)
        if switch_vtable:
            writes.append({'addr': 'buf:heap', 'pointer': 'other_heap_vtable'})
        c['stubs'].append({'address': HEAP_OWNING, 'argc': 1, 'ret': 'buf:heap'})
        c['stubs'].append({'address': MANAGER_DESTROY, 'argc': 1, 'writes': writes})
        c['stubs'].append({'address': FREE_OTHER if switch_vtable else FREE, 'argc': 2, 'writes': list(free_writes)})
    return spares(c, STEP_FINISH_CALLEES)


def step_finish_cases():
    out = [step_finish_case(f'missing_state_{s & 0xffffffff:x}', present=False, state=s) for s in (0, 2, -1, 0x7fffffff)]
    out += [step_finish_case(f'present_state_{s & 0xffffffff:x}', state=s) for s in (0, -1)]
    out += [step_finish_case('destroy_rewrites_global', destroy_writes=[{'addr': INSTANCE, 'pointer': 'other_manager'}]),
            step_finish_case('destroy_writes_state', destroy_writes=[{'addr': 'buf:step+0x5c', 'bytes': i32(9)}]),
            step_finish_case('destroy_switches_heap_vtable', switch_vtable=True),
            step_finish_case('free_rewrites_global', free_writes=[{'addr': INSTANCE, 'pointer': 'other_manager'}])]
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ADDRESSES:
        print(__doc__, file=sys.stderr)
        return 2
    out = {'update': update_cases, 'step_update': step_update_cases, 'step_finish': step_finish_cases}[sys.argv[2]]()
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
