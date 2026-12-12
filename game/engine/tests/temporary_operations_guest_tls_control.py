#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The wrong getter must return normally with an owned data mismatch for every consumer."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

EXPECTED = {
    "create": "(rebound ? state.second.heap : state.first.heap)==created",
    "destroy": "state.frees==1 && state.freed==&state.first_heap",
    "set_size": "state.first.size==(defaults ? expected_default_bytes : request_bytes+1)",
    "ensure": "state.first.heap==created && state.allocations==1",
    "ensure_copy": "state.first.heap==created && state.allocations==1",
    "allocator": "result==expected+sizeof(engine::linear_heap::Heap)",
    "mark": "result==(rebind ? reinterpret_cast<uintptr_t>(state.storage+sizeof(TemporaryHeap)) : bottom)",
    "rewind": "state.first_heap.region.bottom==mark",
    "allocate": "result==reinterpret_cast<void *>(bottom) && state.first_heap.region.bottom==bottom+allocation_bytes",
    "allocate_aligned": "result==reinterpret_cast<void *>(expected) && state.first_heap.region.bottom==expected+allocation_bytes",
    "allocate_top": "result==reinterpret_cast<void *>(expected)",
    "allocate_aligned_top": "result==reinterpret_cast<void *>(expected)",
    "free": "state.first_heap.region.top==top",
}


def positive(binary):
    """The executable checks completion against its own scenario table on both threads."""
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
    match = re.fullmatch(r"temporary operations guest TLS: ([1-9][0-9]*) scenarios; ([1-9][0-9]*) checks passed\n",
                         run.stdout)
    if run.returncode != 0 or run.stderr or not match:
        raise RuntimeError((run.args, run.returncode, run.stdout, run.stderr))
    return run.stdout


def negative(binary, case, thread, predicate):
    """Require the specific owned-data failure, even under python -O."""
    argv = [str(binary), "--case", case]
    if thread == "worker":
        argv.append("--worker")
    run = subprocess.run(argv, capture_output=True, text=True, timeout=15)
    expected = f"temporary_operations_owned_data_mismatch case={case} thread={thread} returned=1\n"
    match = re.fullmatch(r"temporary operations mismatch case=" + re.escape(case) +
                         r" line=[1-9][0-9]* check=(.+)\n", run.stderr)
    if (run.returncode != 1 or run.stdout != expected or not match or
            match[1].replace(" ", "") != predicate.replace(" ", "")):
        raise RuntimeError((argv, run.returncode, run.stdout, run.stderr))
    print(f"owned wrong-getter data: case={case} thread={thread} exit=1 assertion={match[1]}")


def main():
    """Run each compiled wrong-getter control between two identical positive runs."""
    correct, wrong = map(Path, sys.argv[1:])
    paths = (correct, wrong)
    before = [hashlib.sha256(p.read_bytes()).digest() for p in paths]
    baseline = positive(correct)
    for case, predicate in EXPECTED.items():
        for thread in ("main", "worker"):
            negative(wrong, case, thread, predicate)
    if positive(correct) != baseline:
        raise RuntimeError("The restored run did not match the baseline")
    if before != [hashlib.sha256(p.read_bytes()).digest() for p in paths]:
        raise RuntimeError("A test binary changed during the controls")
    print(baseline, end="")
    print(f"temporary operations compiled control: correct0; {len(EXPECTED)} consumers x main/worker wrong1; "
          "restored0; binaries unchanged")


if __name__ == "__main__":
    main()
