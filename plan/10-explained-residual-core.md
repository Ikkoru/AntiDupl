# The explained residual in the core (T73): design

What the method is and what it gains is in [09 § Explained residual](09-research-audit.md#explained-residual); the research tool is `tools/explained_residual.py`. This page says how it goes into the Butteraugli search, and what is still to decide. Nothing of it is built.

## What the user sees

A pair whose Butteraugli score is over the threshold is scored again after one image has gone through what would have made the other from it (a resize filter, a blur or sharpening, a bounded colour change). If that explained score is at or under the threshold, the pair is in the results.

* **The Difference column shows the explained score** (recommended; **the user's to decide**). The threshold applies to it, so sorting by difference and the threshold stay one scale. The plain score goes into the pair's record (`adResult`, a new field) and the difference's tooltip ("12.9 plain: 21.4"), and the cell gets a mark, so that an explained pair is never taken for one that scored low by itself. The alternative is to show the plain score with a mark: nothing changes meaning, but the list then holds pairs "over" the threshold, and sorting by difference puts explained copies among the worst pairs.
* A pair at or under the threshold by its plain score is not explained: the explanation can only lower a score, and it would cost time for nothing.
* An option turns it off (on by default), next to the Butteraugli working size.

## Which pairs

Those with a plain score over the threshold and up to `BUTTERAUGLI_EXPLAIN_CAP` = 3 times the threshold. From the tool's stored tables (`results\explained\runs.tsv`, `wide.tsv` and `study.tsv` in the workspace's `Research\`, the plain and explained scores as `explained_score.py` derives them, `core-high` and `ckc-high`): of the pairs the explained score brings under a threshold of 12, none of the real runs' and of the study's has a plain score over 3 times the threshold, and 4 of the wide set's 274 have (blown-up 25 % copies). On the real runs at threshold 12, 53 of the 321 pairs over the threshold are within the cap, and 12 of them come under it: all 12 are pairs the user acted on, none a kept one.

Only the plain search (`TImageComparer_Butteraugli`) at first. The aligned search lays one image over the other by a fitted transform before scoring; the kernel fit assumes the same framing, so there it would follow `Overlay` and is a second step.

## Steps, as the tool does them, on the working images the store already holds

1. **Start filter**, only where the working sizes differ: the larger working image reduced to the smaller's size by an area average (what the core does today), Lanczos, nearest neighbour, point-sampled bilinear and Lanczos in linear light. Simd has the first, nearest and bilinear; Lanczos is to be written (separable, about 60 lines). The start with the smallest mean squared difference from the other image is kept, so Butteraugli runs for one start, not five. The tool scores every start and takes the lowest; check on the wide set that picking by squared difference loses nothing (the tool's `start` column says which one won).
2. **Colour**: a 3×4 matrix fitted on copies reduced 16 times, kept only within the tool's bounds (`COLOUR_DIAGONAL`, `COLOUR_OFF_DIAGONAL`, `COLOUR_OFFSET`).
3. **Kernel**: 7×7 per Y, Cb and Cr plane, least squares on `SAMPLES` sampled pixels with the ridge and the second fit without the worst `TRIM` share, weights normalised to sum to 1. Per plane that is a 49×49 system built from the samples (Cholesky); the convolution of the working image is the larger cost.
4. The codec step is left out (09: nothing measurable at the working size).

Each of *kernel* and *colour then kernel* is tried with either image as the source: four explained images, each scored by the higher of Butteraugli's two reference directions (T74), eight Butteraugli comparisons per explained pair where a plain pair of one working size takes two. The explained score is the lowest of the four, never above the plain score.

## Stored scores

The plain score keeps its key. The explained score is stored under the same key with `EXPLAINED_SCORE_VERSION` in the key's version field, as the aligned scores do with theirs: a search with a higher threshold explains the pairs that were over the cap before and finds the rest stored. `BUTTERAUGLI_SCORE_VERSION` does not change.

## The peak mark (T78)

The explained map is in hand at step 4: the ratio of its largest value to its 99th percentile is stored with the explained score (the stored value grows by one number, so `SCORE_FILE_FORMAT` goes up) and comes out in `adResult`. A pair explained or not gets the mark from the map it was scored by. The GUI marks a pair whose ratio is over the limit of 09 (2); never a filter.

## Other interfaces

* `adResult` gets the plain score and the peak ratio: `core_search.py`'s layouts, `CoreDll.cs`, `CoreResult`.
* The decision log records both for a pair (`plain`, `peak`), so `DecisionLog.SCHEMA` goes up and the log's other reader is told (the workspace's CLAUDE.md, *Other projects that use AntiDupl*).

## Checks

* `explained_cases.py` (to write): pairs of one picture made the ways 09 lists (Lanczos, Mitchell and linear-light reductions, a blur, an unsharp mask, a brightness change) and edits of it; each copy must come under the threshold explained and each edit must keep its plain score within a small margin. It must fail on a build without the feature.
* The core against the tool on the workspace's sets: the same pairs through `core_search.py` and `explained_score.py`'s columns; the counts of 09's table for the real runs (kept and acted-on pairs up to 12 and 15) are the target, and no kept pair may fall under a threshold that the tool leaves it over.
* Time: the explained pairs of a real folder counted, and the search timed with the option on and off.

## Branch

`feat/butteraugli-explained`, from `feat/butteraugli-higher-direction` (it needs the two directions), for a PR after that one. The GUI mark and the decision log's fields are personal-branch work on top.
