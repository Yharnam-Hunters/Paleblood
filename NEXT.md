# Next targets

The work queue, one line per target, in order within each track. Move a target to "Done" with
its pull request or commit when it is finished. Decisions and blockers go to STATUS.md instead of
being worked around. The tracks run in parallel; claim a target in its issue before starting
(CONTRIBUTING.md).

## Where things stand (17 November 2026, main at `54f245e4`)

- **Runtime.** Every system import the executable uses is implemented (686 of 686, 219 of them by
  the game's own bundled modules). The recorded boot (`tools/boot.py`, `symbols/boot.json`, 30 s,
  no display) reaches the first flip and no call stops it. A new game goes through character
  creation with the renderer on: the Contract screen with the hunter in its preview, the name
  typed in, and the finalise dialog (`game/routes/new_game.route`, which saves the new hunter;
  frames from 10 and 11 November). Longer local boots from a save at the
  clinic's start, driven by a scripted controller (`tools/boot.py --input-script`), play the
  clinic's first encounter: the beast attacks, the hunter dies, the loading screen, and the hunter
  wakes in the Hunter's Dream (STATUS.md, "Recent results").
- **Renderer.** Engine draw hooks plus a clean-room GCN shader translator: Vulkan (SPIR-V) on
  Linux, Metal (MSL) on macOS ([docs/RENDERER.md](docs/RENDERER.md),
  [docs/macos-metal.md](docs/macos-metal.md)).
- **Decompilation.** Counts are in the generated block of STATUS.md. Most replaced functions come
  in function families ([docs/FAMILIES.md](docs/FAMILIES.md)); a function is `edge-verified` when
  its edge cases pass and `verified` when cases recorded in the game pass too and an independent
  review approved it ([docs/VERIFY.md](docs/VERIFY.md)). Byte-exact matches against the original
  compiler are recorded in `symbols/matching.csv` ([docs/MATCHING.md](docs/MATCHING.md)).

## Runtime track

1. **Speed in the clinic.** Frame rate and frame pacing with the renderer on: CPU time per draw,
   waits on GPU submission, the shader pipeline cache. Measure before and after with
   `tools/frame_stats.py` and `tools/ab_bench.py`; work in `runtime/renderer/`.
2. **The intermittent stops** listed in STATUS.md, "Known issues": find each one's cause from a
   repeatable run and fix it, or record why it cannot be fixed yet.
3. **Renderer coverage, pass by pass.** Each new scene (menus, character creation, each area) is
   compared pass by pass against reference captures of the same scene before features are added
   for it (docs/RENDERER.md).
4. **Keep the boot record current.** After runtime changes merge, re-run `tools/boot.py` and commit
   `symbols/boot.json` (the milestone only changes when someone records it).
5. **Open runtime questions** (STATUS.md): the main thread's CPU affinity mask on a PS4, and the
   module-loading error values.

System calls that are still stand-ins or answer only the observed cases are tracked in issue #34
and in the issues labelled `runtime` ([docs/runtime-syscalls.md](docs/runtime-syscalls.md)).

## Decompilation track

1. **Promote edge-verified functions to verified.** Run the capture recorder through every scene
   the runtime reaches (`tools/capture_loop.py`, `tools/capture_status.py`), then
   `tools/promote.py`; each promoted function gets an independent review row in
   `symbols/reviews.csv`, and the promotions ship as `verify ...` batch pull requests. A recorded
   case that fails is a bug to fix (or, when it cannot be fixed, a reasoned row in
   `symbols/quarantine.csv`).
2. **Function families.** Many tiny identical functions share one replacement each
   ([docs/FAMILIES.md](docs/FAMILIES.md), `tools/family_scan.py`); claim a family before starting.
3. **Recordings for the large edge-verified functions** that a short clinic run does not reach:
   the nine fixed-step state methods and the SprjDungeonGateIns methods (they need a save that
   reaches the Chalice Dungeons); `0x0183ac60` and `0x02713870` (see Done) pass their edge cases
   stock and with each frame-rate option, and still need cases recorded in the game (the follow
   camera has none yet).
