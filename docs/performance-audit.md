# Algorithmic performance audit

## Recon and baseline

Work stays on the supplied non-default branch `arena/10c4be3a-whisk3d-editor`.
Read README, Linux/Web/Symbian build instructions, CMakeLists.txt,
`docs/decisiones.md`, streaming/render notes, and the regression runner.
No top-level CONTRIBUTING or CI configuration was present. Submodules were
initialized at their pinned revisions; none was changed.

- Desktop: C++17, CMake; Linux build: `cmake -B platform/linux/build -DCMAKE_BUILD_TYPE=Release`
  then `cmake --build platform/linux/build -- -j8`.
- Baseline configure attempt: blocked (`cmake: command not found`). GL/SDL development
  headers are also absent. No editor binary exists.
- Baseline regression attempt: `bash tools/pruebas/correr_todas.sh` exits 1 because
  `platform/linux/build/whisk3d` is absent. These are environment limitations, not test failures.
- Existing standalone test: `c++ -std=c++03 -Imain -Ilibs/Whisk3DCore/thirdparty tools/pruebas/photo_texture_crop.cpp main/io/PhotoTexture.cpp -o /tmp/photo_texture_crop && /tmp/photo_texture_crop`
  passes unchanged.
- Full application build/regressions remain blocked after the change. Other platform
  SDKs are unavailable; no cross-platform execution is claimed.

## Project Profile

Execution: SDL event loop (`main/app/main.cpp`), event-driven rendering when idle,
continuous updates while animating/playing, desktop pacing near 60 Hz (~16.7 ms).
`LayoutInput.cpp` calls `W3dMeshesTickEditor` every frame/mode change; root changes
also call it. Reachable mesh work includes purging, resource assignment, pending
validation/publication, active/edit transitions and signature tracking. Rendering,
animation, physics, painting and background ray tracing are other repeated paths.
This is an interactive latency/memory-sensitive editor/runtime, not hard real-time.
Startup/import and save paths also matter, but are less frequent.

Constraints respected:

- Old hardware (N95: 332 MHz, 64–128 MB); Web uses fixed 128 MB linear memory.
  Existing editor tick allocates vectors; no no-allocation rule here. Added set is
  temporary O(U) memory, only when pending meshes exist; no retained cache.
- Symbian requires C++03 despite desktop C++17. Use existing `<set>`, no new dependencies.
- Registry/pending operations here are synchronous editor-thread work. `CanDefer`
  only reads the mesh resource and its user vector; no callbacks during the scan.
  Publication can reenter hooks/mutate registries: do not reuse the snapshot there.
- Stale mesh pointers must only be compared until verified live. Include project
  **and library** users, reject null even if a registry accidentally contains null.
- Preserve vector order, duplicates, publication order and undo index semantics.
  Set iteration order is never observable. No numeric operations, serialized layouts,
  public API/ABI, GPU operations or worker synchronization are changed.
- Scale: documentation cites ~315 objects as one real scene. Hundreds/thousands
  of edited meshes are plausible, not measured typical usage. Pending state survives
  across ticks for unshared resources and can grow as meshes are edited. 10K is a
  stress case, not an asserted typical N95 scene.

## Ranked hot paths / findings

| Rank | Location | Scale / frequency | Finding and disposition |
|---|---|---|---|
| 1 | `LayoutInput.cpp` → `ProjectMeshes.cpp:W3dMeshesTickEditor`, pending validation | P pending meshes, R resources, U total user entries; every editor tick while pending | **CONFIRMED**, changed: P calls to `UserLive` rescan both registries; repeated vector erase also shifts tails. Before O(P(R+U)+P²), after O((R+U) log(U+1)+P log(U+1)+P). |
| 2 | `WeightPaint.cpp:BrushApply`, `BrushApplyUV` | V vertices, S sparse weights; each brush dab, potentially thousands | **CONFIRMED**, not changed: repeated `WeightAssign`/`WeightUVAssign` scans/removals give O(VS) worst-case. Batching must preserve first duplicate, mismatched parallel vectors, append/removal order, per-stroke caps and undo. Broader rewrite merits full brush regression coverage unavailable here. |
| 3 | `main/render/render.cpp`, core rendering/animation/physics | faces/vertices/objects every active frame | **SPECULATIVE** additional opportunities; no profile of representative scenes. Many loops are necessary output work; avoid changing floating-point reduction order or backend draw order. No change. |
| 4 | `UVUnwrap.cpp:Chart`/side processing | corners per polygon/edges per side, per unwrap | **CONFIRMED** nested scans exist but typical low-poly faces/edge incidence are small. No demonstrated meaningful gain; skipped. |
| 5 | `ProjectMeshes.cpp:RegenerateUsers` exception membership | users × exceptions, publication | **CONFIRMED** linear membership but exceptions contain at most publisher and active edit mesh (`ExceptedOf`). Not quadratic at realistic scale; skipped. |

This is a bounded static audit, not a whole-program profile. No speculative finding
was modified; remaining reviewed candidates are negligible, unprofiled, or require
larger correctness work. No optimization was attempted then reverted.

## Change and preservation argument

Build `std::set<const Mesh*>` from the same two user registries that `UserLive`
searches, once per pending-validation pass. For each non-null pending pointer,
membership is therefore equivalent to `UserLive`. In this pass nothing mutates
registries: the only other operation, `CanDefer`, is read-only. Stable in-place
compaction produces exactly the original survivor sequence, including duplicates;
`shared` is collected in the same order. Resize finishes before the unchanged
publication loop. All later `UserLive` calls remain fresh, especially around hooks.
No stale pointer is dereferenced. C++03 `std::less` supplies set pointer ordering.

Only the validation/compaction stage has the improved bound: publication,
`RemovePending`, resource ensuring, and other parts of the editor tick are unchanged
and can still be super-linear. No whole-frame complexity/speedup is claimed.
Small P can pay more than the old early-exit search; a temporary tree can also cost
memory/cache locality on legacy devices. No hardware-specific speedup is claimed.

## Verification / measurements

`python3 tools/pruebas/pending_mesh_scan.py` extracts the **actual changed source
block**, compiles it with minimal Mesh/registry fixtures and compares against the
old loop. No graphics dependency or second hand-maintained optimized implementation.
2,000 deterministic varied fixtures plus scale fixtures pass: empty/singleton,
null/stale entries, duplicate pending entries, project/library users, uniquely owned
and shared resources. Both the pending vector and publication candidates must match
exactly. This isolates the stage; it does not test actual publication callbacks.
Compiler: GCC 12.2.0, `-std=c++03 -O2 -Wall -Wextra -Werror`, Debian 12 x86_64 sandbox.

Synthetic CPU-time measurements from that command (one resource/user per pending
mesh, all live and deferrable; 100 repetitions at 100/1K, 10 at 10K). Includes input
vector assignment in both versions, excludes publication/rendering:

| P = R = U | Old ms/pass | New ms/pass |
|---|---:|---:|
| 100 | 0.0055 | 0.0037 |
| 1,000 | 0.4273 | 0.0641 |
| 10,000 (stress) | 47.5916 | 0.9185 |

These are real isolated measurements, not editor FPS results; timings vary by host.
Complexity bounds above are **derived-only**. Full application/target validation is
not available, and memory overhead was not measured.

## Follow-ups

Profile real scenes (especially low pending counts on legacy devices) to assess
set allocation cost. Consider a threshold or a registry-owned live-pointer index
only with lifecycle/invalidation tests. Separately batch sparse brush updates with
full undo/duplicate/malformed-weight regressions. Measure publication and pending
removal before changing their reentrant behavior.
