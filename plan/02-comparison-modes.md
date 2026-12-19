# 02 — Better comparison engines → new "Algorithm" choices

User's goal: delete copies that only differ by compression/resizing, **keep** "similar but distinct" images (colour variants, expression/text/signature/censor edits). User's decision: add the better metrics as more choices next to *Mean square difference* / *SSIM*, and **switching between them must not redo costly work**. Slower comparisons are acceptable.

## Why the current metric can't do it (even after the bug fixes)

AntiDupl's SSIM is one global window over a 128×128 **grayscale** thumbnail: colour-only changes are invisible and a local edit barely moves global mean/variance/covariance. Experiments (`tools/metric_experiment.py`, 3 of the user's images, 8 duplicate kinds — JPEG q95…q40, WebP q80, 50 %/25 % downscales —, 7 edit kinds — same-luma hue change, local recolour, white box, face-size edit, signature bar, mosaic censor, small red text —, 2 border crops).

Full-resolution sources:

| Metric | Duplicates | Variants (edits) | Crops 1–3 % | Separates? |
|---|---|---|---|---|
| AntiDupl SSIM @128 (correct decode) | 0.0005 – 0.68 | **0.0026** – 2.24 | 6.4 – 41 | no — same-luma colour variant 0.0026 |
| Colour worst-block, 64 px (proposed cheap metric) | 0.17 – 2.3 | 0.74 (fine mosaic) / **6.65** others – 47 | 19 – 43 | yes, except fine mosaic |
| **Butteraugli max-norm @512 px** (google/butteraugli C++) | 0.35 – 3.8 | 5.7 (fine mosaic) / 13 others – 147 | 68 – 112 | **yes** |

Sources downscaled to 1024 px first (faster run, same variants):

| Metric | Duplicates | Variants (edits) | Crops 1–3 % | Separates? |
|---|---|---|---|---|
| Perceptual hashes a/d/p/wHash (bits of 64) | 0 – 2 | **0** – 6 | 0 – 9 | no — most edits score 0 |
| DSSIM | 0.0002 – 0.0048 | 0.0003 – 0.092 | 0.19 – 0.88 | no |
| Windowed colour SSIM, mean / worst block (%) | 0.40 – 7.0 / 1.2 – 22 | 0.05 – 24 / 4.2 – 94 | 31 – 77 / 100 – 114 | no |
| SSIMULACRA2 (Rust port validated against libjxl; higher = closer) | 58 – 90 | −40 – 54 | −652 – −64 | barely (4 points) |
| Butteraugli max-norm (Rust port, 1024 px) | 1.4 – 7.0 | 21 – 186 | 106 – 179 | **yes (3×)** |

(The pip `ssimulacra2` Python port disagreed with the reference on downscaled copies — e.g. 51.9 vs 84.7 — so its numbers are not used.)

Conclusions:

* **Hashes / embeddings are the wrong tool here.** They are built to say "same picture" despite edits — great for finding candidates, useless for keeping variants. (Copy-detection embeddings such as SSCD, and CLIP-like ones, deliberately ignore edits; [07](07-settings-study.md) measured SSCD, DINOv2 and SigLIP: no help in telling copies from versions, but candidate finders for crops.)
* **Masking-aware perceptual metrics are the right tool.** Butteraugli's max-norm finds the single worst local difference *after* modelling how much compression noise texture hides — re-saves stay low, local edits (including mosaics) stand out. SSIMULACRA2 is designed to grade compression quality; it is weaker at "is this a different picture".
* **A cheap colour block metric gets most of the way** for colour variants and local edits, at SSIM speed, but cannot see detail-only edits (fine mosaic censoring) and, like everything else, treats crops as edits.

Other tools looked at for ideas: Czkawka/Krokiet (perceptual hashes), dupeGuru picture mode (15×15 block colour averages — the same family as the colour block metric), imagededup (hashes + CNN embeddings), difPy (MSE on tiny thumbnails), AntiDuplX (same algorithm family as AntiDupl). As far as their documented approaches go, none is designed to separate "worse copy" from "variant" — they all aim at fuzzy "same picture" matching, which is what the two-stage design below adds on top.

## Resolution: bigger is not automatically better

Same experiment, varying the comparison size (gap = mildest variant ÷ worst duplicate; >1 means a threshold exists):

