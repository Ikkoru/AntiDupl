# 09 — Audit of the research: where it approximates, and what closes the gap

A review of every piece of research behind the fork's algorithms and features ([02](02-comparison-modes.md), [07](07-settings-study.md), [08](08-lower-quality.md), the real runs of T14), asking of each: was the test set too narrow, was a method never considered, was a setting or variation left untried, or was the measurement itself at fault. Then the experiments those questions led to, with their results. The user's order of costs decides what counts as better ([`../CLAUDE.md`](../CLAUDE.md)): a variant taken for a copy is the worst outcome, a pair shown that is not a copy costs a look, machine time comes last.

The raw tables are in the workspace's `Research\results\` (`explained\`, `local-colour\`, `chroma-layout\`, `alternatives\`, `crop-matchers\`, `learned-restore\`, `learned-detectors\`), the new test sets in `Research\set-wide\`, `Research\set-layers\` and `Research\set-crops\`; the tools are listed at the end and in [tools/README.md](tools/README.md).

## What to change, in order of what it buys

| # | Change | Evidence | Section |
|---|---|---|---|
| 1 | Score a pair by the **explained residual**: before Butteraugli, put the better file through what made the other one (resize filter, a fitted blur or sharpening kernel, a bounded colour change), and take the higher of Butteraugli's two reference directions | wide set at threshold 12: 44 plain copies missed instead of 146 to 178, with as many edits let through (15 against 13 to 20); edits that can't be told from their own picture's copies: 9 of 811 instead of 23 to 59. Real runs: 243 copies found before the eighth kept pair instead of 230 to 235 | [Explained residual](#explained-residual) |
| 2 | Until then, **the reference direction** for two images of one working size: the higher of the two scores, not the one the checksum picks | real runs at threshold 15: 7 kept pairs let through instead of 9 to 12; the study's closest version at 15.0 instead of 13.5 | [Reference direction](#reference-direction) |
| 3 | **Widen the candidate gate** of both perceptual searches from 10 % to 20 % local colour | wide set: the gate rejects 73 copies the score would accept, 9 at 20 %; no pair of 7,021 pairs of different pictures is under 20 % | [Local colour](#local-colour-the-gate-and-its-variations) |
| 4 | **The better-copy rule counts the chroma layout**: a 4:2:0 file as 6 quality points lower, a 4:2:2 file as 3, and a tie no longer goes to the smaller file when the layouts differ | at one quality the 4:2:0 file is the closer one for 0 to 15 of 123 pictures, and the rule picks it every time; wrong choices among pairs within 5 quality points fall from 41 % to 24 % | [Chroma layout](#chroma-layout-in-the-better-copy-rule) |
| 5 | **Thresholds are not one number for every picture**: pictures under the working size need the explained residual or a higher threshold | plain Butteraugli, median of the pictures' largest plain copy: 9.6 for large drawings, 6.3 for photographs, 42 for old small web art, 34 for small pictures | [A wider set](#a-wider-set) |

Not worth changing: the local colour measure itself (16 variations, none clearly better), and Butteraugli's maximum as the statistic of its map (a box mean and a high percentile both put versions among the copies).

## Faults in the measurements themselves

Found while building the experiments; each changes how far earlier numbers can be trusted.

1. **Butteraugli's score depends on which image is its reference, by up to a factor of two, and the core picks the reference by checksum when both images have one working size.** Butteraugli masks a difference by the detail of its reference image. A text added on a flat area scores 46.5 with the picture without the text as the reference and 22.9 the other way round (the study's `sign` edit); a 25 % q45 JPEG against its original scores 7.0 one way and 9.5 the other. `TButteraugliStore::Compute` takes the image with more working pixels as the reference; two images of one working size (every pair of pictures over the working size with one aspect ratio, so most pairs) are ordered by CRC-32C, which has nothing to do with their content. So the same kind of pair gets the higher or the lower score by chance, and every threshold calibrated so far ([02, mode 4](02-comparison-modes.md#mode-4--perceptual-butteraugli-slow-most-accurate-t12-on-the-personal-branch)) rests on one draw per pair. [Reference direction](#reference-direction) measures what each rule would give.
2. **Pillow's `Image.BOX` is not an area average at ratios that are not whole numbers**: it gives each input pixel whole to the output pixel its centre falls in, which aliases. The study's Python side reduces every picture with it: the working copies of the metrics computed in Python (`study_metrics.longest`: Butteraugli and SSIMULACRA2 through libjxl's tools, the windowed SSIMs, GMSD, HaarPSI, VIF, LPIPS, DISTS) and the thumbnails of AntiDupl's own algorithms in the "area" rows (`study_metrics.py`'s planes, `adsim.reduced_area`). So [07](07-settings-study.md)'s figures carry that aliasing wherever a copy's size is not a whole multiple of the reduced size, the 12–25 % copies most of all. Two measured cases: the 25 % q45 JPEG of one illustration against its original reads 14.5 by Butteraugli at 768 px that way and 7.0 with a true area average, which is what the core computes (`AreaResize`); and local colour's largest plain copy, 4.1 % in the study, is 2.0 % in the program itself (1.5 % without the 12–25 % copies either way), with 41 versions before it where the study counts 169. The Butteraugli thresholds are not affected: `core_calibration.py` took them from the core. `explained_residual.py` and `local_colour_variants.py` have an exact area average (`area_resize`, `area_weights`); with it the first's plain scores equal the core's to two decimals, and the second's local colour equals the program's within 0.02 % over 3,930 pairs of two cases.
3. **The learned metrics were compared at a disadvantage**: whole-image means on 256 px copies, against Butteraugli's maximum over a 512 or 1024 px map. [Alternatives to Butteraugli](#alternatives-to-butteraugli) repeats them at the working size with worst-tile statistics.
4. **The TOPIQ-NR margin (0.02) and the Butteraugli defaults were chosen on the set they are reported on** (four illustrations, one artist); [07](07-settings-study.md) says so for the margin. [A wider set](#a-wider-set) tests the defaults on pictures of other kinds.
5. **The real runs see only what the searches of the time showed.** A pair no algorithm put under its threshold was never decided, so the runs can say which shown pairs were copies, not which copies were never shown. T55's cases (copies the user found with SSIM and local colour that the perceptual searches missed) are the one window onto those.
6. **The set builder dropped the transparency of an original instead of flattening it** (`study_set.py` converted to RGB, which shows the colours stored under transparent pixels). None of the study's four originals has transparent pixels; 8 of the wide set's 119 do, and their copies came out as different pictures (every copy scoring over 600). The builder flattens over white, as a viewer shows the picture, and those eight were rebuilt.
7. **A made edit can change nothing.** A hue turned by 90° does nothing to a grey picture: 22 of the wide set's 833 edits change under 0.02 % of their picture's pixels, and counted as versions they would read as 22 versions no measure can find. `explained_pairs.py made` records for each edit the share of pixels it changes, and `explained_score.py wide` leaves those out.

## Gaps, by kind

| Area | Gap | Why it matters | Followed up in |
|---|---|---|---|
| Test set | Four illustrations by one artist; no photographs, line art, greyscale, pixel art, near-black or flat pictures, small old web art | the defaults (12 and 15 at 768 px) sit between a largest copy and a closest version measured on four pictures | [A wider set](#a-wider-set) |
| Test set | Real variants for three illustrations only (24 files); the made edits are a white box, a bar, a mosaic, a smudge, a clone, a recolour | the dangerous variants are the small ones an artist publishes: an expression, a text, a censor, a signature | [Variants from the artists' own layers](#variants-from-the-artists-own-layers) |
| Test set | Copies made by Pillow alone: one resampler (Lanczos) for the web copies, libjpeg's tables, no sharpening after a reduction, no colour-profile loss, no site pipelines | real copies combine differences; the Deviant rebuilds and T49's copies scoring 17–25 were the first sign | [Explained residual](#explained-residual), [A wider set](#a-wider-set) |
| Test set | No JPEG pair differs in chroma layout at a like quality: 4:4:4 only at q95 and q100, 4:2:0 only below | the better-copy rule was never asked which of the two is better | [Chroma layout](#chroma-layout-in-the-better-copy-rule) |
| Method | One score for everything that differs: the resize filter, the codec's rounding, a brightness shift and an edit all add into Butteraugli's maximum | a strongly compressed copy outscores a subtly edited version, so no threshold separates them | [Explained residual](#explained-residual) |
| Method | Butteraugli's reference picked without regard to content | fault 1 above | [Reference direction](#reference-direction) |
| Method | Only the map's maximum and 3-norm were used | an edit is local and a codec's noise is everywhere: the map's shape says which, the maximum does not | [Explained residual](#explained-residual) (map statistics) |
| Method | Dense features of a vision model (patch tokens) never tried; only whole-image embeddings, which ignore edits by design | a changed expression is a few pixels and a large change of meaning | [Alternatives to Butteraugli](#alternatives-to-butteraugli) |
| Method | FLIP and ColorVideoVDP never tried; LPIPS, DISTS and PieAPP only as whole-image means | fault 3 above | [Alternatives to Butteraugli](#alternatives-to-butteraugli) |
| Method | The aligned search's keypoints and index were compared with OpenCV's ORB and AKAZE only; no learned matcher, no retrieval stage | 42 to 89 of the 120 test crops of 10 % or less found, by level; nearly every pair of one artist's drawings passes the index | [Crop matchers](#crop-matchers) |
| Method | No learned detector for what the hand-made ones cannot see: a WebP or AVIF history, an AI upscale | [07](07-settings-study.md) and [08](08-lower-quality.md) end both at "no method" | [Learned detectors](#learned-detectors-for-a-lossy-history-and-for-upscales) |
| Method | Learned JPEG decoders dismissed as inventing detail, though projected into the file's quantisation intervals they would be as constrained as jpegQS ([08](08-lower-quality.md)'s own note) | jpegQS brings back no faint detail; whether anything constrained can is open | [Learned restorers](#learned-jpeg-restorers-held-to-the-files-quantisation) |
| Variation | Local colour: one colour space (B, G, R), one block size, the maximum; no masking by local activity; the gate's 10 % taken from four illustrations | it is the candidate gate of both perceptual searches, and T55's missed copies sat above it | [Local colour](#local-colour-the-gate-and-its-variations) |
| Variation | The chroma layout (4:2:0 against 4:4:4) is no part of `better_copy`'s rule | at one quality a 4:4:4 file keeps coloured line edges a 4:2:0 file blurs | [Chroma layout](#chroma-layout-in-the-better-copy-rule) |

## The test files, and how they were chosen

Recorded so that the choosing can be repeated and improved. Each set's own folder says the same in more detail.

* **The wide set** (`Research\set-wide\`, built by `study_set.py` from the config `wide_set.py` writes; `Research\set-wide-selection.tsv` lists each pick with its features and source). 119 originals from the workspace's `Research\originals\` (pictures at their true resolution, each kind a column of its manifest): 44 *drawn* (exports of the user's layered files), 30 *photo* (photographs), 25 *pixiv-old* (old, small Pixiv posts) and 20 *small* (finished small art and pixel art). The four kinds are the ones the archive holds at a known true resolution; the counts follow how different the pictures within a kind are. Nobody looked through the pool: within each kind, `wide_set.py` measures six properties on a 256 px copy (mean and spread of luma, mean saturation, edge density, the share of flat 8×8 blocks, the pixel count) and picks by farthest-point sampling on them, starting from the kind's medoid, so the extremes (near-black, grey line art, flat colour, dense texture, tiny) get in and near-repeats of one property do not; drawn pictures at most two per artist, since the layered sources come from few artists. Each original gets the study's 40 kinds of copy and 7 kinds of edit and no real variants. **What this choice lacks:** real variants; manga pages and screentone as a kind of their own; pixel art at its native size beyond what *small* happens to hold; photographs from a camera other than a phone; and the features do not see what a picture *shows* (two different pictures of one flat style can both be picked). A better chooser would add a kind per missing class and a semantic feature (an embedding) to the six.
* **The real runs' pairs** (`Research\results\explained\runs-pairs.tsv`, by `explained_pairs.py runs`): every pair of the four saved runs that the user acted on (deleted, linked, moved) or kept, that a Butteraugli column put up to 50 and that is not pixel-identical; pairs in folders of copies the user keeps on purpose are left out, as their "mistakes" are not versions. 662 pairs; 554 have one aspect ratio and were measured (296 acted on, 258 kept).
* **The study's pairs** (`study-pairs.tsv`, by `explained_pairs.py study`): the copies and the version classes within each of the four cases, 6,921 pairs, 6,675 of one aspect ratio.
* **Chroma layout**: every original of both sets (123), each cut to its central 1536 px square when larger, since the layout's cost is at pixel scale and a reduced picture would hide it.
* **Real folders nobody has judged yet** (`Research\set-real\`, by the workspace's `archive_listing.py` and `real_sources_copy.py`; `manifest.tsv` names each copy's source). The first wide set had no real variants and little pixel art or manga, and the saved runs hold neither kind; asked where such pictures are, the user named five artist folders not yet de-similared: three of pixel art (one mostly animated GIFs), one of a low-resolution style, one of manga. All their pictures were copied out (12,522 files), listed from the file index rather than by walking the archive. Nobody has decided their pairs, so labels come from the pixels alone ([Real folders](#real-folders-nobody-has-judged-yet)): what is proven is used, the rest reported apart. The copies are kept: once the user works through those folders, the decision log labels the pairs and the deleted files exist only there. **What this choice lacks:** five artists are five styles; pairs of different aspect ratio (crops, pages against spreads) get no label; and a variant that was also resized or re-saved lossily is only a guess (`version-likely`).
* **Pixel art and manga as kinds of the wide set** (`Research\set-wide-kinds\`, config and selection beside it). `kinds_listing.py` picks the candidates from those copies by what the file is, not by its folder: *pixel* is a PNG or GIF that is an exact whole-number nearest-neighbour enlargement, or has at most 256 colours on at most 0.3 megapixels; *manga* is a PNG or JPEG without colour (99 % of its pixels within 12 levels between channels) of at least 0.5 megapixels. A seeded 600 of each go through `originals_build.py`, which reduces an enlarged pixel picture to the size it was drawn at, and `wide_set.py` picks 30 of each by the same six properties (`--min-side 32`: at their drawn size most pixel pictures are under the 200 px the other kinds need). Being small, the pixel originals also get the builder's enlarged copies (2, 3 and 4 times by nearest neighbour, 2 times as a JPEG, 2 times by Lanczos), pixel art's usual second upload. **What this choice lacks:** the manga pages come from one artist and the pixel art from four (11, 7, 6 and 6 of the 30 picks); the workspace's `bw_artists.py` found eight more Pixiv artists whose sampled files are mostly black and white (3,061 files), not yet copied; animated pixel art is taken by its first frame.
* The sets of the experiments run apart (layer variants, crops, learned restorers and detectors) are described in their sections.

## Reference direction

For the pairs measured by `explained_residual.py`, plain Butteraugli both ways at the core's working size (768 px, 400 nits): *larger* is the larger image as the reference (the core's rule where the working sizes differ; for two images of one size it is the first of the pair list, which stands for the checksum's draw), *smaller* the other way, *higher* and *lower* the higher and lower of the two, *pointwise* the largest value of the map that takes the lower of the two maps at each pixel.

| | larger | smaller | higher | lower | pointwise |
|---|---|---|---|---|---|
| Study: largest plain copy / lowest version | 11.71 / 13.48 | 9.70 / 15.00 | 11.71 / 15.00 | 9.70 / 13.48 | 9.70 / 13.48 |
| Study: versions up to the largest copy with the sharpened, blurred, brightened and saturated ones counted | 80 | 107 | 53 | 126 | 126 |
| Real runs: copies found before the eighth kept pair, and that pair's score | 230 (12.6) | 232 (12.7) | 235 (17.1) | 235 (12.6) | 231 (12.3) |
| Real runs, threshold 15: kept / acted on | 9 / 233 | 10 / 234 | 7 / 231 | 12 / 236 | 12 / 236 |
| Wide set, threshold 12: plain copies over it / edits up to it | 146 / 15 | 159 / 20 | 178 / 13 | 127 / 22 | 108 / 22 |
| Wide set: edits at or under their own picture's largest plain copy (of 811) | 23 | 59 | 36 | 32 | 32 |

The first seven kept pairs of the real runs score under 8 by every rule (five pairs of one picture in two sizes, two pairs of GIFs), so the eighth is the first a threshold can keep out.

* **The lower direction and the pointwise minimum pull versions down with the copies.** A version's two maps peak in different places, so their pointwise minimum can be half of either (a kept pair at 57 and 57 reads 27); a copy's two maps peak in one place. On the real runs the pointwise rule lets 12 kept pairs under 15 where the higher direction lets 7.
* **The higher direction keeps versions furthest out** (the study's closest version at 15.0, the eighth kept pair at 17.1) and costs copies: on the wide set 178 plain copies over 12 where the lower direction leaves 127.
* **No direction is best on every row**, because the direction is not the cause: what differs between a copy's two scores is how much of the resize and the codec the reference's detail masks. Explaining those differences away first ([next section](#explained-residual)) makes the higher direction affordable: the copies fall under the threshold whichever way they are scored, and the versions keep the margin the higher direction gives them.
* For the core as it is, taking **the higher of the two for images of one working size** is the safe change: the same pair then always gets the same score, versions get the benefit of the doubt, and the cost is the copies between the two scores (3 of 229 acted-on pairs at threshold 12 on the real runs). It doubles the Butteraugli time of those pairs.

## Explained residual

The method the audit adds. A copy differs from its source by what made it: a resize with some filter, a blur or sharpening, a colour or brightness change, a codec's rounding. A version differs by content. Butteraugli adds all of it into one maximum. So before scoring, `explained_residual.py` puts one image through the other's making and scores what is left:

1. **Start filter**: the larger image reduced to the smaller's size by Lanczos, an area average, nearest neighbour or point-sampled bilinear, or Lanczos in linear light, whichever leaves least.
2. **Colour** (optional): a 3×4 matrix fitted on 16× reduced copies, used only within bounds (diagonal 0.80–1.25, off-diagonal up to 0.15, offset up to 20 levels), so it takes up a brightness or saturation change and nothing an edit could hide in.
3. **Kernel**: a 7×7 kernel per Y, Cb and Cr plane, fitted by least squares on 60,000 sampled pixels and fitted again without the worst 5 % of them, so an edit does not pull it; its weights sum to 1, so it carries no change of level. It takes up a blur, a sharpening, chroma subsampling's blur and a shift of up to 3 px.
4. **Codec** (optional): when the target is a JPEG compared at its own size, the source is saved with the target's tables and chroma layout and decoded again.

Each is tried in both directions (either file may be the source), and the pair's score is the lowest: a copy is explained in the direction it was made, a version in neither. Everything is fitted at the working size. `explained_score.py` judges the output; *plain* below is the higher direction without any step, *explained* the steps 1 and 3 with 2 and 4 where they lower the score, the higher of the two reference directions each time, never above plain.

| | plain, larger as reference | plain, higher | explained, pointwise | **explained, higher** |
|---|---|---|---|---|
| Study: largest plain copy / lowest version / ratio | 11.71 / 13.48 / 1.15 | 11.71 / 15.00 / 1.28 | 8.49 / 13.48 / 1.59 | **8.71 / 15.00 / 1.72** |
| Study: versions up to the largest copy with the processed ones counted | 80 | 53 | 3 | **1** |
| Real runs: copies found before the eighth kept pair (its score) | 230 (12.6) | 235 (17.1) | 238 (11.2) | **243 (15.7)** |
| Real runs, threshold 12: kept / acted on | 7 / 229 | 7 / 226 | 8 / 244 | **7 / 238** |
| Real runs, threshold 15: kept / acted on | 9 / 233 | 7 / 231 | 12 / 247 | **7 / 242** |
| Wide set, threshold 12: plain copies over it (without the 12–25 % ones) / edits up to it | 146 (93) / 15 | 178 (119) / 13 | 31 (0) / 24 | **44 (7) / 15** |
| Wide set, threshold 15: the same | 92 (51) / 24 | 104 (60) / 22 | 24 (0) / 32 | **33 (0) / 23** |
| Wide set: edits at or under their own picture's largest plain copy (of 811) | 23 | 36 | 10 | **9** |

The wide set has 4,155 plain copy pairs (3,332 without the 12–25 % ones) and 811 edits that change something; the real runs 296 acted-on and 258 kept pairs; the study 2,520 plain copy pairs and 3,395 version pairs.

* **It finds more copies at no more versions.** On the real runs, where nothing about the copies is known to the tool, 242 acted-on pairs are under 15 with the same 7 kept pairs that plain scoring lets through for 231; on the wide set three quarters of the plain copies over 12 come under it, and every one that is not a 12–25 % copy is under 15.
* **The higher direction matters here too.** With the pointwise minimum the explained score finds a few more copies and lets more versions through (real runs at 15: 12 kept instead of 7; wide set at 12: 24 edits instead of 15). Two photographs taken two seconds apart are the case to remember: 87 and 75 plain, 16.5 by the explained pointwise score, because the kernel takes up the camera's shift of a pixel or two.
* **What each step is worth.** The start filter and the kernel do nearly all of it. The colour step takes the study's brightened and saturated copies out of the versions' range (54 versions up to the largest processed copy without it, 1 with it) and finds 5 more of the real runs' copies before the eighth kept pair. The codec step changes nothing measurable at the working size, where a JPEG's rounding is averaged away, and can be left out.
* **What stays unexplained**, on the wide set at threshold 12: 37 of the 44 are the copy reduced to 25 % and blown back up, whose blur is wider than the kernel on a picture under the working size; the other seven are four q30 JPEGs, a q50 WebP and the PNG of it, and a q85 JPEG saved three times. Of the processed copies, a brightness change of 5 % stays over 12 for 12 pictures (clipping at white is no matrix), a 3 px shift for 75 (on a picture under the working size it stays 3 px, the kernel's reach).
* **It does not bring T49's copies in**: the five confirmed copies of the workspace's `C:\ad\test-images\jpg-png-copies\` (a low-quality JPEG at 1.3 to 1.75 times smaller against the artist's PNG) score 19.6 to 26.5 plain and 13.8 to 19.4 explained, one of the five under 15. What is left there is the JPEG's own damage at a low quality, which no filter or colour change makes; for those the second threshold and the user's eye remain.
* **The map's maximum is the right statistic.** The largest 8 px box mean and the 99.9th percentile of the map both put versions among the copies on the study (1 and 41 versions before the last plain copy; the maximum none): an edit can be smaller than a box, and a percentile ignores it.
* **Edits no score finds**: 13 to 15 of the 811 are under 12 by every measure (the lowest 4.9): a hue turned in a region of a nearly grey picture, and a small text on a busy photograph, where the working size leaves it a few pixels. Those are the limit of comparing at 768 px, not of the explanation.
* **Caveat: the wide set's resized copies were made with Pillow's filters, which are the tool's start filters**, so its lossless resizes are reproduced exactly (0.00) and its resized JPEGs nearly. The real runs carry no such help, which is why their smaller gain is the one to trust. Two checks of how much the matching filter gives:
  * *The same copies with the area average as the only start* (`--starts box`, `wide-resized-box-only.tsv`, the set's 1,656 measured resized copies): every Lanczos and bilinear copy scores within 3.2 of its score with all four (1,537 pairs; none over 12 either way, 21 plain), so there the kernel does the work, not the matching filter. The nearest-neighbour reduction is the exception: 27 of 119 stay over 12 without its own start filter (47 plain, 0 with it), since dropping pixels is no linear filter of an averaged picture.
  * *Copies by another program* (`other_resizers.py`, `Research\set-wide-other\`, `wide-other.tsv`): the 119 originals reduced by ImageMagick six ways the builder does not use. Plain, 46 of the 714 are over 12; explained, none of the 595 made by Catmull-Rom, Mitchell, a triangle filter at 71 %, Lanczos at 37 % with an unsharp mask (plain up to 26.0, explained 7.6) or Catmull-Rom at 62 % saved as a q85 JPEG. **A reduction in linear light is not explained by the four filters**: 17 of 119 stay over 12 (plain 25; up to 36.4, small pictures with thin bright lines), because averaging light instead of sRGB values is neither a kernel on those values nor a colour matrix. With Lanczos in linear light as a fifth start filter all 119 come under 1, and it costs no version: scored again with it, the study's 3,112 and the real runs' 184 pairs of two sizes choose it for 131 and 48 pairs, no version or kept pair falls by more than 0.06, and one more of the runs' acted-on pairs comes under 12. It is among the tool's default start filters; the tables above were measured with the first four.
* **Cost.** The tool runs Butteraugli 18 times per pair (nine comparisons, two directions each) and is a research tool calling libjxl's program. In the core only pairs between the threshold and a cap need explaining (a pair under the threshold is accepted as it is, since the explanation only lowers a score), and the codec step is not needed.

## A wider set

What the defaults do on pictures unlike the study's four (plain Butteraugli, the higher direction, and the explained residual):

| Kind (pictures) | Plain: largest plain copy (without the 12–25 % ones) | Plain: median of the pictures' largest | Explained: largest (without) | Explained: median | Edits at or under their own picture's largest plain copy, plain / explained |
|---|---|---|---|---|---|
| drawn (44) | 41.9 (33.7) | 9.6 | 19.7 (11.5) | 7.3 | 1 / 1 of 305 |
| photo (30) | 10.9 (9.2) | 6.3 | 8.1 (7.1) | 5.5 | 3 / 2 of 209 |
| pixiv-old (25) | 78.1 (38.1) | 42.4 | 38.8 (13.7) | 21.5 | 26 / 5 of 163 |
| small (20) | 65.6 (38.0) | 33.6 | 30.3 (12.5) | 12.4 | 6 / 1 of 134 |
| pixel (30) | 88.9 (88.9) | 37.1 | 32.6 (23.9) | 18.4 | 69 / 25 of 197 |
| manga (30) | 54.0 (50.0) | 18.9 | 26.1 (20.8) | 11.0 | 11 / 9 of 155 |

* **The defaults fit large drawings and photographs and fail small pictures.** A picture under the working size is compared at its own pixels, where a resize is not averaged away: half of the old small illustrations have a plain copy scoring over 42. The copies that do it are the ones blown back up from 25 % or 50 % (up to 78 and 38), the nearest-neighbour reduction (38), and every lossless resize (16 for a 75 % or 90 % Lanczos copy at the worst).
* **Per kind of copy**, the largest plain score over the 119 pictures: a JPEG of q85 or better and WebP q75 or better stay under 12; q45 and q30 reach 16 and 17, a q85 JPEG saved three times 19, a 1 px blur 34, a saturation change 31. Explained, every plain copy that is not a 12–25 % copy is under 13.8.
* **Photographs need a lower threshold, not a higher one**: their largest plain copy without the tiny ones is 9.2, and their edits start at 5.4 (a small text on a busy picture). The study's 12 and 15 were set by drawings.
* **Pixel art and manga, added as kinds of their own** (the last two rows; 30 originals each, [how they were chosen](#the-test-files-and-how-they-were-chosen)), are the hardest pictures for the plain score and gain the most. At threshold 12 the plain score misses 259 of their 2,172 plain copies and the explained one 44 (10 without the 12–25 % copies), with 20 edits let through either way. Pixel art's own copies, the nearest-neighbour enlargements, score up to 11.1 plain and 0.00 explained; an enlargement by Lanczos up to 14.8 and 5.6. What stays high explained is a picture reduced to a quarter and blown back up (32.6): at pixel-art sizes that is another picture. The made edits suit these kinds badly: a hue turned on a black-and-white page changes little (the lowest edit scores 2.1), so the manga row's edit counts say less than the others'. `wide-kinds-report.txt` has the tables.
* `Research\results\explained\wide-report.txt` has the full tables: per kind of copy the median, 90th percentile and largest score, per kind of edit the lowest, for each measure.

## Real folders nobody has judged yet

Every set above is made, or decided by the user after the search had already chosen what to show. Five artist folders the user has not worked through yet (pixel art, a low-resolution style, manga; [the test files](#the-test-files-and-how-they-were-chosen)) were searched as they are with `core_search.py` (Butteraugli to 50 and local colour to 20, any aspect ratio), and each candidate pair labelled by `pair_overlay_label.py`, which overlays the two files at full resolution and gives a firm label only where the pixels prove it. Tables: the workspace's `Research\results\real-sets\`.

**Pairs**: 12,352 candidates. 6,427 show identical pixels; 334 are exact nearest-neighbour enlargements (`copy-exact`); 519 are two lossless files of one size that differ strongly in part of the picture only (`version-exact`: an edit, not a re-save); 19 differ there only faintly (`faint-exact`: a palette entry, a few pixels a shade off). Guesses, reported apart: 789 `copy-likely` (small differences everywhere) and 1,608 `version-likely` (a cluster of strong differences on a quiet picture). 2,656 stay unknown: 1,878 of another aspect ratio, 186 animations of different length, 592 with strong differences all over.

* **Proven versions under the default threshold are few and real.** Of the 519 `version-exact` pairs Butteraugli's search shows 9 at 12 or less (11 at 15); local colour shows 27 at its 4 %. The lowest scores 5.9: a manga page with 0.27 % of its pixels changed. Of the guessed versions 84 of 1,608 are at 12 or less, most of them manga pages (48 of 1,267) and the low-resolution style (20 of 73): pages that differ in a line of text or a small mark.
* **The explained residual does not move them**: 11 of the 519 at 12 or less by the plain score taken the worse way, 11 by the explained one; 76 and 79 of the guessed. It was built to lower copies, and here it does: all 334 exact enlargements score 0.00 (plain: up to 14.3, one over 12), and the likely copies at 12 or less rise from 770 to 786 of 789 (manga: 626 to all 642).
* **The peak of the explained map separates what the score cannot.** A copy's leftover difference is spread over the picture; a small edit is a peak on a quiet map. `explained_peak.py` reads how far the map's largest value stands above its own 99th percentile. Among the pairs at 12 or less, a limit of 2 holds back 10 of 1,120 copies and 79 of the 90 versions (proven and guessed). On the layer variants it is as clear ([next section](#variants-from-the-artists-own-layers)). On made copies it costs more: 383 of the wide set's 4,111 plain copies at 12 or less are over the limit, the strongly compressed ones (JPEG q30 to q60, WebP q50) and the small pictures, whose block artefacts are peaks too; and of the wide set's 15 edits under 12 it stops 10, of the real runs' 7 kept pairs 2. So it is a mark for a second look ("the difference is in one place"), not a threshold.
* **The first frame hides whole animations** (`animation_pairs.py`; T50). In the folder that is mostly animated GIFs, 573 pairs of animated files show the same first frame or a whole-number enlargement of it. Read frame by frame, 209 are the same file and 214 the same frames; 140 are different animations (114 with other frame counts, 34 of those an animation against a one-frame file; 26 with a later frame that differs) and 4 differ in timing only. The search finds nearly all of the 140 and shows 125 of them as 0.00, the value the list reserves for identical pixels. No score of the first frame can tell them apart: the pixel hash has to cover every frame.
* **What this lacks**: no pair here is confirmed by eye, and a pair of another aspect ratio gets no label; the folders are five artists. When the user has worked through them, `decision_pairs.py` gives the decisions for the same files.

## Local colour: the gate and its variations

`local_colour_variants.py` computes the core's measure (checked against the program, fault 2) and 15 variations of it on the study's and the wide set's pairs.

**The gate.** Both perceptual searches score only pairs within 10 % local colour (`BUTTERAUGLI_CANDIDATE_THRESHOLD`), a figure from the study, where every pair Butteraugli accepted was within 5.2 %. On the wide set 73 of the 4,471 copies scoring up to 15 are over 10 % and never reach Butteraugli, all of them reductions to 12 or 25 %; of the 4,647 the explained score puts up to 15 it is 78, with three nearest-neighbour copies and a shifted one among them. At 15 % it would be 20, at 20 % 9, at 30 % 2. The price is candidates: of the 7,021 pairs of *different* originals of the wide set none is within 20 % and two are within 25 %. Those pictures were chosen to differ, so a folder of one artist's work has more near pairs, and those are the pairs worth scoring. **Raise the gate to 20 %**, and count the candidates on a real folder before and after.

**The default threshold of the mode itself (4 %).** On the wide set 329 of 4,155 plain copies are over it (94 without the 12–25 % ones) and 51 edits under it; 111 of 811 edits are at or under their own picture's largest plain copy, against 9 for the explained Butteraugli score. Local colour is a fast first pass; no threshold makes it a safe one.

**Variations.** Edits at or under their own picture's largest plain copy on the wide set (of 811), and versions before the last plain copy on the study (with / without the 12–25 % copies):

| Variation | Wide | Study |
|---|---|---|
| the core's: 64 px, 4×4 blocks, B G R, the worst block | 111 | 41 / 1 |
| Y Cb Cr with the chroma differences halved | 100 | 1 / 1 |
| masked by the block's activity (divisor 1 + σ/30) | 105 | 41 / 41 |
| 32 px thumbnail, the same regions | 107 | 76 / 76 |
| 2×2 blocks | 112 | 1 / 1 |
| after a bounded colour fit | 112 | 42 / 1 |
| Oklab | 117 | 40 / 1 |
| the second-worst block | 128 | 41 / 1 |
| 128 px thumbnail, 32×32 grid | 131 | 40 / 1 |
| linear light | 133 | 121 / 121 |
| 8×8 blocks; 128 px with the same regions | 136; 136 | 41 / 40; 81 / 1 |
| the mean of the four worst blocks | 139 | 74 / 39 |
| masked, divisor 1 + σ/10 | 127 | 121 / 121 |
| block means only (a 16×16 thumbnail) | 160 | 238 / 238 |
| the 4-norm over the blocks | 180 | 118 / 41 |

None is clearly better. Weighting luma over chroma gains a tenth on both sets, not enough to change a measure whose thresholds the user knows. The limit is the 64 px thumbnail: a minor variant is 0.6 % there, under most copies. The mode's place is a first pass and the gate, and the gate wants to be wide.

## Chroma layout in the better-copy rule

`better_copy` reads a JPEG's quality from its luminance table and ignores the layout, so a 4:2:0 file passes for the equal of a 4:4:4 one at the same quality, and being the smaller file it wins the tie. `chroma_layout.py` encodes each of the 123 originals at ten qualities (50 to 98) and three layouts and measures each against its original (Butteraugli's 3-norm and maximum, SSIMULACRA2).

* **At one quality the 4:2:0 file is the closer of the two for 0 to 15 of the 123 pictures** (none at q80 and q85, 15 at q60, where both are poor): the tie-break picks the worse file nearly every time the layouts differ.
* **What the layout costs in quality**, as the 4:4:4 quality that scores the same (Butteraugli's 3-norm; median, and the tenth of pictures it costs most):

  | 4:2:0 at | drawn | photo | pixiv-old | small |
  |---|---|---|---|---|
  | q75 | 71 (≤ 50) | 74 (72) | 68 (≤ 50) | 62 (≤ 50) |
  | q85 | 81 (69) | 84 (83) | 79 (51) | 73 (54) |
  | q90 | 87 (73) | 89 (88) | 83 (52) | 76 (59) |
  | q95 | 93 (75) | 95 (94) | 89 (53) | 78 (60) |

  A photograph loses a point; a drawing 2 to 4 at the median and 15 to 20 for one in ten; a small picture with hard colour edges loses so much that no quality of 4:2:0 equals a 4:4:4 file above about q80. 4:2:2 costs about half as much. SSIMULACRA2 puts the median within 2 points of these for drawings and photographs and sees less of the small pictures' loss (q90 as 85, where Butteraugli says 76).
* **The rule on the 31,490 pairs of files of one picture that differ in layout** and where both metrics agree which is closer: 9.1 % wrong; among the 6,091 with qualities within 5, 41 %. Taking 3 points off a 4:2:2 file's quality and 6 off a 4:2:0 file's: 6.3 % and 24 %. A larger penalty helps the near pairs a little more (22 % at 6 and 12) and costs photographs, whose 4:2:0 files lose almost nothing (their wrong choices go from 3.9 % to 8.6 % at 3 and 6, to 13.6 % at 6 and 12).
* **How often it matters**: of the real runs' 400 pairs of two JPEGs, 43 differ in layout; in 6 of them the luminance qualities are within 2 (the tie that goes to the smaller file) and in 2 the subsampled file has the higher quality by more than 2. Of the 852 JPEG files, 610 are 4:2:0 and 242 4:4:4; 62 have a chrominance table more than 2 quality points away from the luminance one, which the rule doesn't read either.
* **So**: count the layout as 6 points (4:2:2 as 3), and where the layouts differ never let the smaller file win a tie. A fixed penalty is blunt, because the cost depends on the picture; the pair itself could say more (which file has more chroma detail at full resolution, as `line_detail` does for luma), which is not tested here.

## Alternatives to Butteraugli

`metric_alternatives.py` measures other metrics on the study's 6,675 pairs, prepared as the core prepares them (768 px, exact area average, the larger picture the reference), each with peak statistics of its difference map beside its own score; `metric_alternatives_report.py` judges them. Its Butteraugli column equals `explained_residual.py`'s plain score on every pair, and `explained_score.py` gives the same counts from its tables. The workspace's `Research\results\alternatives\README.md` has the method and every table.

| Metric, statistic | Versions before the last plain copy (without the 12–25 % copies) | Largest plain copy to lowest version |
|---|---|---|
| Butteraugli, the map's maximum | 0 (0) | 1.15 |
| Butteraugli 3-norm | 1 (1) | 0.69 |
| FLIP, largest 8×8 box mean of its map | 3 (1) | 0.58 |
| Oklab difference after a Gaussian blur of σ 3, largest value | 4 (1) | 0.43 |
| ColorVideoVDP, its JOD score | 44 (38) | 0.24 |
| SSIMULACRA2 | 67 (34) | 0.48 |
| FLIP, the map's maximum | 127 (1) | 0.57 |
| ColorVideoVDP, largest 8×8 box mean of its map | 165 (0) | 0.47 |
| DINOv2 ViT-S/14 patch tokens (best of 36: block 6, 1036 px, 3×3 mean, maximum) | 491 (399) | 0.09 |
| FLIP, the map's mean | 1,699 (1,398) | 0.00 |

On samples of the pairs (the ones every judgement turns on first, then a random draw; Butteraugli 0 on the same pairs): LPIPS-AlexNet 1,191 of 2,514 versions as a whole-image score and 319 as the worst 128 px tile; PieAPP 569 and DISTS 936 at their best; of the classic indices GMSD's worst tile is best with 40 of 1,043.

* **Nothing sorts plain copies from versions as well as Butteraugli's maximum**, and none adds to it there: in a regression over the metrics with one illustration left out, each alternative added to Butteraugli lets the closest version fall among the copies.
* **The peak beats the pooled score in every family**, as fault 3 supposed: a version differs in one place, a copy a little everywhere. Scoring by the worst tile brings LPIPS from 1,191 to 319, so the study's whole-image comparison did undersell the learned metrics, and the verdict stands all the same.
* **Dense features of a vision model do not see a small edit**: the patch tokens of DINOv2 are the worst of the map-based measures. A changed expression moves a few tokens less than a JPEG moves all of them.
* **Where an alternative helps is the processed copies** (brightened, saturated, sharpened, blurred), which Butteraugli puts among the versions: Butteraugli with ColorVideoVDP's box mean leaves 3 versions before the last plain or processed copy where Butteraugli alone leaves 80. Those 3 are the study's hardest version (a 61×64 px change) and a signature against the 12 % copies: the pairs that must not be missed. The explained residual does the same job and leaves 1 ([above](#explained-residual)), so no second metric is needed for it.
* **On the wide set**, where plain Butteraugli fails small pictures, the map-based ones were measured too (`Research\results\alternatives-wide\`; edits at or under their own picture's largest plain copy, of 811): plain Butteraugli 23, the blurred Oklab difference at σ 3 18, ColorVideoVDP's box mean 28, its maximum 40, FLIP's box mean 43, its maximum 61, ColorVideoVDP's JOD 237; the explained residual 9. None of them is a way round the small pictures: for the old small illustrations the counts are 14, 8, 21, 24, 25, 32 and 126 of 163, against 5.
* **Cost**, per pair on this PC: Butteraugli with SSIMULACRA2 2.5 s of a core through libjxl's programs, FLIP 0.7 s, ColorVideoVDP 0.45 s and DINOv2 0.15 s on the GPU.
* **Not done**: the learned and classic tables are samples (4,978 and 2,361 pairs); DINOv2 only as ViT-S with three blocks; ColorVideoVDP with one display model; and all of it on the study's four illustrations.

## Crop matchers

Whether the aligned search (mode 5) misses crops because of its keypoints (FAST corners with upright BRIEF, matched through a bit index), and whether something stronger finds them without aligning pictures that are not crops. The workspace's `Research\results\crop-matchers\README.md` has the method, every table (`tables.md`), licences and costs; `Research\set-crops\README.md` the sets. The counts below were taken again from the raw tables.

**Sets** (`crop_set.py`): the level table's 180 test crops, rebuilt; 630 made crops of 30 pictures of three kinds, 50 to 1 % of the area, cut out, halved or fitted to a size, 90 of them mirrored; 192 large crops of the study's originals against the original and five copies; 414 pairs that must not align (268 with nothing in common, 146 that share a part: a logo, a line of text, a page template); the 44 pairs of a real run; the user's 15 cases. A matcher *finds* a crop when it aligns it (10 or more inliers whose hull covers a tenth of the crop) with the mapped corners within 1 % of the true box; the search when it reports the pair at 12 or less.

| Method | Test crops (180) | Made crops, not mirrored (540) | of them 5 % / 2 % / 1 % of the picture (90 each) |
|---|---|---|---|
| aligned search, level 1 | 102 | 330 | 56 / 13 / 0 |
| aligned search, level 2 | 113 | 373 | 71 / 29 / 9 |
| aligned search, level 3 | 140 | 422 | 77 / 54 / 24 |
| aligned search, level 4 | 149 | 455 | 87 / 64 / 37 |
| SIFT, mutual nearest neighbours, 1,536 px, 2,000 keypoints | 126 | 480 | 89 / 72 / 52 |
| SIFT, 2,048 px, 8,000 keypoints | 135 | 504 | 89 / 80 / 65 |
| the same with the contrast threshold at a quarter | 147 | 513 | 89 / 81 / 73 |
| SIFT with LightGlue | 106 | 451 | 83 / 57 / 43 |
| ALIKED with LightGlue, 1,536 px, several scales | 139 | 464 | 87 / 64 / 43 |
| DISK with LightGlue, the same | 131 | 467 | 87 / 63 / 47 |
| SuperPoint with LightGlue, the same | 124 | 429 | 82 / 53 / 26 |
| XFeat's own dense matcher | 117 | 372 | 76 / 22 / 9 |
| EfficientLoFTR, 832 px | 73 | 275 | 26 / 1 / 0 |

* **The keypoints are the weak part, not the fit or the score.** SIFT at 2,048 px finds more made crops than the search's highest level, and nearly all of the gain is under 5 % of the picture (65 to 73 of the 90 crops of 1 %, against 0 to 37). Every crop it aligns that level 4 misses passes the search's own Butteraugli score at 12 or less after the refinement.
* **No learned matcher beats SIFT**, and each has costs SIFT has not: a model runtime and in practice a GPU, 0.5 to 2 MB of descriptors a picture against 230 to 400 KB (the search's own: 36 to 288 KB), and inliers between two different drawings by one artist (up to 63, where SIFT with the ratio test never reaches 12).
* **False alignments**: of the 414 pairs that must not align the search reports none; SIFT aligns none, with the lowered threshold two (a shared page template); the learned ones 3 to 12. The score turns those down: the lowest among the ones scored is 151.
* **Mirrored and turned crops**: the search finds none of the 90 mirrored crops at any level, also with its transformed search on. SIFT finds 88, either by mirroring the crop or by reordering the stored descriptors, which needs a second matching pass and no second extraction; turned by a quarter it finds 504 of 540, as upright.
* **The user's 15 cases are a scoring matter, not an alignment one.** Every feature method aligns all 15 with hundreds of inliers; the search reports 1 at 12 or less. Overlaying shows why: one of the five "crops" is a plain crop (4.9), the others are regraded (37 to 68 after alignment; 17 to 46 with a colour fit), the watermarked ones score 87 to 146, the composites over 140. The same holds for the real run: the matchers align 43 of the 44 pairs and the 9 the search finds are the 9 that pass the score; the other 34 are translated pages.
* **Candidates** (`crop_retrieval.py`; the true source's rank among 3,034 pictures for 810 crops): SSCD descriptors of 59 windows a picture put it first for 97 % of the unmirrored crops and within ten for 99 % (87 % and 91 % for crops of 1 %); of the whole picture alone, 53 % and 65 %; DINOv2 windows 56 % and 71 %; a bag of RootSIFT words 60 % and 69 %. Measured as a ranking only, and not on thousands of pictures by one artist.
* **What it recommends**, in the README in full: (1) scale-space keypoints with a direction and a gradient-histogram description at 2,048 px in place of FAST and upright BRIEF, keeping the refinement and the score; expected 92 % of crops like the made ones instead of 60 % (level 1) to 84 % (level 4), at a slower extraction, 132 bytes a keypoint instead of 36, and a new candidate stage, since the bit index does not carry over. (2) Mirrored crops by reordered descriptors. (3) SSCD windows as the candidate stage if the pairing is the larger cost. (4) Pairs that align and fail the score shown as their own kind of result: that is what would surface the user's regraded, watermarked and variant cases.
* **Not done**: no search was run end to end with another matcher (the matchers were given the pairs, the search ran on folders of 2 to 28 files, where its index lets most through); the times were taken on a loaded machine and the search's own extraction time was not isolated; the mirrored matching was not tried on the pairs that must not align; DeDoDe and the learned mirror run stopped part-way.

## Learned JPEG restorers, held to the file's quantisation

[08](08-lower-quality.md) took jpegQS for showing a JPEG because every picture it gives requantises to the file's own coefficients, and set learned decoders aside as inventing detail. `jpeg_learned_restore.py` tests the alternative 08 names: let a network restore, then project its picture back into the file's quantisation intervals (each coefficient moved to the nearest value that still rounds to the stored one), so it is held exactly as jpegQS is. The workspace's `Research\results\learned-restore\README.md` has the method, every table and sheets of crops; the counts below were taken again from `metrics.tsv` and `projection-check.tsv`.

**Files**: 289 JPEGs of 44 pictures (the study's four illustrations and ten each of the wide set's four kinds, chosen evenly along their edge density), at q30 to q90, each a crop at full resolution measured against the same crop of its original: plan 08's central crop and the 768 px window with the most faint detail. **Restorers**: FBCNN (colour, and its grey model on the luma), SwinIR's q30 and q40 models on a part of the files.

* **The projection holds**: all 289 projected FBCNN pictures (and the 147 of the other projected variants) requantise to the file's coefficients exactly, luma and chroma, as jpegQS at its default does; the free network's do not (98.9 % of luma coefficients), nor jpeg2png's.
* **Projected FBCNN is closer to the original than jpegQS** (`-q 3 -n 3`, the user's setting): PSNR higher in 273 of 289 files (median +1.6 dB), SSIMULACRA2 in 258, Butteraugli's 3-norm lower in 254 and its maximum in 240; it adds less faint structure of its own in 253 of 271 and leaves faint detail more legible in 210. Against plain decoding: PSNR higher in 284.
* **It brings back lost faint detail in the illustrations only.** Where plain decoding has lost a faint detail (kept under 0.15), the projected network keeps more of it than jpegQS in all 11 such files of the study's four illustrations (median 0.13 kept against 0.07), in 15 of the 30 such files of the wide set's drawn and small pictures, and in none of the 28 of its photographs. Plan 08's faint line: at q50 kept 0.06 by plain decoding, jpegQS and the colour model alike, 0.15 by the grey model; at q75 0.19, 0.15, 0.32 and 0.48. Below q50 nothing brings it back. That is one line in one picture.
* **There was no invention to remove.** FBCNN and SwinIR are trained for fidelity: 0.2 to 1.7 % of FBCNN's luma coefficients lie outside the intervals, by about 0.15 of a level, and the free network already adds less structure than plain decoding. The projection costs it 0.5 dB, nearly all in the chroma, which the file stores at half resolution. A restorer trained to paint texture (a GAN) was not tried, so for that kind the question stays open.
* **The grey model keeps more faint detail than the colour one** (all 49 illustration files) at 1.3 dB less; SwinIR, projected, is 0.7 dB above projected FBCNN on the 23 files it ran on and has no model above q40.
* **So**: a projected FBCNN is a better display of a low-quality JPEG than jpegQS by every measure taken, without leaving what the file says; for telling which copy is better it changes nothing (that is read from the tables, not from a restored picture). It would bring a model runtime into the comparison view (ONNX Runtime is on the .NET side already) and wants a GPU for large pictures; speed was not measured, and nobody has yet judged the sheets by eye.
* **Not done**: SwinIR on 23 of the 97 files at q30 to q50; the grey model on the four illustrations only; QGAC, JDEC and other decoders that read the coefficients directly; why the study's illustrations gain where the wide set's drawings gain half as often.

## Learned detectors for a lossy history and for upscales

[07](07-settings-study.md) and [08](08-lower-quality.md) end two questions at "no method": whether a lossless file was once a WebP or an AVIF (the hand-made detector reads JPEG's 8×8 grid only), and whether a picture is an enlargement. `history_detector.py` trains detectors for both on made data and `history_detector_real.py` runs them on real files; the workspace's `Research\results\learned-detectors\README.md` has the sets, every table and what was not run. The rates below were read again from `history-metrics.tsv`, `upscale-metrics.tsv` and the real-file tables.

**Sets**: for history, 85,143 copies of 9,118 crops (512 px, never resized) of 7,018 originals: WebP and AVIF at four encoder settings each, alone, after a JPEG and before one; as negatives untouched pictures, processed ones, one and two JPEG saves and real JPEGs. For upscales, 37,571 pictures of 8,207 originals: native and reduced against kernel and AI enlargements, about half of each side saved as JPEG. **Splits**: three folds by artist (by camera folder for photographs), so every picture is scored by a model that saw neither its source nor its artist; further runs hold out a kind of picture, a codec, an encoder setting or an upscaler. **Detectors**: boosted trees and a logistic regression on 68 hand-made statistics of a 224 px patch (`hand-gbm`, `hand-lr`), a small CNN with and without a high-pass front end, and probes on frozen DINOv2 and VGG16 features.

* **A WebP history is found, by the cheapest detector.** `hand-gbm`, with the threshold that flags 1 % of all negatives (JPEGs and processed pictures among them): 96 to 98 % of the made WebP copies at every quality from 50 to 95, and 84 to 91 % at the 0.1 % threshold. Of 238 real lossy WebP files it puts 238 over the 1 % threshold and 226 over the 0.1 % one, against 1 of 430 PNG files of the same artists and 0 of 199 lossless WebP files. Those are WebP files read as they are: no real PNG known to have been a WebP was at hand.
* **An AVIF history only partly**: 76 to 86 % by quality band, 50 % for 4:4:4 files, and 25 % for a chroma layout left out of training. **A later JPEG save hides both** (49 % of WebP, 30 % of AVIF, at q90 to q98), and JPEG XL, never trained on, is found in 24 to 38 %. The detector reads the codec's block grid: what it has not seen it does not find, and trained on photographs alone it finds 16 % of drawn pictures' copies.
* **The threshold must come from every kind of negative.** At the threshold that flags 1 % of untouched pictures, real JPEG files are flagged at 5 % (`hand-gbm`) to 15 % (the CNN). A kind no model saw (small pictures, from one artist) gives 4 % false alarms.
* **Upscales: not good enough.** At 1 % false alarms the best detectors find 36 to 45 % of the made upscales (kernel 42 to 52 %, AI 20 to 37 %), under 15 % of factors up to 1.4, and 13 to 33 % after a JPEG save; with every AI upscaler held out, 1 to 27 % of AI upscales. On the user's 115 real copy pairs of different size (the larger deleted in 62, kept in 53) the larger scores above the smaller in 48 to 51 of the 62 and in 24 to 32 of the 53: a lean, no rule (AUC 0.69 to 0.80).
* **Nothing on the real pairs shows a lossy history deciding a pair**: of 249 copy pairs with one side deleted, the deleted one scores higher in 115 to 131, which is chance; no pair is known to differ by a WebP or AVIF history.
* **So**: a WebP-history hint next to the JPEG one is feasible (68 statistics and a few hundred trees, no GPU), as a hint the user sees and not a rule. Upscale detection stays where 08 left it.
* **Not done**: other AV1 encoders than aom; pictures resized or cropped after the lossy step; looking at the flagged real pictures; a separate detector for AI upscales (trained on AI alone it finds 83 % of them and few kernel ones); porting anything to the program.

## Tools

In [`tools/`](tools/README.md): `explained_residual.py` (the method), `explained_pairs.py` (its pair lists: the study's, the real runs', a made set's), `explained_score.py` (the judging: study, runs and wide modes, for its own measures or any table's columns), `wide_set.py` (the chooser of the wide set), `local_colour_variants.py`, `chroma_layout.py`; and the tools of the experiments run apart, named in their sections.
