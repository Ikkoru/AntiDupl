# The explained residual in the core (T73): design

What the method is and what it gains is in [09 § Explained residual](09-research-audit.md#explained-residual); the research tool is `tools/explained_residual.py`. This page says how it goes into the Butteraugli search, and what is still to decide.

**Built**: the score itself, on the branch `feat/butteraugli-explained` (`adExplain.h/.cpp`, `TButteraugliStore::Explained`, the hook in `TImageComparer_Butteraugli::IsDuplPair`), checked with `tools/explained_cases.py`. It is not merged into the personal branch. **Not built**: everything under *What the user sees* except that the Difference column holds the explained score (no mark, no plain score in the record, no option), the aligned search, the peak mark, the decision log's fields.

## What the user sees

A pair whose Butteraugli score is over the threshold is scored again after one image has gone through what would have made the other from it (a resize filter, a blur or sharpening, a bounded colour change). If that explained score is at or under the threshold, the pair is in the results.

* **The Difference column shows the explained score** (recommended; **the user's to decide**). The threshold applies to it, so sorting by difference and the threshold stay one scale. The plain score goes into the pair's record (`adResult`, a new field) and the difference's tooltip ("12.9 plain: 21.4"), and the cell gets a mark, so that an explained pair is never taken for one that scored low by itself. The alternative is to show the plain score with a mark: nothing changes meaning, but the list then holds pairs "over" the threshold, and sorting by difference puts explained copies among the worst pairs.
* A pair at or under the threshold by its plain score is not explained: the explanation can only lower a score, and it would cost time for nothing.
* An option turns it off (on by default), next to the Butteraugli working size.

## Which pairs

Those with a plain score over the threshold and up to `BUTTERAUGLI_EXPLAIN_CAP` = 3 times the threshold. From the tool's stored tables (`results\explained\runs.tsv`, `wide.tsv` and `study.tsv` in the workspace's `Research\`, the plain and explained scores as `explained_score.py` derives them, `core-high` and `ckc-high`): of the pairs the explained score brings under a threshold of 12, none of the real runs' and of the study's has a plain score over 3 times the threshold, and 4 of the wide set's 274 have (blown-up 25 % copies). On the real runs at threshold 12, 53 of the 321 pairs over the threshold are within the cap, and 12 of them come under it: all 12 are pairs the user acted on, none a kept one.

Only the plain search (`TImageComparer_Butteraugli`) at first. The aligned search lays one image over the other by a fitted transform before scoring; the kernel fit assumes the same framing, so there it would follow `Overlay` and is a second step.

## Steps, as the tool does them, on the working images the store already holds

1. **Start filter**, only where the working sizes differ: the larger image reduced to the smaller's size by an area average (what the plain score does), Lanczos, nearest neighbour by two position rules (the pixel under the output pixel's centre, and under its corner), point-sampled bilinear and Lanczos in linear light. As in the tool, the start whose luma a fitted kernel takes nearest the other image is kept, so Butteraugli runs for one start. Where the larger image's working image is itself a reduction, the file is decoded again and reduced from its full size: reduced from the 768 px working image, a 600 px Lanczos copy of a 1600 px test picture came to 4.06 and a linear-light one to 13.11, where from the file they come to 0.48 and 0.15, and a nearest-neighbour or point-sampled copy is not explained at all without it (what those pick from the full picture is no longer in the working image). Two pictures that both exceed the working size get no start filter: their working images have one size.
   * A nearest-neighbour copy is explained only when its program picked the same pixels. At a ratio that is not whole, some positions fall so near a pixel border that each program's rounding picks its own (Pillow's own copy at 1600 → 620 px differs from the centre rule in 0.4 % of its pixels, and that copy stays over the threshold). The tool's nearest-neighbour results were all on Pillow's copies reduced by Pillow, so they overstate this case.
2. **Colour**: a 3×4 matrix fitted on copies reduced 16 times, kept only within the tool's bounds (`COLOUR_DIAGONAL`, `COLOUR_OFF_DIAGONAL`, `COLOUR_OFFSET`).
3. **Kernel**: 7×7 per Y, Cb and Cr plane, least squares on `SAMPLES` sampled pixels with the ridge and the second fit without the worst `TRIM` share, weights normalised to sum to 1. Per plane that is a 49×49 system built from the samples (Cholesky); the convolution of the working image is the larger cost.
4. The codec step is left out (09: nothing measurable at the working size).

Each of *kernel* and *colour then kernel* is tried with either image as the source: four explained images, each scored by the higher of Butteraugli's two reference directions (T74), eight Butteraugli comparisons per explained pair where a plain pair of one working size takes two. The explained score is the lowest of the four, never above the plain score.

## Stored scores

The plain score keeps its key. The explained score is stored under the same key with `0x80 | BUTTERAUGLI_EXPLAINED_VERSION` in the key's last field (the high bit keeps it apart from the personal branch's aligned-score versions, which share the field's low byte): a search with a higher threshold explains the pairs that were over the cap before and finds the rest stored. `BUTTERAUGLI_SCORE_VERSION` does not change.

## The peak mark (T78)

The explained map is in hand at step 4: the ratio of its largest value to its 99th percentile is stored with the explained score (the stored value grows by one number, so `SCORE_FILE_FORMAT` goes up) and comes out in `adResult`. A pair explained or not gets the mark from the map it was scored by. The GUI marks a pair whose ratio is over the limit of 09 (2); never a filter.

## Other interfaces

* `adResult` gets the plain score and the peak ratio: `core_search.py`'s layouts, `CoreDll.cs`, `CoreResult`.
* The decision log records both for a pair (`plain`, `peak`), so `DecisionLog.SCHEMA` goes up and the log's other reader is told (the workspace's CLAUDE.md, *Other projects that use AntiDupl*).

## Checks

* `explained_cases.py`: one generated drawing with copies of it (six reductions, a blur, an unsharp mask, brighter, more saturated, sharpened and brighter) and edits at three strengths, plain and on a sharpened and a blurred copy. A copy must come under the threshold; an edit must not, unless the edit alone already scores near it: taking the processing off leaves about the edit's own score (a recoloured area that scores 10.23 alone scores 9.95 on a blurred copy once explained). It fails every copy on a build without the feature.
* The core against the tool, on the study set (the workspace's `Research\set`, 6,675 measured pairs) at a threshold of 12, the build with the explanation beside T74's build without it: without, 2,926 of the 3,280 copy pairs are in the results; with, 3,185, where the tool's columns read the way the core decides (no codec step) give 3,180. None of the 3,395 version pairs is in either build's results or under the threshold by the tool. The core and the tool decide 11 pairs differently, all copies whose explained score is within 0.7 of the threshold.
* Still to do: the same on the real runs' pairs (kept against acted on; half of their files are in the archive, which a search by a dev build needs the user's go-ahead for) and on the wide set.
* Time, the same two searches of that folder: 219 s without, 419 s with. A set where a third of the pairs over the threshold are within the cap is the costly case; a real folder is still to be timed.

## Branch

`feat/butteraugli-explained`, from `feat/butteraugli-higher-direction` (it needs the two directions), for a PR after that one. The GUI mark and the decision log's fields are personal-branch work on top.