| Metric | 32 px | 64 px | 128 px | 256 px | 512 px | 768 px | 1024 px |
|---|---|---|---|---|---|---|---|
| Global SSIM (bilinear or area) | ✗ | ✗ | ✗ | ✗ | ✗ | | |
| Colour block, all variants | 0.17 | 0.32 | 0.36 | 0.43 | | | |
| Colour block, no fine mosaic | **4.2** | **2.9** | 1.45 | 0.85 | | | |
| Butteraugli, all variants | | | | 0.81 | 1.50 | 3.0 | **4.9** |
| Butteraugli, no fine mosaic | | | | 3.7 | 3.5 | 4.9 | 5.2 |
| Butteraugli ms / pair (1 thread) | | | | 65 | 235 | 540 | 990 |

* **Plain pixel metrics get worse with size**: a bigger thumbnail stops averaging away compression noise and starts seeing the detail a downscaled copy lost (duplicates 1.5 → 10.4 from 32 → 256 px) faster than it gains on edits (6.2 → 8.8). Small thumbnails are robust but blind to small or fine edits.
* **Perceptual metrics get better with size** because their masking model discounts the noise — at a cost roughly ×4 per doubling.
* Memory/disk per image ∝ size² (gray 128² = 16 KB, 256² = 64 KB, 512² = 256 KB; colour ×3), and every pixel-wise all-pairs comparison scales the same way. AntiDupl's *Reduced image size* is capped at 128 (`INITIAL_REDUCED_IMAGE_SIZE = 256` with one 2×2 step) — the user already uses the maximum.
* The "fine mosaic" case uses 12-px cells on a 4000-px image (finer than typical censoring); coarser mosaics are easier at every size.

## Design

### Per-image data: compute once, cache, reuse for every mode

Computed in `TDataCollector::FillPixelData` regardless of the selected algorithm and stored in the image DB (`FILE_VERSION` 6 holds the hash, 7 the colour thumbnail and the area-averaged plane; [01 § C](01-difference-correctness.md)):

| Data | Size | Used by |
|---|---|---|
| 128×128 gray plane, **area**-resampled from the full image (T10), + `sum`/`sumSquare` (exact) | 16 KB | Mean square, SSIM |
| 4×4 "fast" data (existing) | 16 B | prefilters |
| 64×64 BGR colour thumbnail, **area**-resampled from the full image | 12 KB | Local colour |
| full-resolution pixel hash (XXH3-64) | 8 B | identity, all modes |

Switching between Mean square / SSIM / Local colour therefore never decodes again — only the comparison loop re-runs. Butteraugli needs bigger images (below) and gets its own caches.

### Mode 3 — "Local colour difference" (fast; T11, on the personal branch)

