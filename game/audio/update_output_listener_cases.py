#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate synthetic FMOD group and channel lists for output listener updates."""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from harness import SANDBOX

UPDATE_LISTENER = "0x01134090"
UPDATE_CHANNEL = "0x01138e00"
FINISH_CHANNEL = "0x011359a0"

ROOT, LEFT, RIGHT, LEAF = (0x80, 0x180, 0x280, 0x380)
GROUPS = (ROOT, LEFT, RIGHT, LEAF)
SHAPES = {
    "null": {},
    "empty": {ROOT: ()},
    "one": {ROOT: (LEFT,)},
    "wide": {ROOT: (RIGHT, LEFT)},
    "deep": {ROOT: (LEFT,), LEFT: (RIGHT,), RIGHT: (LEAF,)},
    "mixed": {ROOT: (LEFT, RIGHT), LEFT: (LEAF,), RIGHT: ()},
}
CHANNEL_FLAGS = (0, 1, 2, 3, 0xfffffffd, 0xffffffff, 0x80000000, 0x80000002)


def pointer(offset):
    return f"buf:arena+0x{offset:x}"


def stored_pointer(offset):
    return struct.pack("<Q", 0 if offset is None else SANDBOX + offset)


def group_case(shape, count, state, store):
    """Populate groups, their sibling rings, and their independent channel rings."""
    arena = bytearray([0xa3]) * 0x2800

    def link(at, target):
        arena[at:at+8] = stored_pointer(target)

    groups = SHAPES[shape]
    for i, group in enumerate(GROUPS):
        child_head = 0x500 + i * 0x30
        link(group + 0x50, child_head if group in groups else None)
        children = groups.get(group, ())
        for node, successor in zip((child_head,) + children, children + (child_head,)):
            link(node + 8, successor + 8)
        head = group + 0x58
        nodes = [0x700 + 0xa0 * i + 0x20 * j for j in range(count)]
        for node, successor in zip([head] + nodes, nodes + [head]):
            link(node, successor)
        for j, node in enumerate(nodes):
            slot = i * 2 + j
            channel = 0x1000 + 0x200 * slot
            link(node + 0x10, channel)
            link(channel + 0x90, None)
            struct.pack_into("<I", arena, channel + 0x114, CHANNEL_FLAGS[slot])
    row = {"schema": 1, "address": UPDATE_LISTENER, "returns": "i32",
           "args": {"rdi": pointer(ROOT), "rsi": hex(state), "rdx": hex(store)},
           "buffers": {"arena": {"size": len(arena), "bytes": arena.hex()}}}
    return row, arena


def observe_channel(status):
    return {"address": UPDATE_CHANNEL, "argi": [0], "argu8": [1], "ret": hex(status)}


def traversal_case(shape, count, state, store, nested):
    row, _ = group_case(shape, count, state, store)
    row["id"] = f"{shape}-{count}-{state:x}-{store:x}-{int(nested)}"
    if not nested:
        groups = 1 + sum(len(children) for children in SHAPES[shape].values())
        row["stubs"] = [observe_channel(0xdeadbeef) for _ in range(max(1, count * groups))]
    return row


def live_case(action, state, store):
    """A channel update can change the next channel, sibling, or parent while the list is live."""
    row, arena = group_case("wide", 2, state, store)
    row["id"] = f"{action}-{state:x}-{store:x}"
    first = 0x840  # first channel link in the right group
    changes = {
        "advance-channel": (first, stored_pointer(RIGHT + 0x58), 5),
        "advance-group": (RIGHT + 8, stored_pointer(0x500 + 8), 4),
        "change-sentinel": (ROOT + 0x50, stored_pointer(LEFT), 4),
        "change-parent-list": (ROOT + 0x58, stored_pointer(ROOT + 0x58), 4),
        "change-flags": (0x1a00 + 0x114, struct.pack("<I", CHANNEL_FLAGS[5] ^ 2), 6),
        "replace-channel": (first + 0x20 + 0x10, stored_pointer(0x1c00), 6),
        "observe-store": (ROOT + 0xa0, bytes([0xbe]), 6),
    }
    at, data, count = changes[action]
    stubs = [observe_channel(0x100 + i) for i in range(count)]
    if action == "observe-store":
        # The channel object aliases the root so the callback can observe its state before overwriting it.
        arena[first + 0x10:first + 0x18] = stored_pointer(ROOT)
        row["buffers"]["arena"]["bytes"] = arena.hex()
        stubs[0]["argmem"] = [{"arg": 0, "offset": 0xa0, "size": 1}]
    stubs[0]["writes"] = [{"addr": pointer(at), "bytes": data.hex()}]
    row["stubs"] = stubs
    return row