4. **Matching.** Small leaf functions rebuilt byte for byte with the original compiler
   ([docs/MATCHING.md](docs/MATCHING.md)); a byte-exact row must stay byte-exact when its source
   changes.
5. **Code review and refactoring.** As related functions accumulate, recover the helpers and
   accessors several functions open-code, merge duplicated struct definitions into the system's
   header, and name raw offsets; behaviour stays the same (every touched function's recorded and
   edge sets re-run with `--record`, a fresh review for verified ones). This runs on a schedule:
   once a week, one themed refactor pull request in the top quiet subsystem from
   `tools/refactor_map.py` (or none, when the scan finds nothing worth one); once a month, a review
   across subsystems of the shared headers and helpers. Subsystems with open pull requests wait for
   the next pass (CONTRIBUTING.md, "Refactoring while pull requests are open").

## Done

- `0x0183ac60` camera_update_follow (20 KB, the follow camera's per-frame update; from #112 by
  @evill33t) and `0x02713870` render_update_model_wind (11.6 KB, the model wind update): replaced and
  edge-verified (2026-11-10), the last two frame-rate patched functions that run in the clinic.
- The readability burn-down: `tools/readable_allowlist.txt` is empty, every file under `game/`
  passes `tools/check_readable.py`.
- The Chalice Dungeon gate state's online methods (#186, #188, #192, #194, #196, #198, #199), all
  edge-verified stock and against "60 FPS++" with an independent review each: the owner check
  `0x01ea5280`, entry check `0x01ea4a10`, ritual handle and slot resets `0x01ea5670`/`0x01ea5850`,
  readiness check `0x01ea5c90` with the pass-on twins `0x01ea5e20`/`0x01ea6080`, handle creation
  `0x01ea47a0` and level creation `0x01ea4cb0` (event flags 6228..6287). Shared on the way: the
  engine's reference counting (`game/engine/ref_object.h`, #185) and the event-flag store
  (`game/event/flag_store.h`, #199). Drafts now decode the code Ghidra drops after the fatal error
  call (`; GAP:`, #189).
- `0x01ec3ef0`: a state method on the Chalice Dungeon gate behind a slot: leaves ritual and dungeon
  modes (request 7) and the error mode (request 10) around the owner check `0x01ea5280`, true when
  it says yes in the server dungeon mode: edge-verified (stock and against "60 FPS++").
- Runtime, 2026-10-30/31 (#143-#180): direct and flexible memory with protection and virtual
  queries; semaphores, condition variables (recursive waits), thread creation, priorities,
  attributes and signal masks; thread handles below 2^40; the time of day, FreeBSD clocks and
  process time; the console's start-up services (user, common dialog, language, app content,
  content restriction); the network, SSL and HTTP libraries' offline start-up; audio (AJM start,
  output ports, volume, real-time pacing, port state); /app0 and read-only file access; kernel
  event queues; video out ports, buffers and hsync flips; the first GNM calls (tessellation
  factor ring, compute queues). Generic input capture landed in #133-#135.

- `0x01f03210`, `0x01f03680`, `0x0200f970`, `0x020118f0`: state methods that find the current
  Chalice Dungeon gate through SprjHolygrail (event flags 9020..9026 pick it), advance it while
  busy and report on its mode: edge-verified (stock and against "60 FPS++").
- `0x01eb5390`, `0x01eb5490`, `0x01eb9020`, `0x01ebb090`, `0x01ebf060`: SprjDungeonGateIns
  STEP_Init_forChannelLoad, STEP_ModeSwitch and the handlers of events 0, 1000 and 3000:
  edge-verified (stock and against "60 FPS++"); waiting for a save that reaches the Chalice Dungeons.
- Runtime: libkernel `sceKernelGetProcParam`, `_sceKernelRtldSetApplicationHeapAPI`, the mutex and mutex attribute functions (SCE and POSIX names), `scePthreadSelf` and thread attributes (init, destroy, get).
- Runtime: the game's own libc and libSceFios2 modules are mapped as guest code (`game/modules.csv`) and the executable's imports they export are bound to them; their functions are tracked in `symbols/module_functions.csv`, replaceable later like game functions.
- Runtime: our own loader (`runtime/loader.c`) and boot harness (`runtime/boot.c`, `tools/boot.py`); the verification harness maps the executable with the loader.
- Runtime: module loading at run time (libSceSysmodule `sceSysmoduleLoadModule`,
  `sceSysmoduleIsLoaded`, `sceSysmoduleUnloadModule`): a module `game/modules.csv` lists with action
  `stub`, now with its system module id, is reported loaded without being mapped; any other module,
  a second load and the "not loaded" answers stop by name.

- `0x0138a370` frame_timing_task_dispatch_0138a370: verified (the task dispatcher; 51 recorded frames with 76 registered tasks each). With it the task manager's frame is done: `0x024512a0`, `0x01388c60`, `0x01388c70`, `0x0143e490`, `0x014400a0`, `0x0143f9f0`.
- `0x0143e490` frame_timing_task_flush_queue_0143e490 and `0x014400a0` frame_timing_task_workers_step_014400a0: verified (200 and 53 recorded calls; the list re-read after each task cannot be made observable with stubs).
- `0x024512a0` frame_timing_task_frame_024512a0 and `0x01388c70` frame_timing_task_run_01388c70: verified (51 recorded calls each; the singleton re-read after the fatal error cannot be told apart in the harness, whose stubs cannot set a global).
- `0x01388c60` frame_timing_task_run_all_01388c60 and `0x0143f9f0` frame_timing_task_set_frame_value_0143f9f0: verified (task manager's frame; 51 recorded calls each).
- `0x0111a7f0` frame_timing_get_monotonic_ms: verified (1a7c39e).
- `0x02434770` frame_timing_pace_frame: faithful replacement verified; `BB_TARGET_FPS` and `BB_LIMITER_WAIT` options.
- `0x02418d20` frame_timing_frame_step: verified (first function with virtual calls).
- `0x02434520` frame_timing_flipper_init: verified.
- `0x013d3520` frame_timing_task_013d3520: verified (stock and against Uncap FPS++).
- `0x01c0c2b0` physics_instance_construct_01c0c2b0: verified (physics instance constructor; stock and 30/60/Uncap FPS++, 19 constructions recorded while the clinic loads; the motion rescale, listeners and root update run only outside the physics manager's special modes and are covered by edge cases).
- `0x0222bc10` ai_hk_frame_update_0222bc10: verified (Havok AI manager; stock and 30/60/Uncap FPS++, 51 recorded frames; the debug display, axis frames, boxes and the manager-wide draw do not run in the clinic and are covered by edge cases).
- `0x01cbdb20` character_frame_update_01cbdb20: verified (stock and 30/60/Uncap FPS++, 57 recorded calls; the name-string block does not run in the clinic and is covered by edge cases).
- `0x025b2fb0` render_swap_chain_present: verified (GXSwapChainCtrl; stock and 30/60/Uncap FPS++, 51 recorded frames; in the clinic it presents with interval 1 without waiting).
- `0x00fbc3e0` render_yebis_get_recursive_sample_parameters: verified (YEBIS middleware; stock and 30/60/Uncap FPS++, 54 recorded calls).
- `0x02377bd0` render_frame_update_02377bd0: verified (stock and 30/60/Uncap FPS++, 51 recorded frames).
- `0x01972900` input_pad_step_01972900: verified (stock and 30/60/Uncap FPS++; its advance branch was idle in the clinic, covered by edge cases).
- `0x016efd00` event_emk_add: verified (stock and 60 FPS++; 50 calls recorded in gameplay).
- `0x02483e80` kernel_condition_wait: verified; all waits in gameplay are untimed, so the FPS
  patches' `ret` on the timed path never runs.
- `BB_TARGET_FPS` in the limiter, frame step and flipper constructor checked against the
  community patches (`verify.py run --patch`).
- `0x004632d0` (was frame_timing_get_time_us): dead in the stock game, used by the FPS patches as a
  code cave; hook and replacement removed, back to `original` with a note.
