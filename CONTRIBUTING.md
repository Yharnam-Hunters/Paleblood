# Contributing

Paleblood is a decompilation of Bloodborne with its own runtime: the game's code rewritten as readable C++, one verified function at a time.
<!-- status:start -->
The game doesn't run on Paleblood yet: 49647 of 127136 engine and game functions are verified (39.05%). On [our own runtime](runtime/) the executable's boot gets as far as the run's time limit, still running (no call stopped it), with 686 of 686 system imports implemented.
<!-- status:end -->

The goal is a complete source port: every function rewritten and proved, running on our own
runtime ([docs/OVERVIEW.md](docs/OVERVIEW.md#what-this-is)). It is open to everyone who wants to help. Reverse
engineering, C and C++, PS4 internals, the runtime's system libraries and writing up how a system
works all count, and the smallest correct pull request is
welcome.

## Getting started

1. Read the [README](README.md), [docs/OVERVIEW.md](docs/OVERVIEW.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how the
   port works, and [QUIRKS.md](QUIRKS.md) for the traps.
2. Choose a track. Decompilation work uses your own console and your own game copy; follow
   [docs/ONBOARDING.md](docs/ONBOARDING.md). Runtime system-call work needs no game files, dump,
   or captures.
3. Pick an issue labelled **good first issue**, a function in [issue #34](https://github.com/Yharnam-Hunters/Paleblood/issues/34),
   or a target from [NEXT.md](NEXT.md).

Questions go in [Discussions](https://github.com/Yharnam-Hunters/Paleblood/discussions) or in
the issue you are working on. How the systems work, the devlog and the progress dashboard are on
the [documentation site](https://yharnam-hunters.github.io/byrgenwerth-site/).

## Working by hand, with Codex, or with Claude Code

AI is optional. Everyone uses the same steps, tools and checks, whoever or whatever types the
code:

1. **Set up.** Clone your fork, run `tools/install_hooks.sh`, build
   (`cmake -S . -B build && cmake --build build -j`) and run the tests
   (`ctest --test-dir build` and `python3 -m unittest discover -s test -p 'test_*.py'`).
2. **Claim** the call in issue #34 (runtime) or with a claim issue (decompilation) before you
   start; one open claim per function.
3. **Branch per task**: `runtime/<function>` or one function or cluster per branch. Parallel
   tasks get their own `git worktree add`.
4. **Evidence first.** Runtime calls rest on public documentation, independent reverse
   engineering or observed behavior, clean room (above). A function's calling convention and
   arguments come from the disassembly. Synthetic fixtures and edge cases are useful, but only
   cases recorded in a genuine run count as recordings; say which you have.
5. **Verify differentially**: `tools/verify.py run` against the original ([docs/VERIFY.md](docs/VERIFY.md)).
   A green CI run is not verification.
6. **Report and open the PR**: paste the report the template asks for (`tools/session_report.py`
   for code, the concise runtime or documentation report otherwise).
7. **Disclose AI help** with a `Co-Authored-By` trailer on every commit it touched, naming the
   tool actually used (**AI-assisted work**, below). Credit stays with you: you answer for every
   line.

**Handing over.** Sessions don't share chat history, so a task moves between people and tools
through the repository. Before you stop, run
`tools/handoff.py write --tool manual|codex|claude --task "..." --next "..."` (add `--test`,
`--blocker`, `--ownership`, `--claim`, `--recordings` as they apply). It writes
`.handoff/HANDOFF.md`, which is git-ignored, from the branch's real state. The next session reads
it first and checks it with `tools/handoff.py check`. `tools/handoff.py show --markdown` prints it
for an issue or pull request; it refuses local paths, tokens and session links.

**By hand:** follow the steps above. **Codex:** keep a local `AGENTS.md` in your clone that says
"Follow CONTRIBUTING.md; start from `.handoff/HANDOFF.md` if it exists." **Claude Code:** keep a
local `CLAUDE.md` containing `@CONTRIBUTING.md` and the same line. Both files are git-ignored and
the pre-commit hook refuses them, so your own setup never lands in a commit.

## Runtime system calls (issue #34)

Runtime contributions are separate from decompilation. Read
[docs/runtime-syscalls.md](docs/runtime-syscalls.md) and review the evidence for the call before
implementing it. Claim one function or a tightly related group in issue #34 before starting, so
maintainers can avoid duplicate work. Use a branch named `runtime/<function>`; for a group, use
the lead function's name.

Implement the call in `runtime/syslib/<group>.c` and register it with `RT_SYSLIB`. Put its tests
in their own file, `test/syslib/<group>.c`, as `SYSLIB_TEST(name) { ... }` blocks
(`test/syslib_test.h`; `test/syslib/np_trophy.c` is an example), so parallel pull requests do not
edit the same lines; cases that already live in `test/test_syslib.c` may be updated there. To bring a
branch up to date, merge `origin/main` into it: the push gate checks only commits main does not
have. Unknown target behavior must stay explicit and fail
loudly; do not choose guessed return values just to advance `tools/boot.py`.

Runtime code is clean-room: use public API documentation, independent reverse engineering, and
observed behavior as facts. Independent reverse engineering includes the system libraries of your
own console's firmware (for example libkernel or libSceVideoOut): name each one by its SHA-256 in
the runtime report, take facts from it (shapes, checks, values, order), and write your own code.
Never copy its code, and never attach or link the files. Do not copy, adapt, or model
implementation code from another PS4 runtime or emulator. Keep one call or a
tightly related group in each PR. Runtime-only PRs need no proprietary game dump, captures, or
function-level `verify.py` results. CI compiles with GCC and Clang, runs the RT_SYSLIB test and
the rest of CTest, and retains the repository's policy checks. An advisory `combined` workflow
(not a required check, never run by the merge queue) also builds and tests your PR merged with up
to four other open PRs that are ready for review and change the same files or directories
(`tools/combined_check.py --overlap --max-pairs 4`), so two PRs that pass alone but break together
are usually found before either is queued; the merge queue still tests the real combination. A new
push cancels the previous `combined` run, and draft PRs are checked when marked ready. CI selects the concise runtime
report from changed files, not a manually applied label. Include sources, confirmed behavior,
unresolved questions, tests, and the clean-room basis in that report.

[CodeRabbit](https://www.coderabbit.ai) also comments on pull requests (settings in
`.coderabbit.yaml`). It is advisory only: it never approves, it is not a required check, and it
does not count as the independent review a function needs before it is marked `verified`.
Answer or resolve its comments as you would a human reviewer's; mention `@coderabbitai` in a
comment to ask it something.

After the PR merges, a maintainer runs `tools/boot.py` locally and posts the result on the PR.
This boot check is not required from an outside contributor and does not require sharing game
files or captures.

## Decompilation workflow

1. **Claim it.** Find or open an issue and comment before you start (the **Claim function or
   cluster** template); one open claim per function, so nobody works twice.
2. **Fork** the repository on GitHub and clone your fork. Run `tools/install_hooks.sh` (the
   hooks refuse game data and other mistakes before they reach a commit).
3. **Branch** from current `main`: one function or one tightly coupled cluster per branch.
4. **Replace and verify** as in [docs/VERIFY.md](docs/VERIFY.md): readable code
   ([STYLE.md](STYLE.md)), `tools/verify.py` on the recorded cases in the capture library and on
   edge cases, and deliberately wrong versions that fail; then the independent review.
5. **Open a pull request** from your fork's branch to `main`, with the session report (below).
   Keep it small enough to review in one sitting.
6. **CI and review** both have to pass. The first time you contribute, a maintainer approves
   CI to run on your pull request. Resolve conflicts yourself; rebasing and force-pushing your
   own branch is fine.
7. A maintainer merges.

### What is in scope: the game's own code, not licensed middleware

The goal is the game's own code: FromSoftware's engine and game systems, all of it. The
executable also contains code from other companies' licensed libraries, and that code stays
original machine code: Paleblood does not replace it, and pull requests or claims for it are
closed. Publishing a GPL rewrite of a licensed SDK is a legal risk for the project and for you,
and those libraries are replaced, if ever, at their API boundary, not function by function.

- **Out of scope (proprietary middleware):** Havok (physics, animation, Havok Script), Scaleform
  (menus and HUD), FMOD (audio), YEBIS (post-processing), and Sony's SDK libraries (libc,
  libc++, the GNM/GNMX helpers and other `sce` code compiled into the game).
- **In scope:** the game's own classes that use those libraries, such as the boot steps that
  start Scaleform or the code that plays a sound through FMOD. Their callers and wrappers are
  engine code.
- **Open-source libraries** (zlib, libpng, Ogg/Vorbis, libjpeg and the like) are matched as
  whole blocks from their credited upstream source, not rewritten function by function.

`symbols/source_files.csv` tags each address range with its library
([docs/FUNCTION_CATALOG.md](docs/FUNCTION_CATALOG.md)); check the tag before you claim a
function. Some ranges are tagged by extent, with medium confidence: if you think a function
inside one is the game's own code, say so in the claim with the evidence.

Systems that lack documentation get a **Document a system** issue first: its page in
[`docs/systems/`](docs/systems/) is the map for everyone else.

### Your fork is public

Forks of a public repository are public. Everything you push there, including branches you
never open a pull request for, is visible to anyone: never push game files, dumps, decompiler
projects or raw decompiler output, not even temporarily. Keep your dump, your Ghidra project,
drafts and captures outside the repository. The tools read your dump from `../data` (next to your
clone, `$BB_DATA_ROOT`) and never write there: drafts go to `$BB_DRAFTS` (default
`~/.cache/paleblood/drafts`) and the Ghidra project lives at `$BB_GHIDRA_PROJECT` (default
`~/.local/share/paleblood/ghidra/run1-classes`), because Ghidra writes lock files into a project
it opens.

## Pull request contents

Runtime-only PRs with runtime implementation or RT_SYSLIB tests use the concise runtime report
in the PR template. Documentation-only PRs use the concise documentation report. CI chooses the
path from changed files, not a label; unknown code paths use the full **session report**.
Decompilation and mixed-track PRs run the full report path even when they also change runtime
files. Run `tools/session_report.py` on your branch (attach `verify.py` results with `--verify`
and the case directories with `--captures`) and paste its output into the PR. CI checks that
every function replacement in the report has matching, non-empty, passing verification evidence,
and that the report includes each replacement status change found in `symbols/functions.csv`.
Cases quarantined with a reason ([docs/VERIFY.md](docs/VERIFY.md)) stay in the report's table as
quarantined: attach the summary of the `verify.py run --record` run, whose counts CI compares
with `symbols/verification.csv`.

Every pull request that replaces game code contains, in the description:

- the `tools/verify.py run` output for each function, on cases recorded in a real run and on
  edge cases ([docs/VERIFY.md](docs/VERIFY.md)),
- the deliberately wrong versions you tried and how each failed (the mutation test),
- the `symbols/functions.csv` and `game/hooks.csv` rows for the change.

A function's status in `symbols/functions.csv` goes through three levels:

| Status | Means |
|---|---|
| `replaced` | it is in the hook registry and builds |
| `edge-verified` | `verify.py` passes on its edge-case generator's cases, against the original, recorded as a current `edge` row (`verify.py run --record edge`) |
| `verified` | it also passes on inputs recorded in the game (the capture library), and the independent review approved it |

`edge-verified` is for functions whose code the game doesn't reach where you can record (a
Chalice Dungeon state, say, without a save that gets there). You don't upgrade it by hand:
`tools/promote.py` (run by `tools/end_session.sh`) re-runs every `edge-verified` function once
recordings for it exist in your capture library, and marks it `verified` only if every recorded
and edge case passes. A failure leaves it where it was and is reported. The runtime records those
inputs itself: `tools/capture_loop.py` boots every scene it reaches with recording on, then runs
`tools/promote.py` and lists the functions that pass and await their independent review
([docs/VERIFY.md](docs/VERIFY.md), "Recording in the game").

`tools/validate_functions.py` refuses `edge-verified` (and `verified`) for a function without a
current, passing `edge` row without an option in `symbols/verification.csv`: run its edge cases
with `tools/verify.py run --record edge` in the pull request that sets the status, and again in
any pull request that changes its source or a header it includes.

### Generated progress and merging main

Several pull requests land in the merge queue at once, so a pull request must not rewrite text
that every other one rewrites too:

- **Generated progress.** Leave the generated blocks (the progress block in `STATUS.md`, the status
  block in this file and the target block in `docs/OVERVIEW.md`) as main has them. (The README's
  progress map and badges, and the progress page `progress.html` with its `progress.json`, are not
  committed at all: `.github/workflows/progress-map.yml` builds them with `tools/progress_map.py`
  and `tools/progress_page.py` from `symbols/` on every push to main and publishes them on GitHub
  Pages, so they are never stale. The speed history chart `speed.svg` is built the same way by
  `tools/speed_history.py` from `docs/speed_history.csv`: a speed pull request adds one row, the
  "after" side of its own A/B on frames 1350-2900, copied from its description.) Main is regenerated by one pull request on the branch
  `auto/regenerate-progress`: after a merge, run `tools/progress_pr.py`, which opens or updates it
  and queues it (`.github/workflows/progress.yml` fails while main is behind). CI, the hooks and
  the push gate refuse generated text that a branch changes by hand or leaves stale
  (`tools/progress.py --check-touched`).
- **Shared tables.** Keep `symbols/functions.csv`, `game/hooks.csv` and
  `symbols/matching.csv` in address order, `symbols/reviews.csv` in address and date order, and
  `symbols/verification.csv` in the order `tools/verify.py run --record` writes, one row per line
  (`tools/validate_functions.py` checks the order). Git merges rows added or changed in different
  places; only rows next to each other conflict.
- **Bringing a branch up to date.** Run `tools/remerge.py` (add `--push` to push and
  `--pr N` to re-queue): it merges `origin/main`, restores main's generated text, resolves conflicts
  in the keyed tables row by row (a row only one side changed takes that side; a row both changed
  differently stops for you, except dated test records, where the newer one wins), rebuilds and
  validates before it commits. Anything else that conflicts is left for you to resolve.

### Refactoring while pull requests are open

Cleanups (recovering a shared helper, merging duplicate structs, naming raw offsets, splitting a
big file) keep behaviour unchanged, but a cleanup that rewrites files other pull requests are
changing makes them conflict. Before one, run `tools/refactor_map.py`: it lists, for every source
file under `game/` and `runtime/`, the open pull requests touching it and the functions and
verification rows it holds, and ranks the **quiet** subsystems (no open pull request touches them)
by what a simple scan finds there: structs with identical members in different files or one name
defined in several files, raw offset access, `unknown_` padding, and repeated runs of code lines.
`--files` lists every file, `--json` prints the whole map, `--prs FILE` reads the pull requests
from a saved `gh pr list --json number,title,author,files` instead of asking GitHub. The scan is a
lead, not a finding: read the code first. Work in a quiet subsystem, keep each pull request to one
theme, re-record the verification rows that go stale, and leave busy subsystems until their pull
requests merge.

### Definition of done

A function goes to `main` only when it is **verified and readable**:

- **Readable** means it follows [STYLE.md](STYLE.md): named calls and globals instead of
  addresses, structs with named fields instead of offsets, named constants, vector code only in
  `game/engine/`, no recording code. `tools/check_readable.py` checks the mechanical part in the
  pre-commit hook and in CI, including byte-pointer arithmetic that hides an offset and a game
  address declared by more than one `RT_GLOBAL` / `RT_ORIGINAL`. A literal transcription of the disassembly is a fine way to start,
  on your work branch; it never goes to `main`. Files written before this rule are listed in
  `tools/readable_allowlist.txt`; that list may only shrink, and CI fails if it grows.
- **Reviewed:** before a function becomes `verified`, an independent reviewer (not the author:
  another contributor, or, for AI-assisted work, a separate review session that did not write
  the code) checks the verification and the readability against STYLE.md, and approves. The
  approval is a row in `symbols/reviews.csv` (address, name, date, reviewer, verdict, notes);
  `tools/validate_functions.py` refuses a `verified` function without one, and
  `tools/promote.py` won't promote without one.
- **No unexplained failures:** every run of a function's cases is recorded with
  `tools/verify.py run --record` in `symbols/verification.csv` (counts only). A `verified`
  function needs current recorded and edge results (for the code as it is now), and no failing
  case anywhere, under any option, unless the case is in `symbols/quarantine.csv` with the
  reason it can't be used (docs/VERIFY.md, "Recorded results and quarantine").
  `tools/validate_functions.py` checks it in CI.

### Matching (optional)

For small C-style functions, `tools/match.py` adds a stronger kind of evidence. It compiles C
source with upstream clang 3.4.2 and the PS4 SDK's documented flags, then compares the result
byte for byte with the original in your own dump ([docs/MATCHING.md](docs/MATCHING.md)). The
result goes in `symbols/matching.csv`. Matching is optional and local only, like `verify.py`.
Sony's own compiler is never used.

A byte-exact match, whose calls and data references were also checked to reach the same places
as the original's (`targets_checked=yes`), can stand in for the recorded cases that `verified`
needs. The edge results and the independent review are still required. Write matching C from your own understanding of
the function, never from decompiler output, and don't chase matching for large C++ engine
functions. Function family members, which cannot be recorded, use the same rule through
`tools/match.py family` ([docs/MATCHING.md](docs/MATCHING.md), "Families").

Investigation notes and logs go in the pull request, not in the repository. Game screenshots and
clips do not belong in the Paleblood code repository, issues, pull requests, or Discussions (see
Rules for what is allowed).

## Speed and optimization work

Paleblood now boots into the game and draws it, and the frame rate is the next thing to improve.
Over Iosefka's Clinic route the merged work of the last weeks took the average from about 10.7 to
about 15.5 fps, and the run is GPU-bound (about 60 ms of GPU time per frame), so there is room.
Speed is more than the average: CPU work on the renderer thread (command recording, collecting the
write-watch) sets the stutter, a boot uses about 7.5 of 8 GB of video memory and running out has
stopped long sessions, and load and launch time (the translation cache, compiling shaders at
launch) is the first thing a player waits for. A change that raises the 1% low or lowers the
worst-frame time counts as much as one that raises the average.

Optimization targets the runtime and the renderer, our own code. A decompiled game function must
keep behaving exactly like the original ([docs/VERIFY.md](docs/VERIFY.md)); making one "faster"
means a faster runtime around it, never changing what it does.

**Measure honestly** ([docs/RENDERER.md](docs/RENDERER.md#measuring-frame-rate)):

- Compare two builds with `tools/ab_bench.py run`, which measures both over the same frames of
  the same save and input script. Keep the machine quiet; the tool leaves out runs that met other
  work.
- Run at least two rounds and report each build's noise floor; a difference counts only when it
  is larger than both. Run three rounds before you claim a win.
- Compare images with main: the same frames must look the same.
- A change to memory use needs a 10-minute session, not a short run, because pressure builds
  with the area and the time.

**A speed PR contains** before and after average fps, 1% low, worst frame, the noise floor, the
rounds and frame range, and your hardware (GPU, driver, CPU), plus the image comparison. For load
or memory changes give the launch time or peak VRAM the same way. Say what you tried that did not
help; a measured "no gain" is useful and goes in [docs/RENDERER.md](docs/RENDERER.md).

**Game copy.** Boots and measurements need your own legally obtained copy of the game. Offline
work does not: `tools/spirv_stats.py` ranks what the shader translator emits, and unit tests
cover the executor and the caches.

**Coordinate** in [issue #1332](https://github.com/Yharnam-Hunters/Paleblood/issues/1332): comment on the item you take so two people do not do the same one.

## Your own copy (decompilation work)

Decompilation work starts from your own console and your own copy of the game: you dump
Bloodborne and its 1.09 update from your own PS4, and every tool in this repository works only
on that dump, on your machine. The project does not provide or point to game files, pkgs,
firmware, keys or decryption tools.

- **Requests for game files, or links to them, are removed**, wherever they are posted: issues,
  pull requests, Discussions, commits, comments. That includes pkgs, dumps, extracted files,
  firmware and keys, and asking someone to "send" or "share" them. Repeated or deliberate
  requests or links may lead to a ban from the organization.
- Never attach anything from your dump to an issue, a pull request or a Discussion.

## Rules

- **Never commit** game binaries (ELF, SELF, PRX, PKG), assets, extracted data,
  decompiler projects or raw decompiler dumps. The hook and CI reject them. If you are unsure,
  do not commit it.
- **No game screenshots, clips or extracted images in the Paleblood code repository**, its issues,
  pull requests or Discussions. The hook and CI refuse image and video files (by extension and by
  contents). The only images allowed here are under `docs/assets/` and listed in
  `docs/assets/ALLOWLIST` with the command that produced them, and they are our own work:
  recordings of our tools' output, and frames drawn by Paleblood's own renderer, at full
  resolution, added by the maintainer with attribution (such as the README's Iosefka's Clinic frame).
  Every file is capped at 2 MiB; an allowlisted image may be up to 8 MiB, so a frame is posted
  whole, never downscaled.
  Contributors do not add game frames themselves; propose one in an issue instead. This repository rule does not
  decide whether a contextual image may appear on the public documentation site: each proposed
  site asset requires its own documented source, rights basis, editorial purpose and maintainer
  review under that site's media policy. Attribution or educational intent alone does not grant
  permission.
- Write source, not a transcription. Readable names and structure; behavior has
  to match, bytes do not.
- Do not leave `FUN_`, `DAT_`, `undefined8` or `local_` names from the
  decompiler in committed code.
- `runtime/` is generic and holds nothing about this game. `game/<system>/`
  holds the game's code. `tools/check_agnostic.py` enforces it.
- Unknown behavior fails loudly with the address. No silent fallbacks.
- Numbers in docs are generated by `tools/progress.py`. Never type a count or
  percentage by hand.
- Run the hooks: `tools/install_hooks.sh`.

## Naming

- Systems are the directories under `game/` (`frame_timing`, `event`, `kernel`, `camera`,
  `input`, `render`, `loading`, `audio`). A new system is a new directory and a
  **Document a system** issue.
- `symbols/functions.csv` name: lowercase snake_case starting with the system,
  for example `frame_timing_update_delta`.
- Replacement: `bb_` plus the name, `extern "C"`, for example `bb_frame_timing_update_delta`.
- Files: `game/<system>/<topic>.cpp` (C++20; plain C in `.c` is fine too), snake_case.
- A function must be at least 14 bytes to be hooked (the jump), checked by the validator. Tiny
  functions repeated many times are replaced as function families instead, hooked across their
  padding ([docs/FAMILIES.md](docs/FAMILIES.md)).
- Addresses: `0x` and 8 lowercase hex digits, ascending in every CSV. They are PS4
  virtual addresses, **Ghidra image base `0x400000`**: the ELF `p_vaddr` plus `0x400000`, the
  same as the community patch files. Import the eboot with that base. Raw ELF virtual addresses
  are these minus `0x400000` (QUIRKS.md, "Address conventions").
- `notes` in `functions.csv`: one line, 200 characters at most.

## Drafts

Replacements may start from a draft: the decompiler's output for the function, written by
`tools/draft.sh` from your own Ghidra project into a directory outside the repository. A draft
is a starting point, never a commit to `main`: what gets merged is the replacement after it is
renamed and restructured into readable code ([STYLE.md](STYLE.md); names from `functions.csv`,
no `FUN_`/`DAT_`/`local_` names, no decompiler artefacts) and verified like any other. The decompiler is often wrong about
types, signedness and calling conventions, so the disassembly decides, not the draft. Ghidra
also leaves out of a function the bytes after a call it treats as not returning (the engine's
error report, for one, returns), so a draft marks each such span with `; GAP:` and decodes it:
the original runs that code.

## Commits

`system: what changed`, imperative, with `Refs #N` or `Closes #N` at the end.

## License

The project is GPL-2.0-or-later. By contributing you license your work under the same terms.
New source files start with `SPDX-License-Identifier: GPL-2.0-or-later`.

## Conduct

Be kind and assume good faith. Review the code, not the person. Credit others' findings. No game
piracy, no requests for or links to game files (see **Your own copy**), no harassment: those get
removed and may lead to a ban. Report problems to the
maintainer in an issue or privately.

## AI-assisted work

Allowed if disclosed and verified. Every AI-assisted commit must keep a
`Co-Authored-By` trailer naming the tool actually used. For Codex, use
`Co-Authored-By: Codex <noreply@openai.com>`. A pull request note does not replace the trailer.
Do not rewrite existing commits to add or change disclosure. AI-assisted decompilation is
verified like any other: `verify.py` output and the independent review are mandatory, and the
author answers for every line.