def detach_group_case(state, store):
    """Clear the current child link and the owning list during the first channel callback."""
    row, _ = group_case("wide", 2, state, store)
    row["id"] = f"detach-group-{state:x}-{store:x}"
    row["stubs"] = [observe_channel(0xdeadbeef) for _ in range(4)]
    row["stubs"][0]["writes"] = [{"addr": pointer(at), "bytes": stored_pointer(None).hex()}
                                 for at in (RIGHT + 8, ROOT + 0x50)]
    return row


def nested_case(state, store, flags, child):
    """Run the original channel update and observe its final call after the flag and volume writes."""
    row, arena = group_case("one" if child else "null", 1, state, store)
    row["id"] = f"nested-{state:x}-{store:x}-{flags:x}-{int(child)}"
    channels = [0x1400, 0x1000] if child else [0x1000]
    for index, channel in enumerate(channels):
        struct.pack_into("<i", arena, channel + 0x88, 0)
        arena[channel + 0x90:channel + 0x98] = stored_pointer(0x700)
        struct.pack_into("<I", arena, channel + 0x114, flags ^ (2 * index))
        arena[channel + 0x138:channel + 0x140] = stored_pointer(ROOT)
        struct.pack_into("<f", arena, channel + 0x194, -1.0)
    arena[ROOT + 0x48:ROOT + 0x50] = stored_pointer(None)
    row["buffers"]["arena"]["bytes"] = arena.hex()
    row["stubs"] = [{"address": FINISH_CHANNEL, "argi": [0], "ret": hex(0x80000000 + i)}
                    for i in range(len(channels))]
    return row


def cases():
    for shape in SHAPES:
        for count in (0, 1, 2):
            for state, store in ((0, 1), (1, 0), (0x7f, 0x100), (0x103, 0x80), (0xffffffff, 0x101)):
                for nested in (False, True):
                    yield traversal_case(shape, count, state, store, nested)
    actions = ("advance-channel", "advance-group", "change-sentinel", "change-parent-list",
               "change-flags", "replace-channel", "observe-store")
    for action in actions:
        for state, store in ((0, 1), (3, 0xff), (0xff, 0x100), (0x7f, 0), (0x123, 1)):
            yield live_case(action, state, store)
    for action in ("advance-channel", "advance-group", "change-sentinel", "change-parent-list"):
        row = live_case(action, 3, 1)
        row["id"] = f"spare-{action}"
        # Extra observers record arguments if an incorrect traversal visits additional channels.
        row["stubs"].extend(observe_channel(0x700 + i) for i in range(6))
        yield row
    for state, store in ((0, 1), (3, 0xff), (0xff, 0x100), (0x7f, 0), (0x123, 1)):
        yield detach_group_case(state, store)
    for state, store in ((0, 1), (3, 1), (0, 0x100)):
        for flags in CHANNEL_FLAGS:
            for child in (True, False):
                yield nested_case(state, store, flags, child)


def main():
    """Write each synthetic fixture to the directory passed on the command line."""
    destination = Path(sys.argv[1])
    destination.mkdir(parents=True, exist_ok=True)
    for row in cases():
        (destination / (row["id"] + ".json")).write_text(json.dumps(row, indent=2) + "\n")


if __name__ == "__main__":
    main()
