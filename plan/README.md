# AntiDupl local build — research results and implementation plan

Research and designs for the fork `Ikkoru/AntiDupl` of `ermig1979/AntiDupl`, forked at `e06d082` (v2.3.13). The checklist is in [`../tasks.md`](../tasks.md); this folder holds the evidence and the designs. The bug analyses in 01 and 03 describe v2.3.13: their "today", "current" and line links are that version's, and upstream has merged most of the fixes since (status per task in tasks.md and, once finished, [`../tasks-done.md`](../tasks-done.md)).

## The user's setup (from `options.xml` / `default.xml`)

*Table of horizontal pairs*, algorithm **SSIM**, threshold **1 %**, sorted by **Difference ascending**, reduced image size 128, *use database of image* on, *use libjpeg-turbo* on in the copied profile (the live profile has it off and its image DB emptied — workaround 1 below), compare inside one search path, 3 artist folders per scan. Hot keys: NumPad1/NumPad2 delete first/second, NumPad5 mistake, Ctrl+D external diff ("QS Compare" script). Goal: delete the worse-compressed copy, keep similar-but-distinct images.

## The user's workflow

The steps the user takes a folder through, in their order (the user's description, 2026-12-16). Each later step asks more attention of them than the one before. A feature or a piece of research is worth what it does for one of these steps.

| Step | What the user does | With what today |
|---|---|---|
| 1 | Files with the same bytes: delete or hard-link | dupeGuru |
| 2 | Files with the same pixels: delete or hard-link | the pairs shown as `0.00` |
| 3 | The same picture at a really lower quality or resolution: delete the worse one. Where neither is better all round, keep both and link them (with the user's link-tracking tool), or delete what is not worth keeping for another reason | Perceptual at 12, then 15; the Quality column, the Restore column (what a JPEG is worth once restored, [08](08-lower-quality.md#the-estimate-in-the-program-the-restore-column-s6)), the scale marks, the hint for the worse copy |
| 4 | A crop identical to a part of the full picture: delete | Aligned perceptual |
| 5 | A crop that is a lower-quality part of the full picture: delete | Aligned perceptual |
| 6 | Variants close enough to pass for copies: find them, link them to each other (in time through the link-tracking tool), and delete those not worth keeping | the marks: `!` (T78), and the picture the same but for a part, or sharing tiles (T56); the list's switch to the marked pairs (T85) |
| Extra | Every variant of a picture, however different: the same three things. Easier than the other steps, since nothing here looks like a copy, but last: it need not take any picture out of the search, and it gains from the earlier steps having done so | local colour at 30, SSIM; pairs that share tiles, whatever they score (T56). Measured as far better ([09](09-research-audit.md#the-price-of-finding-every-variant)): Aligned perceptual with the pairs that line up (T90), then SSIM at 128 px up to 30 or 40 |

What the user wants of the program in these steps:

* **Little thought and little of their time, at many times the machine's.** They work far slower than even a very slow algorithm, and tire.
* **The steps kept apart, erring towards the later step.** A pair pushed from an earlier step into a later one (a copy shown among the variants) costs less than the reverse (a variant among the copies), by a good margin, since a later step takes more attention anyway. What they want of step 3 is a range of scores, from 0.01 to some X, in which they can be sure there are only copies of differing quality or resolution: inside it they need not watch for a stray variant or edit. The more pairs in that range and the higher X, the more they get through at the low rate of effort.
* **Easy to see which of a pair has the lower quality, which the lower resolution, and which pairs cannot be ranked.**
* **Easy to see what the edit or variation is.**
* **Later, easy to tell the link-tracking tool what is to be linked.**

Two verdicts that show where the user draws the line (the workspace's `Research\real-runs\user-truth.tsv` and `Research\results\frames\README.md`): the same drawing saved twice, differing as a re-save does, is a copy, to be hard-linked once it is settled which file is the basis and kept twice until then; an animation frame with a very slight pan is a variant, kept. And a variant can be deleted all the same: for an accidental stroke, for not being the artist's own work, for not being art, for a watermark not worth having. So a deletion in the decision log does not say the pair was a copy.

How far step 3's range reaches with each mark is measured by `tools/marks_range.py` ([09 § The score range without variants](09-research-audit.md#the-score-range-without-variants)).

## Decisions taken with the user

| Question | Answer |
|---|---|
| Windows version (dark mode API is official on Win 11) | **Windows 11** → .NET 10 built-in dark mode |
| How far to take metric improvements | **Add them as more "Algorithm" choices** next to Mean square / SSIM; switching modes must not redo costly work |
| Delete-but-keep-metadata: what to carry over | **Missing tags only, including AI-generator data** (prompts, settings, workflows) |
| Difference display | Sort correctly, keep the column narrow, never show `0.00` for a changed image: **`0.00` only for identical, anything in (0; 0.01] shows `0.01`**, otherwise 2 decimals |
| Speed | Slower (even "decently") comparisons are fine |
| What a default should favour (T99) | **Showing more.** Many new users never open Options unless they have to, so a default that sends them there beats one that hides duplicates without their knowing |
| Two AVIFs from encoders that set their steps differently (T105) | **By their numbers only when of one kind**; otherwise each through its kind's own table to a JPEG quality, from 15 apart |
| How much of a JPEG XL file the program reads (T106) | **The full reader in the core**, for the distance and a recompressed JPEG's quality, if it is the more accurate option overall, whatever the code's size: it is |
| The Restore column (S6) | **Build it.** It need not tell a drawing from a photograph, only high recoverability from low. The restorers' ranking stated in full and concisely where the figure is shown, with more in the help: SwinIR (slowest) ≈ FBCNN ⋙ jpegQS ≥ other non-ML methods |
| A 4:2:0 JPEG's own worth, estimated per file, in the Quality mark (T76) | **Use it if clearly better** than the fixed 6 points on the measured files, and list the test pairs whose mark changed: it is, and it is in |
| How the Restore mark allows for an estimate that is unsure (S6) | **By the estimate's bounds per file**, not one margin of 15 points for every file: built while the user was away because it named the wrong file in about a seventh as many of its marks (under a third on the files of every encoder), and kept by the user |
| Marks from one picture alone (T70) | **Build both as options, off by default**: `o` with the meaning "not blown up", since "its original resolution" cannot be told; `AI`/`AI?` with a network runtime in the program, which the user then tests |
| A more exact Restore figure from the picture the program restores anyway (S12) | **A stretch goal**, for the previewed pair or for the whole list, once the Restore feature itself is approved: it is a little outside AntiDupl's scope, and not yet known to be wanted |

## Findings at a glance

| # | User-visible problem | Root cause (proven) | Plan | Upstream |
|---|---|---|---|---|
| 1 | Pixel-identical pairs show 0.22 / 0.08 | TurboJPEG decodes R/B swapped (`TJPF_RGBA` into a `Bgra32` view) **and** only files starting `FF D8 FF E0` use TurboJPEG, the rest GDI+ → same pixels, different gray | [01 § A–C](01-difference-correctness.md) | fixes [#122](https://github.com/ermig1979/AntiDupl/issues/122), [#236](https://github.com/ermig1979/AntiDupl/issues/236); merged: PRs #246, #247 |
| 2 | Identical images missing at threshold 0 %, not green | float32/`/fp:fast` SSIM gives 7.6e-6 for identical planes ~30 % of the time | [01 § D](01-difference-correctness.md) | fixes [#186](https://github.com/ermig1979/AntiDupl/issues/186); merged: PR #248 |
| 3 | `0.00` shown for images that differ | 2-decimal rounding + tiny real differences; no pixel-identity concept | [01 § E–F](01-difference-correctness.md) | merged: PRs #255, #256, #257 |
| 4 | Variants vs worse copies not separated | one global grayscale SSIM on 128 px; colour-blind, insensitive to local edits | [02](02-comparison-modes.md) | — |
| 5 | Horizontal/vertical mode resets; stacked two-value cells | Options → **Cancel** replaces `resultsOptions` with a clone that lacks the view mode and all event subscribers | [03 § H](03-ui-bugs.md) | [#242](https://github.com/ermig1979/AntiDupl/issues/242); merged: PR #249 |
| 6 | Janky sorting, history-dependent | every pair left/right-swapped on most sorts; unstable `std::sort` without tie-breakers; no natural order | [03 § I](03-ui-bugs.md) | [#241](https://github.com/ermig1979/AntiDupl/issues/241); merged: PR #250 |
| 7 | No dark mode | — | [04](04-dark-mode.md) | [#115](https://github.com/ermig1979/AntiDupl/issues/115); merged: PR #253 |
| 8 | (stretch) keep metadata of the deleted copy | — | [05](05-metadata-merge.md) | — |
| 9 | (stretch) QuantSmooth pre-pass, other improvements | — | [06](06-stretch-and-ameliorations.md) | — |

Reproduction (any OS with Python): `tools/repro_difference.py` prints 0.217453 / 0.076530 / 0.000496 for the three example pairs — AntiDupl shows 0.22 / 0.08 / 0.00 — and 0 / 0 / 0.000253 after the fixes.

## Workarounds with the current release

1. **Identical-but-0.22:** Options → Advanced → untick *Use libjpeg-turbo* (every JPEG then goes through GDI+, no swap), close AntiDupl, delete `%LOCALAPPDATA%\AntiDupl.NET\user\images\128x128\` (stale cached planes; the "Delete irrelevant records" menu does not remove them), restart, search again. Expected: the example pairs show 0.00 — never green (green currently requires byte-identical files) and still occasionally missing at threshold 0 % (bug 2). Confirmed on the user's PC: all example pairs show 0.00.
2. **View mode:** use **OK**, never Cancel/✕, in the Options dialog; after a Cancel re-select *View → Table of horizontal pairs*.

## Upstream PRs

Upstream's active maintainer is Edi61. Each PR's state is in [`../tasks.md`](../tasks.md) or [`../tasks-done.md`](../tasks-done.md), the rules for making one in [`../CLAUDE.md`](../CLAUDE.md), and what was posted in the workspace's `reference\github-drafts\README.md`.

## Build & verify

Visual Studio or its Build Tools with the ".NET desktop" + "Desktop C++" workloads, the v143 toolset, .NET 10 SDK, vcpkg integrated (`vcpkg integrate install`); build `src/AntiDupl.sln` x64 Release. Build the vcpkg libraries with v143 as well: built with v145 (Visual Studio 2026's default), `AntiDupl.dll` fails to load on a CPU without AVX-512 ([06](06-stretch-and-ameliorations.md) A12). There are no automated tests in the repo: each document ends with a manual test list, and `tools/` re-computes the expected numbers.

## Tools

* `ssimulacra2.exe`, `butteraugli_main.exe` — libjxl reference builds, in `jxl-x64-windows-static.zip` (`bin\`) from the libjxl GitHub releases (v0.12.0 checked). They need not be on PATH: `tools/metric_experiment.py --tool-dir <folder>` (or `ANTIDUPL_TOOL_DIRS`) finds them.
* `exiftool.exe` (for [05](05-metadata-merge.md)); `jpegtran` (libjpeg-turbo tools, for the lossless re-save tests in [01](01-difference-correctness.md)).
* Where they are on the user's PC: `Tools\README.txt` in the workspace folder around the clone.

## Files

| File | Content |
|---|---|
| [01-difference-correctness.md](01-difference-correctness.md) | decoder bug, cache, float noise, pixel identity, display rule, area resampling |
| [02-comparison-modes.md](02-comparison-modes.md) | metric research, size study, new algorithm modes |
| [03-ui-bugs.md](03-ui-bugs.md) | view-mode reset/stacked cells, sorting |
| [04-dark-mode.md](04-dark-mode.md) | dark mode |
| [05-metadata-merge.md](05-metadata-merge.md) | delete-and-keep-metadata (AI metadata, ExifTool) |
| [06-stretch-and-ameliorations.md](06-stretch-and-ameliorations.md) | QuantSmooth spec, other improvements |
| [07-settings-study.md](07-settings-study.md) | which algorithm and setting finds which kind of copy (compression, resolution, crops …) without pairing up versions, and which file is the worse copy; measured on the user's images |
| [08-lower-quality.md](08-lower-quality.md) | recognising the lower-quality copy: upscales, what a restored JPEG is worth (FBCNN, SwinIR, jpegQS), the estimate behind the Restore column, the quality numbers of WebP, AVIF, HEIC and JPEG XL files, a JPEG saved as PNG rebuilt from its pixels |
| [09-research-audit.md](09-research-audit.md) | where the research above approximates (narrow test sets, methods and settings never tried, faults in the measurements) and the experiments that followed; its first table lists what to change. Read it before trusting a figure of 07 for a 12–25 % copy or a threshold for small pictures |
| [10-explained-residual-core.md](10-explained-residual-core.md) | design for T73 and T78: how the explained residual of 09 goes into the Butteraugli search (which pairs, the steps, stored scores, the peak mark, interfaces, checks). Not built; one choice is the user's |
| [11-tile-marks.md](11-tile-marks.md) | design for T56's marks and T85's switch: what two files share bit for bit, the pairs found by it, the list's all/unmarked/marked switch |
| [decision-log.md](decision-log.md) | the personal build's decision log: file, events, fields, what each action means for a pair |
| [tools/](tools/README.md) | reproduction scripts, experiment, Butteraugli harness, ExifTool config |