* Metric: split both 64×64 thumbnails into a 16×16 grid of 4×4-pixel blocks; per block `rms = sqrt(mean over pixels and B,G,R of (a−b)²)`; result `= 100 · max(rms) / 255` (%). `TImageComparer_LocalColor` in `adImageComparer.cpp`.
* Core value `AD_COMPARING_LOCAL_COLOR = 3`: 2 is the .NET side's `AlgorithmComparing.Dinov2`, a search the .NET code runs itself, and the core compares a 2 as SSIM.
* Threshold: 0–50 % in the steps of `CoreCompareOptions.ThresholdSteps` (T16), default **4** (`THRESHOLD_DIFFERENCE_DEFAULT_LOCAL_COLOR`). On the first test set duplicates ≤ 2.3, edits ≥ 6.6; on the settings study's pairs the program gives every plain copy at most 2.0 %, 1.5 % without the 12–25 % copies ([07](07-settings-study.md#antidupls-own-algorithms-size-grey-or-colour-resampling) reads 4.1 % from thumbnails with a resampling fault, [09](09-research-audit.md#faults-in-the-measurements-themselves)); copies of small pictures go far higher ([09](09-research-audit.md#local-colour-the-gate-and-its-variations)).
* Cost ≈ SSIM (12 KB per pair), all pairs like `TImageComparer_SSIM`, with an early exit once a block passes the threshold. Prefilter on the existing 4×4 fast data: a cell's grey difference is at most 1.158 times the RMS colour difference of its worst block, so a pair with cells further apart than `ceil(1.158 · threshold) + 3` levels is skipped (3 levels for the rounding in both thumbnails).
* *Ignore frame width* leaves out the border blocks it touches, and turns the prefilter off (the frame's edge need not fall on a block edge).

### Mode 4 — "Perceptual (Butteraugli)" (slow, most accurate; T12, on the personal branch)

* **Implementation:** libjxl's Butteraugli (SIMD, through Highway), which libjxl compiles into the static `jxl.lib` but has kept out of its public API since 0.9. The overlay port `src/ports/libjxl` (vcpkg's port at the manifest's baseline, listed in `src/vcpkg.json`'s `overlay-ports`) also installs `butteraugli.h` and the six internal headers it includes, under `include/lib/jxl/…`; `adButteraugli.cpp` calls `jxl::ButteraugliDiffmap`. It works only with the static library (a DLL doesn't export these functions), and a newer libjxl in the overlay may change the internal API the caller uses. On the same pixels the core equals libjxl's `butteraugli_main` with the same `--intensity_target` to six digits (scratch check: two 320 px PNGs, the core at 1024 px, so neither is resized). The PR reviewer's suggestion; it replaced google/butteraugli (archived, vendored before), whose scores differ (rank correlation 0.87–0.90 with libjxl's on the study's pairs). Whole searches take about three quarters of the time they took with it (below).
* **Display brightness** (`BUTTERAUGLI_INTENSITY_TARGET`, 400 nits; libjxl's default is 80, sRGB's reference): at 80 the model hardly tells near-black shades apart, and on the real runs two different night scenes, both nearly black, scored like copies. On the 856 real pairs every setting scored up to 50 at 768 px, plain, the pairs the user kept let in by the time the acted-on ones reach a count:

  | Acted on | 350 | 360 | 370 | 380 | 390 |
  |---|---|---|---|---|---|
  | google/butteraugli | 5 | 6 | 8 | 10 | 17 |
  | libjxl at 80 nits | 6 | 9 | 20 | 31 | 38 |
  | 250 | 7 | 8 | 9 | 19 | 26 |
  | 400 | 6 | 9 | 9 | 13 | 22 |
  | 600 | 6 | 9 | 9 | 11 | 18 |

  On the study's illustrations every setting kept all copies under every version at 768 px. 400 is a bright monitor; 600 gains little more. libjxl's scores at 400 run about 1.45 times google/butteraugli's from 2 to 6 and 1.65 times above. `ALIGN_PLAIN_SCORE_MIN` (mode 5) was rescaled by that.
* **Candidates:** `TImageComparer_Butteraugli` derives from local colour and runs its check at `BUTTERAUGLI_CANDIDATE_THRESHOLD` (10 %, whatever the user's threshold): in the study every pair up to a libjxl score of 15 at 512 px was within 5.21 %. Pixel-identical pairs get 0 without a score.
* **Input:** each image decoded again from its file (`TImage::Load`, every format the core reads), area-resized (`AreaResize`) to the working size, the longest side 384, 512, 768 or 1024 px (`adCompareOptions.butteraugliSize`, default **768**), smaller images as they are; B, G, R bytes. For a pair, the image with more pixels is area-resized to the other's size and is Butteraugli's reference, so a pair scores the same whichever image the search met first (two images of one size: the one with the lower CRC-32C); sRGB to linear light, white 1.0. Turned and mirrored comparisons turn the first working image as `Accept` turns the reduced ones. *Ignore frame width* cuts the frame off both images before Butteraugli runs: its wide filters carry a change in the frame well into the picture, so masking the map afterwards leaves a painted 4 % edge at 34 with a 6 % frame. The score is the map's largest value.
* **No repeated work:** `TButteraugliStore` (`adButteraugli.cpp`), made by `TEngine::Search` for a search with this algorithm and shared by the compare threads: working images in an LRU cache (Options → Advanced: a share of the memory free at the search's start, `BUTTERAUGLI_CACHE_PERCENT_DEFAULT`, and a cap in MB, none by default; images given back while memory runs low; a second thread wanting an image being decoded waits for it), and the scores of pairs in the user folder's `butteraugli.adp`, keyed by both files' CRC-32C and size, the turn, the working size and the frame, with `BUTTERAUGLI_SCORE_VERSION` in the header to bump when a score's computation changes. Not done: TurboJPEG's DCT scaling (decoding straight to near the working size), and a disk cache of working images.
* **Threshold:** Butteraugli's units, no percent; the lists offer halves to 10, whole points to 20, then fives to 50. The default follows the working size (`CoreOptionsForm.THRESHOLD_DIFFERENCE_DEFAULT_BUTTERAUGLI`), and choosing another size in the Options dialog selects the threshold last used at that size, or its default (`CoreOptionsForm.SwitchThreshold`). Beside the Options list, for this algorithm and mode 5, a text gives the default and a second threshold with what each finds (`m_thresholdHintLabel`, `CoreOptionsForm_ThresholdHintLabel_Text`; below).

Calibration and cost, the core on the settings study's four illustrations ([07](07-settings-study.md); `tools/core_calibration.py` on `tools/core_search.py` runs at threshold 50, one search per illustration, the AVIF copies left out). "Plain copies" are the compressed, resized, web and upscaled ones down to a third of the size; the 12–25 % ones are counted apart. The closest version at every size but 1024 px is one pair of near-identical variants of one illustration, at 384 px below the copies, as with google/butteraugli; the next version is given too. The default is midway between the largest copy and the closest version, the tiny copies left out where they score above it. Cost is the four searches' total time, each with a fresh user folder (no stored scores), on the user's PC (24 logical processors, the core's default threads), decoding and the candidate check included; google/butteraugli's in brackets, measured the same way. A second search of the same files reads the scores (13.2 s → 1.1 s for 76 images at 512 px, measured with google/butteraugli).

| Working size | Largest plain copy | with 12–25 % copies | Closest version | Next version | Default threshold | Search time, s |
|---|---|---|---|---|---|---|
| 384 | 7.19 | 7.35 | 6.98 | 10.32 | 7.5 | 26.2 (34.3) |
| 512 | 8.08 | 14.04 | 10.35 | 14.12 | 9 | 41.4 (53.1) |
| 768 | 9.70 | 11.71 | 13.48 | 18.47 | 12 | 92.0 (124.5) |
| 1024 | 10.60 | 12.59 | 16.86 | 18.33 | 13 | 160.7 (216.7) |

At 768 and 1024 px every copy, the tiny ones too, scores below every version; 768 has a wide gap at a bit over half of 1024's cost, hence the default.

**The second threshold** (`THRESHOLD_DIFFERENCE_WIDE_BUTTERAUGLI`) is for a second search: it finds the copies the default misses, and some versions. It comes from the real runs of T14, art and photographs: the pairs that scored up to 50 at 768 px with google/butteraugli, each scored at every working size, plain and aligned (`tools/threshold_sizes.py --anchors 12,15`, without the folders of copies the user keeps on purpose). At 768 px, aligned, the default 12 lets through 460 pairs the user acted on (deleted, linked or moved) and 21 kept as mistakes (google/butteraugli at its 8.5: 457 and 20). 15 adds 17 acted on and 14 kept; from 15 to 18, 5 and 18; from 18 to 20, 4 and 7. So 15 is the last value where the pairs added are mostly wanted, and at each other size the second threshold is the one that lets through about the same pairs.

| Working size | Second threshold | Kept and acted on, plain | Kept and acted on, aligned | Study's versions at or below it (of 3,555, AVIF left out) |
|---|---|---|---|---|
| 384 | 11 | 18, 387 | 34, 475 | 36 |
| 512 | 13 | 17, 382 | 32, 479 | 1 |
| 768 | 15 | 25, 377 | 35, 477 | 1 |
| 1024 | 16 | 31, 376 | 39, 469 | 0 |

Many of the real images are smaller than 1024 px and aren't enlarged, so 768 and 1024 px score them alike.

### Mode 5 — "Aligned perceptual" (crops, shifts; T19, on the personal branch)

Everything point-by-point fails on a picture framed differently: an upscale a few pixels off scores 40–80 in mode 4 (google/butteraugli's scale, five or more times the default). This mode is mode 4 plus an overlay of the two pictures, with the same thresholds, working size and scores file. Evidence: [07 § Crops](07-settings-study.md#crops).

* **Every image gets keypoints** (`adKeypoints.h`, no dependency on the rest of the core): blobs of any size (extrema of differences of Gaussians over a pyramid of a grey copy, as SIFT's), each with its size, the direction its brightness rises in, and 128 bits that describe the gradients around it, taken relative to both, so a scaled or turned copy gets the same ones. Those kept are spread over the picture, strongest first. The copy's area is one for all levels; the cap on keypoints is the level's (`ALIGN_LEVELS`): a higher level finds smaller crops at more memory and more time to align, and *Auto* takes the highest that fits the free memory and the time limit (T67, `TButteraugliStore::ChooseLevel`). Finding them takes the same at every level and is most of a first search's time on a collection of ordinary size, so the limit counts only the aligning, and the estimate shown adds the rest (`adAlignedSearch::loadSeconds`). The collect threads make them (`TButteraugliStore::SetKeypoints`); the personal branch keeps them in the user folder's `keypoints.adk`, by level (T64), so an unchanged image's are found once.
* **Candidates** come from two sides, and each pair takes one way. Local colour lets it through (as in mode 4): `Compare` judges it, and a plain score of `ALIGN_PLAIN_SCORE_MIN` or more gets the aligned score as a second look, the lower counting. Otherwise `TKeypointIndex` picks it, in three steps, each on what the one before left: keypoints of two images filed under the same bits in one of five tables, their whole descriptions at most `HIT_BITS_OFF` bits apart (a *hit*); three hits that agree on one scale, turn and shift over more than a spot of either image; and at least `SUPPORT_MIN` keypoints that lie where those hits put them and pass the matching's own ratio test (`Supported`). The last step asks nearly what the full matching asks, of the few keypoints that lie right, and so leaves few pairs to align for nothing. Of a pair with very many hits, those whose keypoints have the fewest others are looked at, since a repeated pattern's are hit by each of its repeats. The index is built once, after every image is in (`TImageComparer_ButteraugliAligned::Finish` waits in `TButteraugliStore::Gather`, and the last thread builds it in path order), so the candidates don't depend on the order the threads finish in; each pair is added by the thread that claims it first (`Claim`). A key with more than `ALIGN_INDEX_KEY_ENTRIES_MAX` entries is passed over, since what many images share says nothing about any of them: a picture with more copies than that loses keys, and a crop of it can go unfound.
* **Aligning** (`TButteraugliStore::Align`, `AlignedScore`): all keypoints matched with the ratio test, then the similarity most matches agree on, by their places and by their own sizes and directions; at least `ALIGN_OVERLAP_MIN` of the smaller image must overlap. Then at the working size the image showing the picture larger is area-reduced to the other's scale (the one with more pixels isn't always it: a crop can have as many as the whole) and `RefineTransform` corrects the fit: textured patches sought by normalised correlation, an affine fit that drops the ones that disagree, so what really differs doesn't pull it aside. Keypoints alone leave an error of about a pixel, which Butteraugli scores as heavily as an edit (a plain copy: 1.4 → 28.7 with google/butteraugli). Bicubic resampling, since bilinear's blur also scores. Two working images of one size whose fit moves no corner by `ALIGN_IN_PLACE` are laid as they are: the fit is no finer than that, and a hundredth of a pixel one way or the other cut another edge row off the overlap and moved a bordered copy's score between 19 and 31.
* **Mirrored and turned crops**, with *Search rotated and mirror image dupls*: a mirrored picture's descriptions are the stored ones with their bits reordered (`MirrorDescription`), so the index and the matching are asked a second time, and nothing is found or kept twice. The first picture is then turned by the quarter turn (and mirror) nearest to the transform, which leaves an upright one for all that follows, and the result carries that turn. Without the option a turned alignment is dropped.
* **Judging:** local colour on the overlap within `BUTTERAUGLI_CANDIDATE_THRESHOLD`, then Butteraugli on the overlap: the pair's difference. Stored in `butteraugli.adp` with `ALIGNED_SCORE_VERSION` and the level in the key; a pair that doesn't align is stored there too, so a repeated search doesn't match it again.
* **Pairs that line up but score over the threshold** (*show pairs that line up over the threshold too*, `adCompareOptions::alignedPairs`, off by default): regraded, marked or partly redrawn crops, which no score brings under a threshold. They need a surer alignment than a scored pair (`ALIGN_PAIR_INLIERS_MIN`, `ALIGN_PAIR_SPREAD_MIN`) and the same lines over the whole overlap (`AlignedLikeness`: the correlation of the two Laplacians, at least `ALIGN_PAIR_LIKENESS_MIN`): two pictures that share a logo, a panel or a page frame align by that part alone, and on real folders most pairs that aligned over the threshold were such. Marked `~`, a variant mark, with their score; they take at most half of the results' room. What the two rules cut is the clear end only: a shared part under a tenth of the overlap, and parts far apart with different pictures between them (`aligned_cases.py`'s logo and corner marks). A busy shared part of a sixth of the picture passes, and so do two screenshots in one program's frame or two drawings under one banner: on two real folders, pairs of that kind and real variants (one drawing under different lettering, a drawing and the calendar page that holds it) lie mixed over the whole middle of every likeness measure tried, the one correlation as well as the share and the mean of an 8 by 8 grid's cells, so no limit on any of them drops the first without the second. The option therefore shows pairs that are no variants in folders of screenshots and bannered pictures. And it lists a set of versions pair by pair: on one artist's 2,479 pictures it added 3,050 pairs to the 5,576 within the threshold, in 220 connected groups, 1,366 of them among 121 versions of one face.
* A result says whether its difference is of the files as they stand or of what both show (`adResult::aligned`: not, laid, over); the Difference column's tooltip tells the second.
* **Not found:** pictures with few keypoints (flat colour, small icons) that local colour doesn't find either; crops under about a hundredth of the picture.
* **Highlighting:** `adAlignedDifferenceMaps` lays the shown pictures over each other the same way and gives each its own map, 0 where the other doesn't show the picture, so each preview marks its own fragments. A pair that doesn't align, or that a plain resize fits within `ALIGN_STRETCH_TOLERANCE`, keeps `adDifferenceMap`.

### Plumbing

* `enum adAlgorithmComparing` ([AntiDupl.h](../src/AntiDupl/AntiDupl.h)): `AD_COMPARING_LOCAL_COLOR = 3`, `AD_COMPARING_BUTTERAUGLI = 4`, `AD_COMPARING_BUTTERAUGLI_ALIGNED = 5`, before `AD_COMPARING_SIZE`; the option's range check (`AlgorithmOfComparing` in [adOptions.cpp](../src/AntiDupl/adOptions.cpp)) follows it. `adCompareOptions` ends with `butteraugliSize`, mirrored in `CoreDll.adCompareOptions` and `CoreCompareOptions` (whose initial value is what a profile saved without it loads with).
* `CreateImageComparer` ([adImageComparer.cpp](../src/AntiDupl/adImageComparer.cpp)) returns the new comparers; all of them use the identity rule of [01 § E](01-difference-correctness.md).
* C#: [AlgorithmComparing.cs](../src/AntiDupl.NET.Core/Enums/AlgorithmComparing.cs), the algorithm list in `CoreOptionsForm.InitilizeCompareTabPage` and `MainToolStrip` (`ALGORITHMS`), per-mode threshold lists and defaults (`CoreOptionsForm.ThresholdValues`, `ThresholdMax`, `ThresholdDefault`), strings (English/Russian). The WPF front end lists only mean square and SSIM.
* Optional (makes switching instant without re-searching): store every cheap metric per result (`double ssim, colour, butteraugli`) and show them as extra sortable columns — needs an `adResult` ABI/`.adr` format change.

## Calibrate on real data

Synthetic edits are only a proxy. Before choosing defaults, run `tools/metric_experiment.py` on a handful of the user's real duplicate and variant sets (or add a "copy results with all metrics" clipboard action) and pick thresholds from those numbers. The settings study ([07](07-settings-study.md)) does this on a sample set from the user's archive.

## Known limitations / future work

* Crops and borders: every metric tested scores a 1 % border crop as very different; mode 5 lays the pictures over each other first.
* Mirrored/rotated copies: existing *transformed image* option; pixel identity is reset for transforms.
* Which copy is "worse": complementary — see JPEG-quality / bits-per-pixel columns in [06](06-stretch-and-ameliorations.md).
