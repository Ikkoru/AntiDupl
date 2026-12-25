# 08 — Recognising the lower-quality copy: upscales, JPEG restoration, lossy history

For the PR "Recognition of lower quality" (T37 with T40, T40a and T40b): what AntiDupl could show about a pair beyond its pixel count and file size, so that the user's eye goes where it pays. A blown-up copy has more pixels and no more picture (T37). A JPEG can be partly restored by jpegQS, and how far is a property of the file (T40). Other lossy formats have no such tool (T40a). A PNG made from a JPEG can still be restored, if the JPEG can be rebuilt from its pixels (T40b). [07 § Which copy is worse](07-settings-study.md#which-copy-is-worse) is the background: `better_copy`'s rule, the JPEG trace in the pixels (`jpeg_history`), `line_detail`, and the first jpegQS measurements.

The sets: the study's four illustrations ([07 § The set](07-settings-study.md#the-set)), copies made from their originals by the tools named in each section, and the user's real runs where they hold pairs the user judged (the workspace's `Research\real-runs\`). The raw tables are in the workspace's `Research\results\lower-quality\`.

## Methods published since the study

Searched 2026-11-28 for each topic; what the search turned up, and what was tried.

| Topic | Method | Kind | Here |
|---|---|---|---|
| Upscale detection | [resdet](https://github.com/0x09/resdet): the source resolution, from zero crossings in rows' and columns' DCT spectra | single image, gives the size | measured below |
| | [getnative](https://github.com/Infiziert90/getnative): descales with a kernel at each height, the error dips at the native one | single image, gives the size, for anime | not run: it reads stills only through VapourSynth's `imwri` plugin, not installed; the targeted resdet question covers its use |
| | [ird](https://github.com/li-yanhao/ird) (Li et al., T-PAMI 2026): resampling as correlations in the Fourier spectrum, an a contrario test bounding false alarms; claims robustness to JPEG and AI interpolators | single image; reports the distances where resampling shows, the source size being the size less the distance | measured below with its rank-transform preprocessing (its TV preprocessing, meant for JPEGs, is a C program needing libpng and libtiff, not built here) |
| | AI upscalers: waifu2x (CUNet), Real-ESRGAN (`x4plus-anime`, `animevideov3`), Real-CUGAN | samples to test the detectors on | measured below |
| | eigenvalues of autocorrelation matrices; learned detectors for video super-resolution | single image | not tried: no released tools for stills |
| JPEG restoration within the file | [jpegQS](https://github.com/ilyakurdyukov/jpeg-quantsmooth) (installed): smoothing kept inside each coefficient's rounding interval | constrained | measured below |
| | [knusperli](https://github.com/google/knusperli): picks each coefficient inside its interval to make block edges continuous | constrained, deblocking only | not tried: libjpeg-turbo's maintainers measured it against their decoder (its issue #558) and it lost on most images by DSSIM; it builds with Bazel |
| | [jpeg2png](https://github.com/victorvde/jpeg2png): the smoothest picture (total generalised variation) that re-encodes to the same JPEG | constrained, for drawings ("images that should never be saved as JPEG", its README); overblurs photos | measured below (1.01) |
| | learned decoders and artifact removers: FBCNN, QGAC (the quantisation table as input), JDEC (CVPR 2024), JPNeO (ICCV 2025) | free: they invent detail unless their output is projected back into the file's intervals | FBCNN held to the file is nearer the original than jpegQS and shown by the program ([09](09-research-audit.md#learned-jpeg-restorers-held-to-the-files-quantisation)); QGAC, JDEC and JPNeO not tried |
| Other formats | JPEG XL's lossy decoder clamps its edge-preserving filter to the quantisation intervals itself; AV1 (AVIF) and HEVC (HEIC) filter in the loop; WebP's decoder can dither chroma (`dwebp -dither`, smooth areas only, against banding) | built into decoders | nothing to add on top |
| | colour dequantisation of GIFs (GIF2Video, CVPR 2019) | learned, invents | not tried |
| Lossy history | JPEG quantisation-table estimation from pixels: Fan and de Queiroz 2003, a factor-histogram method (2015), the IPOL 2022 estimator with confidence per entry | reads the tables | built on below: tables read and checked by decoding again |

## Upscaled copies (T37)

`upscale_grid.py` makes, from each illustration, a smaller copy and a larger one: either the genuine larger reduction of the original, or the smaller blown up 1.25× to 4× by a known kernel (nearest, bilinear, bicubic, Mitchell, Lanczos, Lanczos then sharpened), as PNG or saved again as JPEG q90 and q75 (360 upscales, 60 genuine). Two tests per pair: `line_detail`, and one question put to resdet about the larger image alone: does any of its detections name the smaller's width or height, within 2 %? Asked blind, resdet reports something for 45 of the 60 genuine copies (confidence up to 0.57); asked that question, none.

| Larger copy | `line_detail` (under 0.865 = blown up) | resdet at the smaller's size |
|---|---|---|
| genuine | 0.94–0.99: none flagged | none |
| bilinear, bicubic, Mitchell, Lanczos | 0.48–0.78: all flagged | all, confidence 0.66–1.00 |
| nearest | 0.59–0.93: not at 1.25× and 1.5× | all but two (1.25× as JPEG), 0.56–1.00 |
| Lanczos, then sharpened | 0.98–1.48: none flagged | all, 0.66–0.78 |

So the two see different upscales: `line_detail` misses the ones that are not softer on their lines, resdet catches those, and either test alone flags no genuine copy. Together they flag 359 of the 360.

On the Tumblr run's pairs the user judged (`upscale_check.py --resdet`), `line_detail` flags all 9 the user confirmed as upscales (0.61–0.83) and none of the 13 whose larger the user kept (0.98 and up). resdet names the smaller's size for 5 of the 9 (0.58–0.75), and for one image pair the user kept the larger of (logged twice, pairs 168 and 175: a rename, then a delete) at 0.55–0.56. That one is noise: among a dozen detections at resdet's lowest confidence (2330, 1997, 2032, 19, 15, 25 …), two fall within 2 % of the smaller's 2013 × 2048, while `line_detail` (1.12) and ird see nothing, and the user sees in it at least one strong tell that the larger is closer to the original resolution, if not at it. resdet also reports 7/8 and 6/8 of the smaller JPEG's own height in it, the JPEG false hits its README warns of. So its question needs a bar above 0.56, and a real upscale's source need not be the pair's smaller file anyway (another reduction, another crop).

**ird**, asked the same question (its log10 NFA at the distance a resampling from the smaller's size leaves, rank-transform preprocessing, `-5` its own bar), on a subset of the grid (factors 1.5, 2 and 3; genuine, nearest, bicubic, sharpened Lanczos; PNG and q90) and on the same Tumblr pairs: every upscale kept as PNG at the floor of −50, sharpened and nearest ones included; but a genuine larger copy sometimes too (−42 and −9 in two of the twelve), since a reduction of a larger original is itself resampled; and saved as JPEG q90, most 2× upscales are lost (the JPEG grid's distances are discarded). On the Tumblr pairs: 5 of the 9 upscales, and among the kept, pair 163 at −50: its larger image is a lossless PNG (no JPEG trace) that the user keeps as the true version, `line_detail` (1.40) finds far more line detail in it than in the smaller q85 JPEG, and resdet nothing; ird shows strong resampling at several distances in it, as a picture exported smaller than its canvas does, so its hit at the smaller's size says resampled, not blown up from that file. Where it misses at the smaller's size it can show another source: pair 1098's larger image (1454 × 1303) shows resampling from 952 × 853, against the smaller's 477 × 440 (twice that would be 954 × 880). About 5 s per image (`ird_check.py`). No better than resdet as a mark, with false hits on genuine reductions; useful as a research tool for how a file was made.

**AI upscalers** (`upscale_grid` alongside: each illustration's smaller copy, 384 px on its shorter side, blown up 2× and 4× by waifu2x's CUNet with and without denoising, Real-ESRGAN `x4plus-anime` and `animevideov3`, Real-CUGAN; as PNG and q90) escape all three tests:

| Larger copy | `line_detail` | resdet at the smaller's size |
|---|---|---|
| genuine | 0.90–1.00 | none |
| waifu2x CUNet | 0.86–1.00 | none |
| Real-ESRGAN `animevideov3` | 0.88–1.11 | at 4× only, 0.56–0.57 |
| Real-ESRGAN `x4plus-anime`, Real-CUGAN | 0.98–1.26 | none |

The sharper ones come out over 1, sharper on the lines than a genuine larger copy, but real larger copies the user kept reach 1.63 against a soft smaller one, so "too sharp" is no rule either. Telling AI upscales needs another method; none of the published ones has a tool for stills.

**Smaller copies made by sharper filters** (`line_detail_kernels.py`, scored by `line_detail_kernels_score.py`; 600 pictures at their true resolution, 4,778 pairs, factors 1.25–4). The bar above was set with smaller copies made by the box filter line detail reduces with; real sites reduce with sharper ones (DeviantArt's `LQ` copies match a Lanczos reduction of the larger with half the box filter's error). With the box reduction and 0.865, smaller copies made by box, bilinear, bicubic or Lanczos leave 0–1 % of their genuine larger copies marked, and Lanczos upscales are found 84 %, bicubic 94–96 %, bilinear 99 %, nearest-neighbour 1 %. A smaller copy sharpened after its reduction (unsharp mask, radius 0.66) gets its genuine larger copy marked 99 % of the time under every reduction (box, bilinear, bicubic, Lanczos): to line detail it is an upscale. Measured instead against the smaller's own round trip (blown up by Lanczos-3 onto the larger's pixels at the pair's mapping, reduced back by the same box filter, so the box's softening and the smaller's own sharpness cancel), the made pairs separate cleanly: genuine larger copies of unsharpened smaller ones 1.10 and up at their 5th percentile, bilinear, bicubic and Lanczos upscales 1.00 and under at their 95th; at a bar of 1.02, 0.7 % of genuine copies marked and 99.9 % of upscales found, though sharpened smaller copies still 97 %. Built into the core (the patch is in the workspace's `Research\results\lower-quality\`), it fails the real labels: the Tumblr run's 9 confirmed upscales read 0.75–1.06 (5 over 1.02, so missed), its 11 kept larger copies 1.17 and up, where the box measure gives 0.56–0.84 and 0.98 and up, all 20 right. Real upscales are sharper than a Lanczos round trip, as sharpened or AI ones are, and sit where the made set put genuine copies; so the box measure stays. On the Deviant run's same-name pairs (unlabelled, every larger file a rebuild; the workspace's `Research\real-runs\deviant-same-name\`), the two agree on 42 marks; the round trip adds 25 `Workaround Originals` rebuilds the box measure leaves (0.87–1.03 on it) and drops 68 of the box measure's 89 marks on `Resampled` rebuilds, the kind the next paragraph finds blown up.

The Deviant rebuild the user judged (`LQ` 1600 × 1363 JPEG, rebuild 4736 × 4032 from DeviantArt's resampled windows) reads 0.82 on the box measure and 1.06 on the round trip. Its spectrum shows what neither says: across, its power falls from −2.6 dB at 0.75 of the `LQ`'s Nyquist frequency to −11 dB at it and −27 dB at 3 times it (against the 0.5–0.85 band), where a genuine larger copy declines gradually (Tumblr pair 163: −4.7 at it, −13.5 at twice it); and above that frequency it holds the least power beyond the `LQ`'s own Lanczos upscale of 20 labelled pairs (+6 dB against +8 to +17 dB in 1.1–1.4 times it). resdet's most confident width detection on it is 2000 (0.57, under the bar). So the rebuild was most likely blown up by DeviantArt's image server from about 2000 px wide, a quarter more than the `LQ`; the `LQ`'s hatching (2.4 px a stripe) breaks into moiré, the rebuild's is clean, and the user rightly sees the `LQ` as the lesser resolution. The ▲ was right that it is blown up and wrong to say from about the smaller's size: against a smaller copy reduced by a sharp filter, with detail near its resolution, a source a quarter larger read as the smaller's own; the tooltip and help say "the other's size or slightly larger", and that such a copy holds about the other's detail and may still be compressed better. The spectral excess does not separate the Tumblr pairs (upscales +8 to +13 dB too, as AI upscales add detail), so it is no rule either.

**The original size from one image alone** (a column of it, asked for on T68): resdet's most confident detection per axis (`-v 3`), with the JPEG block grid's echoes dropped in a JPEG (detections within 0.5 % of 1/8, 3/8, 5/8, 6/8 or 7/8 of its own width or height; without that, 7/8 is the top detection of most q75 files). On the made grid at a bar of 0.6: the right size (within 2 % on both axes) for 106 of the 120 PNG upscales; for about half the JPEG ones, since 2× and 4× sit on the grid's 4/8 and 2/8 and are lost; no detection on the 12 genuine copies. On the Tumblr run's 9 confirmed upscales: the source size for 3 (0.55–0.75); one width at about twice the smaller's, an intermediate step; 5 wrong or nothing. Genuine images the user kept show detections at 0.55–0.59, and one picture 0.87–0.93 at 512 × 512, unexplained. So real upscales, made through several steps and saves, are named too rarely, and at confidences genuine images also reach: no column. About 0.9 s per 1536 px image as resdet's own program. Within a pair, the smaller copy's size is the better estimate once the larger is marked blown up.

**On the made set** (T70: `made_upscale_set.py`, about 175,000 pictures from about 9,000 true-resolution originals, drawn, photographed, small and old web art; `single_scale.py` and `single_scale_score.py`, sizes right within 3 % on both axes; the targeted question within 2 %, among the three most confident detections per axis that `single_scale.py` keeps). Asked blind, resdet's top detection at a bar of 0.7 flags 4–5 % of pictures never resampled; 2 % at 0.8, 0.5 % at 0.9. At 0.7 it gives the right source size for 50–75 % of kernel upscales kept as PNG, 15–20 % of those saved as JPEG afterwards, and almost none made by an AI upscaler (waifu2x, Real-ESRGAN, Real-CUGAN: they leave no resampling grid). Asked about one given size (the pair's question), the false hits fall to about 0.3 % per question at 0.6 on both axes, and it names the source of 79 % of the PNG kernel upscales, 37 % of the JPEG ones, 3 % or less of the AI ones; resdet reports nothing under about 0.55. Exactly repeated columns and rows name a nearest-neighbour blow-up's source for about half of those kept as PNG, but flat areas make 10 % of pictures never resampled repeat as many. The other two estimators failed as written: the spectrum's steepest fall sits in a smooth kernel's transition band or the mirrored replica, not at the source's Nyquist frequency (size right for about 1 %), and the reduce-and-enlarge residual separates poorly and gives no usable size. So one image alone gives neither ▲ nor "original resolution" reliably, with AI upscales invisible to all of them; the targeted question is reliable enough to mark the smaller copy of a pair the larger was blown up from. In a group of copies, every larger copy can be asked (`single_scale_groups.py`): of two made from one source size (both axes, 0.6), either names it for 53 % of pairs where both were saved as JPEG afterwards and 95 % where one was, against 39 % and 66 % for one copy; asked the same relative size, either of two never-resampled pictures of one original hits 0.86 %, against 0.49 % for one.

### AI upscales, by a detector of their own

A detector for every kind of upscale finds a fifth to a third of the AI ones, because kernel and AI upscales spoil each other ([09](09-research-audit.md#learned-detectors-for-a-lossy-history-and-for-upscales)). `ai_upscale_detector.py` trains on AI upscales against pictures never blown up: 28,581 AI upscales of the made set by the four upscalers above, 14,000 native pictures and 14,000 reductions, one 320 px window each, half saved as JPEG; three folds by artist. Two detectors: a small network on frozen DINOv2 features (`dino-mlp`, needs a network runtime and in practice a GPU) and boosted trees on the 68 statistics the WebP hint reads (`hand-gbm`, which the core could compute). Share found where 1 % and 0.1 % of the pictures never blown up are flagged (report: the workspace's `Research\results\learned-detectors\ai-only\report.txt`):

| | dino-mlp | hand-gbm |
|---|---|---|
| all AI upscales | 84 / 54 % | 49 / 21 % |
| waifu2x | 77 / 52 | 48 / 17 |
| Real-ESRGAN x4plus-anime | 85 / 40 | 27 / 8 |
| Real-ESRGAN animevideov3 | 87 / 48 | 69 / 45 |
| Real-CUGAN | 97 / 79 | 55 / 18 |
| saved as PNG / as JPEG | 91 and 67 / 78 and 41 | 67 and 35 / 32 and 7 |
| enlarged under 1.9 times | 65 / 35 | 17 / 3 |
| kernel upscales (never trained on) | 9 / 1 | 22 / 5 |

* **An upscaler nobody trained on is found less often**, `dino-mlp` at 1 %: waifu2x 60 % instead of 77, x4plus-anime 46 instead of 85, animevideov3 60 instead of 87, Real-CUGAN 95 instead of 97. `hand-gbm`: 46, 10, 48 and 44 %. New upscalers appear all the time, so these are the figures to expect of real files.
* **On real pairs** (729 pictures of the real runs, whole pictures instead of one window) `dino-mlp` flags 44 at the 1 % limit and 11 at the 0.1 % one. Of 179 pairs of different size, the larger is flagged in 21 and in 8. Four of those pairs were looked at, the larger's own pixels beside the smaller blown up: all four have an AI upscale's lines, redrawn clean where the smaller has JPEG noise, and in one a grid's faint lines broken off. The nine upscales confirmed by eye in the first real run are not flagged; `resdet` or the line detail names them. `hand-gbm` flags 10 and none, one of the four among them: too weak to build from. The user's decisions say nothing here: in the run with most of the flagged pairs every deletion is of the second file.
* **In the program** (*Mark AI upscales*, off by default; in the View menu and Options > Defects): `dino-mlp` as `models\ai_upscale.onnx`, written by `ai_upscale_onnx.py` (the backbone and the three `cv` models averaged, half precision, 53 MB, not in git), run by the ONNX Runtime the restorer uses, on the graphics card and else on the processor (`AiUpscaleDetector.cs`). The core cuts the patches (`adUpscalePatches`: the grid `history_detector.py score` reads, at most 64), the program averages their scores. A red `AI` beside the image's size over 12.18 (the 0.1 % limit), an orange `AI?` over 5.51 (the 1 % one). No mark for a picture with a side under 224 px or over 64 megapixels.
  * Every picture of the results list is read in the background, those on screen first (`PictureMarks.cs`); the scores are kept while the program runs, not in the image database.
  * Its scores against the Python detector's (`picture_marks_check.ps1`): up to 0.25 apart on the graphics card, 0.05 on the processor, the same mark for all of 31 pictures, 14 of them marked. A picture takes about 0.1 s on the card and 3 s on the processor.
  * What the user finds with it is the next step: which marked pictures are no upscale, and which upscales go unmarked.
* **A small convolutional network from scratch** (colours and neighbour differences in) found 46 and 2 % on the one fold it was run on, after twelve minutes of training; `dino-mlp` trains in half a minute.

### A mark for "not blown up" from one picture alone (T70)

The user's `o`, "likely this picture's original resolution", cannot be told: a reduction and a picture drawn at that size look the same. *Not blown up* can, for some. The upscale detectors of [09](09-research-audit.md#learned-detectors-for-a-lossy-history-and-for-upscales), read from their low end: mark what scores under the limit that 1 % (or 5 %) of the made set's upscales of 1.4 times and more stay under (the workspace's `Research\results\learned-detectors\original_mark.py`; no new training).

| | Native pictures marked, PNG and JPEG | Upscales under 1.4 times marked | Real pairs: larger copies kept / deleted / the nine confirmed upscales |
|---|---|---|---|
| hand-gbm, 1 % | 54 and 55 % | 6 % | 30 / 6 / 0 % |
| hand-gbm, 5 % | 80 and 82 % | 21 % | 67 / 22 / 11 % |
| dino-mlp, 1 % | 76 and 72 % | 9 % | 52 / 15 / 0 % |
| dino-mlp, 5 % | 91 and 91 % | 31 % | 83 / 48 / 22 % |

`hand-gbm` at 1 % is what the program has (*Mark pictures not blown up*, off by default, the user's choice of the meaning): a green `o` beside the size of a picture that scores -1.828 or less. AI upscales get through it at 2.5 %, so `AI` and `AI?` take its place where they apply; and a picture with ▲ beside its smaller copy shows no `o`, since the pair measure sees more than one picture can.

The core scores a file on request (`adUpscaleScore`: the 68 statistics and the patches of the WebP hint, with trees of its own, `adUpscaleTraceModel.inl`, which `lossy_trace_export.py upscale` writes), about 4 ms a patch after decoding; nothing is stored in the image database. Checks: `lossy_trace_test/` (the port against Python), `picture_marks_check.ps1` (the marks' rules and scores), `ui_picture_marks_check.ps1` (list, preview, menu, options).

## How much a JPEG can be restored (T40)

**What a restored JPEG is worth.** The restorer is FBCNN held to the file's quantisation, as the program and `restore_folder.py` run it ([09 § Learned JPEG restorers](09-research-audit.md#learned-jpeg-restorers-held-to-the-files-quantisation)): it removes the blocks as jpegQS does and also brings back part of the detail. `qs_gain.py --make`, `--methods` and `--summary-methods` place each restored file on its own crop's plain-JPEG curve (the plain quality whose save reads the same) by four readings: SSIMULACRA2, the fine detail and blocks axes and `detail_kept.py`'s legible faint detail, all described below. Two sets: the four illustrations of the jpegQS study below (512 files, q20–95) and 40 pictures of the wide set, ten each drawn, photographed, old web art and small (1,060 files at q30, 50, 70, 85 and 90; the photographs' originals are JPEGs themselves, so they count at 50 % of their size and below). Tables, per kind and subsampling: the workspace's `Research\results\lower-quality\restorers-*.txt`.

The gain is a share of the way from the file's quality to 100, and by SSIMULACRA2 the share hardly moves with the quality: **restored worth ≈ q + s · (100 − q)**, with s about a half for a drawing and about a quarter for a photograph.

| s by SSIMULACRA2, every size | q30 | q50 | q70 | q85 | q90 |
|---|---|---|---|---|---|
| FBCNN, the four illustrations | 0.61 | 0.66 | 0.64 | 0.61 | top |
| FBCNN, drawn | 0.43 | 0.54 | 0.52 | 0.55 | top |
| FBCNN, old web art | 0.51 | 0.57 | 0.56 | 0.53 | 0.47 |
| FBCNN, small pictures | 0.28 | 0.42 | 0.39 | 0.32 | 0.33 |
| FBCNN, photographs | 0.23 | 0.30 | 0.29 | 0.24 | 0.24 |
| jpegQS `-q 3 -n 3`, the four illustrations | 0.04 | 0.19 | 0.22 | 0.26 | 0.24 |
| jpegQS, drawn | 0.03 | 0.16 | 0.17 | 0.21 | 0.22 |
| jpegQS, old web art | 0.14 | 0.28 | 0.28 | 0.27 | 0.27 |
| jpegQS, small pictures | 0.03 | 0.17 | 0.15 | 0.25 | 0.26 |
| jpegQS, photographs | −0.01 | −0.03 | −0.03 | −0.02 | −0.01 |

*top*: over half the files read above their curve's best point, a plain q95. That happens to 4:2:0 files: the restorer rebuilds the colour at full resolution, which no 4:2:0 JPEG has; on the 4:4:4 files alone the illustrations read 0.58 at q85 and the drawn pictures 0.44 and 0.43 at q85 and q90.

| Worth as a plain JPEG at full size (photographs at 50 %) | q30 | q50 | q70 | q85 | q90 |
|---|---|---|---|---|---|
| FBCNN by SSIMULACRA2: drawn / old web art / small / photographs | 64 / 67 / 55 / 46 | 77 / 81 / 72 / 64 | 85 / 88 / 82 / 78 | 93 / 93 / 90 / 88 | >95 / >95 / 93 / 92 |
| FBCNN by fine detail | 70 / 69 / 49 / 53 | 77 / 76 / 64 / 66 | 83 / 82 / 76 / 76 | 89 / 89 / 86 / 86 | 92 / 92 / 90 / 91 |
| FBCNN by legible faint detail | 76 / 46 / 36 / 32 | 84 / 66 / 70 / 50 | 89 / 85 / 79 / 68 | 92 / 91 / 87 / 84 | 94 / >95 / 91 / 89 |
| jpegQS by SSIMULACRA2 | 33 / 41 / 35 / 29 | 58 / 66 / 66 / 48 | 74 / 79 / 76 / 69 | 89 / 89 / 90 / 85 | 92 / 93 / 93 / 90 |
| jpegQS by fine detail | 49 / 37 / 35 / 28 | 66 / 57 / 62 / 43 | 77 / 73 / 79 / 64 | 86 / 85 / 91 / 81 | 90 / 90 / >95 / 87 |

* **The detail comes back in part, less as the quality rises.** By the fine detail axis FBCNN's share on the drawn pictures falls from 0.59 at q30 to 0.44 at q70, 0.29 at q85 and 0.16 at q90 (photographs: 0.32, 0.21, 0.09, 0.05): a stronger compression leaves more to bring back. Legible faint detail returns on drawings (0.63–0.70 of the way up to q85) and not on photographs (0.10 or less). jpegQS brings back none on any kind (fine detail −0.22 to 0.15 of the way).
* **The blocks go either way**: like a plain q88's or better after FBCNN at every quality, past the curve's best after jpegQS.
* **Worse than not restoring is rare for FBCNN**: of the 1,060 wide files it reads below the plain decoding by SSIMULACRA2 in 52 and by Butteraugli in 26 (jpegQS: 256 and 329, of them 167 and 183 among the 300 photograph files); of the 512 illustration files in 0 and 6 (jpegQS 6 and 107).
* **Held or free makes no difference to the worth**: FBCNN without the projection reads within 4 quality points of the held one on every reading, and is worse than the plain decoding more often (15 and 30 of 512).
* **SwinIR** (its q10–40 models) is ahead of FBCNN on strongly compressed files only, and behind from about q60 up: *The restorers ranked*, below. On fine detail it leads at q20–50 (illustrations 81 / 85 / 89 against 76 / 82 / 86 at q20, 30 and 50; drawn 77 / 82 against 70 / 77 at q30 and q50), it is a little behind on legible faint detail from q50 up, and it is worse than the plain decoding in 3 of the wide set's 318 files in 4:2:0 at q30–70 and none of 192 illustration files. It takes ten to twenty seconds for a megapixel and has no model above q40.
* **Between two JPEGs nothing changes**: both can be restored and the worth rises with the quality, so the better file stays the better one. It matters against a format nothing restores (WebP, AVIF, HEIC, [below](#other-lossy-formats-t40a)): a drawing's q70 JPEG is worth about a q85 once restored, a photograph's about a q78.

**The restorers ranked**: SwinIR (slowest) ≈ FBCNN ⋙ jpegQS ≥ the other methods without a network (jpeg2png, knusperli). ≈: SwinIR is ahead below about q60, FBCNN from about q70 up. Both networks held to the file's quantisation, each file's result as the quality of a plain 4:4:4 JPEG by SSIMULACRA2 (never under the file's own worth), on the 895 files both were run on: every q30 and q50 file of the two sets above (44 pictures), and part of those from q70 up (`restorable.py fit` prints the table).

| Quality, chroma layout | Files | Share of the way to 100: FBCNN | SwinIR | SwinIR's result is worth more by (median; 10th to 90th percentile) | SwinIR ahead by over half a point in |
|---|---|---|---|---|---|
| q30, 4:2:0 | 122 | 0.27 | 0.41 | 3.1 (0.6 to 9.2) | 92 % |
| q30, 4:4:4 | 122 | 0.40 | 0.47 | 2.1 (0.2 to 7.1) | 81 % |
| q50, 4:2:0 | 122 | 0.41 | 0.49 | 1.5 (−0.7 to 7.7) | 70 % |
| q50, 4:4:4 | 122 | 0.49 | 0.52 | 0.1 (−1.7 to 4.1) | 38 % |
| q70, 4:2:0 | 122 | 0.33 | 0.31 | −1.6 (−4.9 to 2.5) | 20 % |
| q70, 4:4:4 | 70 | 0.49 | 0.39 | −2.2 (−4.1 to −0.4) | 0 % |
| q85, 4:2:0 | 54 | 0.14 | 0.04 | −2.4 (−4.2 to 0.1) | 7 % |
| q85, 4:4:4 | 54 | 0.38 | 0.20 | −2.1 (−3.7 to 0.0) | 4 % |
| q90, 4:2:0 | 54 | 0.10 | −0.08 | −1.8 (−3.6 to −0.1) | 0 % |
| q90, 4:4:4 | 53 | 0.33 | 0.12 | −1.5 (−6.1 to 0.0) | 0 % |

So the better of the two per file is SwinIR for a strongly compressed file and FBCNN for the rest, which is most real files (q85 and q90, *Real files* below). jpegQS's share is a third of FBCNN's on a drawing and nothing on a photograph (the first table), and jpeg2png lost to it in the user's blind trials (below).

### The estimate in the program (the Restore column, S6)

The Restore column shows, for each JPEG, what the file is worth once restored by the better of FBCNN and SwinIR: one number on the scale of a plain 4:4:4 JPEG's quality (`q83` beside a Quality of `q70`), estimated from the file alone when it is first read, without decoding or restoring it. With it come the bounds that worth lies between for nine files in ten, and what a file with fewer colour samples than brightness samples is worth as it is; all four are kept in the file's database record (`restoredQuality`, `restoredLow`, `restoredHigh`, `ownQuality`).

* **It needs to tell high recoverability from low, not a drawing from a photograph** (the user's point). The share of the way to 100 that restoring brings ranges from nothing to nearly all between files of one quality, and the kind of picture is only one reason: a drawing of flat colour and hard lines restores well, one with screentone or paper grain does not, a smooth photograph better than a busy one, and a small picture less than a large one of the same content.
* **What is read** (`adRestorable.cpp`; `restorable.py features` computes the same from `jpegcoef`'s reading, and the two give the same figures on every file compared): 30 figures from the stored coefficients, without decoding.
  * Of the brightness, with the plane an exact inverse transform gives: the table's mean step, the chroma layout and the picture's shorter side; how many coefficients are zero, how many blocks hold nothing but their mean, how much of what is left lies in the high frequencies and how large it is; the share of ±1 among the nonzero coefficients, and how many nonzero ones a block has, typically and at the upper end; the shares of blocks that are smooth, busy, or textured (many small coefficients, none dominating), and the blocks' typical and upper energy; and of the steps between neighbouring pixels the flat share, the mean, how much of their mass the strongest twentieth holds (sharp edges on a calm ground) and the share of mid-size ones (texture), with the median Laplacian (noise).
  * Of the two colour planes, as their mean (nothing for a grey picture): the table's step, the shares of zero coefficients and of blocks without detail, the blocks' typical and upper energy, the share of blocks with an edge, how much the blocks' means differ, and, from how often each frequency is zero, an estimate of what its step cost (the error, and the share of the plane's energy that fell to zero).
* **The model**: for each of the four answers the mean of two machine-learned ones (and trees alone for the own worth of a 4:4:4 file whose table is not libjpeg's), written by `restorable.py fit --model` as tables the core compiles (`adRestorableModel.inc`, never edited by hand; the tool reads the file back and refuses it unless the tables answer as the fitted models do). One is a set of gradient-boosted trees (300 of depth 3, scikit-learn), one set per answer; the other a small network (`restorable_net.py`: a perceptron with layers of 96, 64, 32 and 4 units, SiLU, its inputs held to the range of the fitted files) that gives all four at once; why both: [Trees and a small network](#trees-and-a-small-network).
  * The worth restored, fitted to the measured share (worth − q) / (100 − q) with an absolute loss; the core gives q + share · (100 − q), rounded, between 1 and 100.
  * Its bounds, fitted to the 5th and the 95th percentile of the same share, then moved 1.15 times as far from the estimate (`WIDER`): as fitted they hold the measured worth for 88 % of the files left out, so moved for 91 %.
  * A subsampled file's own worth, fitted to (own worth − q) / q on the files with fewer colour samples (`restorable.py fit`), and given by the core for 4:2:0, 4:2:2, 4:4:0 and 4:1:1 files.
* **The measured worth** is the better of FBCNN and SwinIR, per file, read off the same crop's plain 4:4:4 JPEGs from q5 to q100, so a file can be placed under q20 and over q95. The files, 30,285 of 582 pictures, FBCNN run on every one:
  * 16,846 of 436 pictures: the four illustrations, 104 drawn pictures, 72 photographs, 70 pieces of old web art, 66 of pixel art, 60 manga pages and 60 small pictures, saved by libjpeg-turbo in 4:2:0 and 4:4:4 at up to four sizes and at 16 qualities from q20 to q95 (q30, 50, 70, 85 and 90 for the first 179 pictures, with further qualities drawn per crop; four qualities drawn per crop for the 257 added later), each a crop of at most 1024 px a side.
  * 12,451 of the same crops saved by other encoders and in other layouts ([below](#other-encoders-and-layouts-t107)).
  * 988 of 146 further pictures: 848 at full size, 140 of the 1024 px centres of 28 of them ([Whole pictures](#whole-pictures)).
  * SwinIR ran on 6,513 of them, most at q50 and under, where alone it is ahead of FBCNN. A file it was not run on is given the median of what it adds at that quality and layout, interpolated between the qualities measured: 1.3 to 3.6 points up to q45 in 4:2:0 and 1.0 to 2.6 in 4:4:4, 2.1 and 0.7 at q50, nothing from q60.
* **A large picture is read in bands**: 32 bands of 4 block rows spread evenly from top to bottom once it has more than 128 block rows, the colour planes in bands of their own, since what the figures measure is the same all over most pictures; on 20 large files the worth differed from the whole picture's by 1 at most. The estimate takes about 125 ms for a 25-megapixel JPEG on one thread, beside the second or so its decoding takes; the colour planes' figures and the three further sets of trees add nothing a search of 24 such files shows (9.5 s with the estimate and 6.5 s without it on one thread, with them and without), and the network is some eleven thousand multiplications a file.

| Error of the worth restored, in quality points (leaving whole pictures out, 30,285 files) | Median | 90th percentile | 99th | 15 or more off |
|---|---|---|---|---|
| The file's own quality, as if nothing were restored | 11.5 | 35.7 | 54.7 | 40.7 % |
| One share per quality, whatever the picture | 4.5 | 19.8 | 44.0 | 15.9 % |
| The trees alone | 2.6 | 13.1 | 36.6 | 8.1 % |
| The network alone | 2.2 | 11.8 | 35.8 | 6.7 % |
| **The estimate, both averaged** | **2.3** | **11.7** | 34.2 | **6.5 %** |
| at q20 / q30 / q50 / q70 / q85 / q90 / q95 | 4.8 / 5.8 / 4.2 / 2.5 / 1.3 / 0.9 / 0.5 | 16.2 / 18.1 / 14.2 / 9.8 / 5.1 / 3.6 / 2.4 | 41.5 / 41.9 / 33.7 / 37.3 / 25.9 / 16.4 / 11.5 | 11.5 / 13.9 / 9.2 / 4.6 / 2.1 / 1.2 / 0.5 % |
| 4:2:0 / 4:4:4 / 4:2:2 / 4:4:0 / 4:1:1 | 2.8 / 1.8 / 2.5 / 2.8 / 3.9 | 12.7 / 10.2 / 11.8 / 12.9 / 18.7 | 37.1 / 31.0 / 32.9 / 33.7 / 41.2 | 7.4 / 5.3 / 6.4 / 7.9 / 13.6 % |
| drawn / photographs / old web art / small / manga / pixel art | 1.7 / 1.8 / 3.1 / 3.5 / 2.4 / 3.9 | 7.9 / 7.7 / 14.1 / 17.5 / 12.3 / 20.1 | 24.6 / 17.5 / 35.9 / 39.0 / 35.8 / 48.2 | 2.6 / 1.7 / 9.0 / 13.2 / 7.1 / 15.2 % |

* **On pictures it never saw** every line of the table already stands: each picture's files are estimated by models fitted without that picture. A harder test, 1,078 files of pictures and of quantisation tables that no fitted file had: within 1.0 for half, 5.2 or more off for one in ten (the trees alone 1.1 and 5.5, the network 1.1 and 5.3). The tables the program carries are fitted on all 582 pictures.
* **High from low**: the estimated and the measured share have a rank correlation of 0.79 (0.73 to 0.79 within one quality), and the files the estimate puts in its lowest third measured a median share of 0.05, the middle third 0.31, the highest 0.54 (at q90: 0.00, 0.22, 0.43). So it separates the files that restore well from those that do not, and is no fine measure between two that are close.
* **The bounds say how far the estimate can be trusted for the file.** Leaving pictures out, they hold the measured worth for 90.7 % of the files, and lie 15 apart for the typical file and 39 or more for one in ten. Where they lie under 10 apart (10,186 files) the estimate is within 0.9 for half the files and 0.6 % are 15 or more off; from 10 to 24 apart (11,233) it is within 2.6 and 2.2 % are; from 25 apart (8,866) within 6.7 and 18.7 % are.
  * **In the cell**: a figure whose bounds lie 25 or more apart ends in a question mark (`q70?`).
  * **In the mark** (red, the worse of the pair): the file whose upper bound lies under the other's lower bound (`CoreImageInfo.WorseRestored`). A file without an estimate (a WebP, AVIF, HEIC or JPEG XL, which nothing restores; a JPEG re-saved from a stronger one) is compared by the JPEG quality it equals as it is, 10 points either side of it, and its cell then shows that figure (`~q63`). A JPEG stays under a lossless file whatever its figure.
  * **Against one margin of 15 points for every file**: on the measured files beside a file of another format at every quality (its own figure taken as off by 10 either way for nine files in ten), the margin made 5,004,089 marks and named the wrong file in 1.32 % of them, the bounds 4,048,570 and 0.38 %; between two JPEGs of one crop (314,003 pairs), 149,837 marks with 0.73 % wrong against 142,288 with 0.17 %. On the real runs' 279 pairs of two JPEGs with a figure each (`real_pair_marks.py`), the margin marks 5; the bounds mark 50, those 5 among them. Two of the 784 real files with a figure read as unsure.
* **A subsampled file's own worth** (the second estimate) is what the Quality column's mark counts the file as beside a JPEG of another layout (T76), in place of 3 or 6 points off every file: `q90 4:2:0≈q78` beside `q88 4:4:4`. Leaving pictures out over 15,817 files of 4:2:0, 4:2:2, 4:4:0 and 4:1:1, it is within 1.5 points of the measured own worth for half and 8.6 or more off for one in ten, where the fixed points are within 4.0 and 15.3; beside a 4:4:4 file 5 to 20 points lower (48,252 pairs) it names the right file as the worse in 92.3 %, the fixed points in 77.2 %. Of the measured files' pairs the two rules mark differently (18,910, listed in the workspace's `Research\results\lower-quality\quality-mark-pairs.tsv`), 13,500 have files 2 or more apart in truth: the fixed points had 2,357 of them right, the estimate has 10,298. On the real runs' 55 pairs of a 4:2:0 and a 4:4:4 JPEG no mark changes: the real 4:2:0 files are of high quality, and their own worth lies a few points under their number.
  * The worth restored is never shown under it, and it is never over the file's number. A 4:4:4 file's is its number where the table is libjpeg's, and a grey file's always; where a 4:4:4 file's table is another, a third set of trees gives it, which may say more than the number ([below](#other-encoders-and-layouts-t107)).
  * Per layout, half the files within and one in ten off by at least: 4:2:0 1.6 and 8.6 (the fixed points 4.3 and 15.3), 4:2:2 0.8 and 5.3 (2.3 and 9.2), 4:4:0 0.9 and 5.0 (2.4 and 9.6), 4:1:1 3.0 and 13.3 (6.0 and 26.1). Where the estimate is not used, the fixed points stay (3 for 4:2:2 and 4:4:0, 6 for 4:2:0 and 4:1:1): a JPEG re-saved from a stronger one, and any file while *Find JPEG and WebP re-encodes* is off.
  * A margin between the two figures was tried and left out: beside a 4:4:4 file at every quality, marking only from 3 apart removes about 4,200 of 16,300 wrong marks and leaves 6,200 more pairs unmarked whose files are 5 or more apart in truth.
* **Where it is weak**: low qualities (11 to 14 % of the files at q20 to q45 are 15 or more off), pixel art and small pictures (15 % and 13 %), files of guetzli and jpegli ([Other encoders and layouts](#other-encoders-and-layouts-t107)); the worst single file is 95 off (a manga page at q45, 4:2:0). The worth is SSIMULACRA2's reading, and by fine detail a restored file gains less than by it from q85 up (the bullets above); by Butteraugli a small picture's 4:2:0 loss is larger than SSIMULACRA2 has it ([09](09-research-audit.md#chroma-layout-in-the-better-copy-rule)).
* **Tried for the worth restored and left out**, on the libjpeg-turbo files with the trees alone (median 2.8, 90th percentile 12.5): a squared loss (median 3.2, the 90th percentile level, the 99th 33.0 against 35.4); a forest, extra trees, histogram boosting and deeper trees (within a few percent of one another); and readings of the restored picture itself, which bring the median to 2.5 at the cost of restoring every file ([S12](../tasks.md)). Other networks and larger trees: [Trees and a small network](#trees-and-a-small-network).
* **What gets no figure** (the cell is empty): a file that is not a JPEG; a JPEG that is not 8-bit grey or YCbCr with the brightness at full size; a JPEG re-saved from a stronger one (`q50 in q90`), whose earlier damage no restorer undoes; and any JPEG while *Find JPEG and WebP re-encodes* is off, the option that has the files' coefficients read. A JPEG kept in a JPEG XL file with its reconstruction data gets the figure of that JPEG.
* **A database written before** gets the four figures for each JPEG from its header and coefficients at the next search, without decoding the pixels again (as the AVIF kind and the JPEG XL reading; a record whose file turns out lossless there has its pixels read for the lossy trace). The tables then equal a fresh search's.
* **Checks**: `restorable.py check` compares the built core's four figures (`core_search.py --images`) with the tool's on a folder of JPEGs (made files of every encoder and layout, the web sample, and whole pictures large enough to be read in bands), and fails with any one of the trees' five tables, the network's or the bounds' factor changed; `quality_labels.ps1` holds the cells and both marks, and fails with the unsure limit, the spread and the comparison altered, or with the own worth ignored; `struct_sizes.ps1` the exported struct; the cells, the question mark and the marks were looked at in the running program.

Left: the exact figure from the restored picture (S12).

### Other encoders and layouts (T107)

The measured crops above saved again with what the first set lacked (`plan/tools/jpeg_encoders.py`, its encoders built in a container from `jpeg_encoders/Dockerfile`; a fixed draw of kinds and settings per crop): 4:2:2 by Pillow, 4:4:0 and 4:1:1 by libjpeg-turbo's cjpeg, 4:2:0 and 4:4:4 by mozjpeg 4.1.5, jpegli and ffmpeg's mjpeg, 4:4:4 by guetzli (crops up to 256 px), and both layouts with table pairs real files carry (`jpeg_tables.tsv`): 9,694 files in a first batch, 2,798 with 69 table pairs added from the web sample in a second. Each is measured as the first set was. The web sample (the workspace's `Research\set-web-jpeg\`: 944 Danbooru JPEGs, two per source site and year, the gallery-dl research folder's way of sampling) says which of these matter: libjpeg's standard tables 448 files, Photoshop 350, other programs 133, mozjpeg 11, ffmpeg 2, jpegli none; 590 in 4:4:4, 310 in 4:2:0, 17 in 4:2:2; their median quality q90 to q94 by kind of encoder.

**The quality number of a table that is not libjpeg's** (`adCompression.cpp` `GetJpegQuality`, `plan/tools/jpeg_number.py` its twin): the standard table nearest by the 64 steps each weighted by 1 / the standard step, rather than by their plain sum, which weighs the high frequencies most where a step costs least; and mozjpeg's default table (scaled as libjpeg scales its own, its 16-bit tables included) is recognised and given the median worth its files measure at that quality (`MOZ_WORTH`). How far the number lies from what a 4:4:4 file measures (`jpeg_number.py worth`, median and 90th percentile, against the plain sum's): ffmpeg 3.7 and 10.4 (7.0, 16.0), mozjpeg 2.5 and 15.8 (7.8, 17.5), jpegli 10.8 and 31.5 (18.9, 40.4), guetzli 16.8 and 48.4 (22.5, 58.1), real programs' tables 0.7 and 4.1 (0.8, 5.0; 3,277 files). Powers of the weight from 0.5 to 1.5, log distances, sums of the first steps in zigzag order and a median ratio did no better on the real tables. The number of most non-standard tables moves by a point or two, so `FILE_VERSION` 19 reads such JPEGs' records again from the file.

**A subsampled file's own worth**, the second answer of the estimate, holds for every layout ([above](#the-estimate-in-the-program-the-restore-column-s6) has the figures per layout), so the core gives it for each with a half or a quarter of the colour samples. Per encoder, against the fixed points: libjpeg-turbo's 4:2:0 files 1.2 median and 7.5 at the 90th percentile (4.2 and 15.7), mozjpeg 2.8 and 10.2 (4.3 and 14.4), ffmpeg 3.1 and 10.7 (5.0 and 15.9), jpegli 3.4 and 12.2 (6.1 and 23.0), real programs' tables 2.6 and 10.2 (4.8 and 12.6).

**The worth restored on these files**, pictures left out, median and 90th percentile, beside the median of trees fitted on libjpeg-turbo's 4:2:0 and 4:4:4 files alone, on the first batch:

| Encoder | Files | The estimate | Trees fitted without them |
|---|---|---|---|
| libjpeg-turbo, 4:2:0 and 4:4:4 | 16,846 | 2.6 and 11.5 | 2.8 |
| libjpeg-turbo and Pillow, 4:2:2, 4:4:0, 4:1:1 | 2,798 | 2.9 and 13.9 | 3.2 |
| real programs' tables | 5,307 | 0.9 and 4.5 | 1.2 |
| ffmpeg | 1,399 | 3.8 and 14.0 | 5.2 |
| mozjpeg | 1,399 | 4.3 and 18.2 | 8.0 |
| jpegli | 1,399 | 4.8 and 19.3 | 10.8 |
| guetzli | 149 | 10.1 and 30.3 | 13.8 |

**Tried and left out:**

* *Bounds for the own worth*, so that the Quality mark could leave a pair unmarked where the estimate is unsure, as the Restore mark does (the workspace's `Research\results\lower-quality\own-worth-bounds.txt`): over the 4:2:0 files against 4:4:4 ones at every quality, marking on any difference names the wrong file in 1.96 % of 833,877 marks and leaves 1,434 pairs 5 or more apart unmarked; the 25 % and 75 % bounds 1.15 % of 799,030 and 16,212 unmarked; the 5 % and 95 % bounds 0.67 % of 733,937 and 55,528 unmarked. Fewer wrong marks for many more missed ones: the same verdict as the fixed margin above.
* *Inputs that tell the encoder apart* (the table's shape as ratios of its bands, how the small coefficients are spread, a dead zone): fitted with the files of those encoders they help them (own worth of jpegli's 4:2:0 files 3.9 to 3.7, its worth restored 6.2 to 5.2, guetzli's 9.1 to 5.7), change nothing for libjpeg's, and do worse on table pairs no fitted file had (with the table's shape, the worth restored is 15 or more off for 2.4 % of those files against 1.6 %; the workspace's `Research\results\lower-quality\restored-extra-inputs.txt`).

**Why jpegli's and guetzli's files stay the worst estimated**, and what would help (the workspace's `Research\results\lower-quality\encoder_floor.py` and `encoder_flag.py`, with their outputs beside them): not knowing the encoder costs little. Told which one made each file, the trees go from 6.2 and 23.3 off to 5.4 and 19.7 for jpegli and from 10.9 and 31.4 to 10.0 and 30.3 for guetzli (median and 90th percentile). The cause is the 4:4:4 file's quality number, read from its table and used as the least a restored file can be worth. These encoders write coarse tables and spend the bits otherwise, so that number is over what the file is worth in 92 % of jpegli's 4:4:4 files (by 10.8 at the median) and 97 % of guetzli's (by 16.8).

One fit for all the 4:4:4 files whose table is not libjpeg's, from the 30 figures and the table's number, pictures left out; median and 90th percentile off:

| 4:4:4 files | What the file is worth: the table's number | … the trees | Worth restored now | … with the trees' worth as the least instead |
|---|---|---|---|---|
| jpegli (665) | 10.9 and 32.4 | 2.7 and 14.8 | 5.1 and 20.4 | 4.6 and 17.4 |
| guetzli (149) | 16.8 and 48.4 | 7.0 and 37.6 | 10.6 and 31.0 | 6.4 and 26.0 |
| mozjpeg (740) | 2.5 and 16.6 | 2.4 and 15.7 | 4.6 and 17.3 | 4.7 and 17.3 |
| ffmpeg (720) | 3.8 and 10.8 | 2.2 and 8.2 | 3.5 and 13.9 | 3.3 and 13.5 |
| real programs' tables (3,277) | 0.7 and 4.2 | 0.4 and 2.3 | 0.7 and 2.9 | 0.6 and 2.7 |

So trees answer what a 4:4:4 file is worth where its table is not libjpeg's, as they do for subsampled files (`RESTORABLE_WHOLE`, fitted by `restorable.py whole` on 5,551 files; a grey file and one with libjpeg's own table keep their number). It holds for encoders in the fit only: with an encoder's files left out, the trees do little better than the table's number (jpegli 10.1 instead of 10.9 at the median) or worse (guetzli 19.0 instead of 16.8, mozjpeg 9.3 instead of 2.5).

As built, with the estimate of the worth restored as it was and only its least changed, pictures left out, median and 90th percentile off (the workspace's `Research\results\lower-quality\encoder_whole.py`): the own worth 2.8 and 17.0 for jpegli, 7.5 and 40.2 for guetzli, 2.4 and 14.2 for mozjpeg, 2.6 and 8.7 for ffmpeg, 0.6 and 2.5 for real programs' tables, each better than the number; the worth restored 4.0 and 17.1 for jpegli (4.7 and 20.9 before), 6.9 and 24.3 for guetzli (10.1 and 30.3), the others as before or a tenth better. None of the web sample's 944 files is from jpegli or guetzli, so the gain is for files still to come.

#### Trees and a small network

Whether a neural approach beats the trees (themselves machine learning): on the same 30 figures a small network does, by a little. Its mean with the trees is level with it (the table of errors above; on the pictures and tables no fitted file had, a hair better in the tail) and was taken as the safer of the two, not for a gain: both miss mostly on the same files (their errors correlate at 0.87), so what limits the estimate is what the 30 figures tell, not the kind of model. A first comparison on the libjpeg-turbo files, fitted on 179 pictures and tested on the 257 others (scripts and tables: the workspace's `Research\results\lower-quality\neural-estimator\`):

| | Median | 90th percentile | 15 or more off |
|---|---|---|---|
| The trees (300 of depth 3) | 3.3 | 14.2 | 9.0 % |
| Trees with a Huber loss, 1,000 of depth 4 | 3.0 | 13.5 | 8.4 % |
| A multilayer perceptron on the same 30 figures, five runs averaged | 2.8 | 12.3 | 7.6 % |
| The perceptron with a coefficient network's estimate as a further input | 2.6 | 11.9 to 12.1 | 7.1 % |
| A network on the stored coefficients alone | 3.3 to 3.5 | 14.5 to 15.1 | 9.3 to 10.1 % |
| A network on the decoded pixels | 4.6 | 18.8 | 15.2 % |

The coefficient network takes 170 ms on eight threads, 560 ms on one, for a 1024 px picture, against nothing measurable for the perceptron, so the gain of 0.2 from adding it is not worth its cost.

On the files of every encoder and layout, pictures left out in the same 20 folds (`Research\results\lower-quality\trees-and-network\`), the variations tried beside the mean of the trees and one perceptron made no difference worth their size: the own worth weighted four times as much in the network's loss, a network of 128 and 64 units, deeper ones, three networks of different seeds averaged. Larger histogram trees averaged with the network gain most (median 2.2, 90th percentile 11.4) for tables of several megabytes.

#### Whole pictures

The crops the estimate was first fitted on are at most 1024 px a side, and most real files are larger. `whole_pictures.py` measures pictures no fitted file came from at full size: 118 reduced to a shorter side of 1100 to 3200 px, six JPEGs each; before them 28 of about 1500 to 3000 px, whole and as their own 1024 px centre. A fit on the crops alone holds up on them: within 1.4 for half the 848 whole files, 5.5 or more off for one in ten, the bounds holding 91 %. (The first 28 alone had suggested otherwise, 80 % held and 9.0 for one in ten; the 118 have 94 % and 5.1.) With the whole pictures in the fit, tested on pictures left out: 1.1 and 5.3, 94 % held, the centres unchanged. A whole picture costs the restorers what dozens of crops do, so there are few, and each counts three times (`LARGE_COUNTS`); once or six times is level within the noise. FBCNN alone was run on them, SwinIR's lead at q50 and under filled in as elsewhere.

### The jpegQS study and the measures

The study of jpegQS, the restorer that needs no network, and of the measures used above.

`qs_gain.py`: each illustration reduced to 100, 50, 25 and 12 %, a central crop of at most 1024 px, saved by libjpeg-turbo at q20–95 in 4:2:0 and 4:4:4, then jpegQS (`-q 3` and `-q 6`, 3 iterations); SSIMULACRA2 and Butteraugli's 3-norm against the crop before JPEG (512 files).

* `-q 6` beats `-q 3` (median gain 3.6 SSIMULACRA2 points against 2.7). By SSIMULACRA2 it makes 6 of the 512 files worse, by Butteraugli 75: it smooths, and Butteraugli counts lost texture. The user's eye ranks them the other way (*Which jpegQS setting*, below).
* The gain is largest at middle qualities and falls at the top: at full size about 4.5 points from q20 to q60, 2.4 at q75, 0.7 at q90, 0.1 at q95. Smaller copies keep more of it at high qualities (at 12 %: 3.3 at q85, 2.5 at q90).
* Read as the plain-JPEG quality the result is worth (the quality whose plain save scores as high), it depends on the file's quality alone, within a few points over size and subsampling:

| File's quality | 20 | 30 | 40 | 50 | 60 | 70 | 75 | 80 | 85 | 90 |
|---|---|---|---|---|---|---|---|---|---|---|
| with jpegQS -q 6, about | 22–23 | 33–35 | 46–50 | 58–64 | 67–72 | 76–78 | 80–82 | 85–86 | 88–90 | 91–93 |
| with jpegQS -q 3, about | 20–22 | 31–34 | 43–48 | 54–62 | 65–70 | 75–77 | 79–83 | 84–87 | 87–90 | 92–93 |

**Two axes, not one** (the user's visual check, 2026-11-28, on q50 + jpegQS against plain q62 and q70, at full size and at 25 %): jpegQS removes most of the blocks, which makes it look far better than q62 and q70, but it does not bring back the thin lines and small detail strong compression blurs, which q70 keeps better (blush lines, thin hair ends on the 25 % copy). So a picture with little fine detail comes out much closer to its original than q70, one with much fine detail less so. `qs_gain.py --axes` measures the two separately: **fine detail**, the Laplacian's error on the original's strongest Laplacian pixels (its top 5 %, over the original's own there), and **blocks**, how much more the picture jumps across the 8 px block edges than inside the blocks, beyond the original's own; each restored file is then placed on each axis's plain-JPEG curve (512 files, the median over the four pictures and both subsamplings):

| File's quality | 30 | 50 | 70 | 85 | 90 |
|---|---|---|---|---|---|
| jpegQS -q 6: detail like, at 100 / 25 / 12 % | 45 / 36 / 39 | 57 / 56 / 61 | 72 / 74 / 74 | 86 / 86 / 86 | 90 / 91 / 90 |
| jpegQS -q 6: blocks like, at 100 / 25 / 12 % | 93 / 88 / 88 | 100 / 97 / 90 | 100 / 97 / 97 | 95 / 97 / 100 | 94 / 94 / 97 |
| jpegQS -q 3: detail like, at 100 / 25 / 12 % | 39 / 34 / 35 | 49 / 53 / 57 | 66 / 71 / 72 | 84 / 85 / 85 | 89 / 90 / 90 |
| jpegQS -q 3: blocks like, at 100 / 25 / 12 % | 100 / 100 / 100 | 100 / 100 / 100 | 100 / 100 / 100 | 100 / 100 / 100 | 100 / 100 / 100 |
| jpeg2png: detail like, at 100 / 25 / 12 % | 44 / 28 / 28 | 63 / 45 / 44 | 76 / 64 / 64 | 86 / 79 / 80 | 89 / 84 / 84 |
| jpeg2png: blocks like, at 100 / 25 / 12 % | 100 / 90 / 86 | 100 / 91 / 86 | 100 / 92 / 87 | 100 / 94 / 89 | 100 / 96 / 89 |

So jpegQS's restoration is of the blocks: whatever the file's quality, they end up like a plain q88–100's, while the detail stays within a few points of the file's own quality (more at low qualities and small sizes). `-q 3` (`--level 3`) goes further on the blocks, like a q100's at every quality and size, and keeps a little less of the detail, a few points under the file's own quality at q30–60 on the full-size pictures. With jpegQS, "restorable to" is then two numbers, both read from the file's quality alone: the blocks of about a q90 or better, the detail of about the file's own quality. With `-q 3 -n 3`, the setting the user's eye prefers, read them off its rows.

**jpeg2png against jpegQS** (`qs_gain.py --axes --jpeg2png`, about 2 s per file): on the full-size illustrations jpeg2png is ahead on both axes and by SSIMULACRA2 (by 1.4 to 13 points on the four pictures at q30-85, 4:2:0), as its README says it is made for drawings; on the reduced copies it smooths the fine detail away, below even the plain JPEG's (q50 at 25 %: like a q45), where jpegQS keeps it (per-file figures, SSIMULACRA2 and Butteraugli included: the workspace's `Research\results\lower-quality\jpeg2png.txt`). The user's second visual check (q50, the same three regions): on the full-size region with few small details jpeg2png wins by a little; on the 25 % copy and on the detailed full-size region jpegQS does, as jpeg2png is blurrier, losing more of the detail, though it removes a little more of the compression. A colour shift the user first saw in flat areas was the other way round: sampled on a character's pale hair, the original's `f4f6f9` stays `f4f5f9` in jpeg2png and becomes `f6f5fa` in jpegQS; over each flat region of the three originals, too, jpeg2png moves the mean colour no more than jpegQS does (a median 0.63–0.95 ΔE against 0.73–1.22). SSIMULACRA2 ranks jpeg2png far ahead on the full-size pictures' central crops, which are mostly flat. The user's blind comparison settles it on detailed regions: the busiest region of two pictures at 100, 50 and 25 %, q50-80, each restored by both, judged unzoomed and in random order. jpegQS was preferred in 16 trials, jpeg2png in 5 (one picture's full-size region at q50-70, and two reduced copies at q50), and 3 were equal, all of them at q70-80, where the two hardly differ unzoomed. Measured on those same regions, SSIMULACRA2 picks the user's choice in 18 of the 21 trials that weren't equal, the detail and blocks axes in 16 each (they favour jpegQS in every trial), Butteraugli in 13. So jpegQS is the restorer to offer, and SSIMULACRA2 follows the eye on detailed regions; on mostly flat ones it favours jpeg2png more than the user's earlier checks did.

And q75 + jpegQS, by the same eye: better than a plain q90 on compression artifacts, worse than a plain q80 on fine detail, as the two axes put it; still a harsh loss of small detail (the 25 % copy's red blush lines stay a blur). Between an unrestorable q85 copy and a q75 one restored, the user would keep both: on two axes, neither copy need be the better one.

**Which jpegQS setting** (the user's blind rankings; scripts, answers and keys in the workspace's `Research\results\jpegqs-settings\`): a sweep of `-q 0`–`6` with 1, 2, 3, 5 and 10 iterations over eight pictures (manga in black and white and in colour, illustrations, a large artwork) at q50, q70 and q85 kept the settings SSIMULACRA2 and Butteraugli rated best, plus `-q 3 -n 3` as a control. Each round had 12 trials: ten pictures saved at q50–85 in 4:2:0, 4:4:4 or grayscale, and two real JPEGs (a q50 and a q75 table), each cut to the 320 px region where the candidates differ most. The user dropped the worst one at a time, by eye and with zoom.

* Round 1 (`-q 3 -n 3`, `-q 5 -n 3`, `-q 6 -n 2`, `-q 5 -n 2`, `-q 5 -n 1`; no original shown): `-q 3 -n 3` first in all 12 (once tied with `-q 5 -n 3`), and the order follows the strength of the smoothing, mean ranks 1.00, 2.00, 3.42, 3.58, 4.92. At q70–85 the user found the settings almost equal; at q50 the choice was clear. The measures disagree: of the 99 pairs the user ordered, SSIMULACRA2 orders 32 the same way, Butteraugli 36, the detail axis 25; only the blocks axis follows the eye, 72.
* Round 2 (`-q 3` with 3, 4 and 5 iterations, `-q 4 -n 3`, `-q 1 -n 3`; the original shown on demand where there is one): the three `-q 3` settings equal in all but two trials, `-q 4 -n 3` close behind (first in 5), `-q 1 -n 3` last in 9. The exception is one colour manga page with fine screentone (q50 and q70): there `-q 1 -n 3` came first and `-q 3` last. SSIMULACRA2 orders 37 of the 67 ordered pairs the user's way, the blocks axis 52.

The user's reading: jpegQS keeps the overall effect of a texture even where `-q 3` damages its single lines, and the effect is what the eye takes in, as long as the texture doesn't blur into a flat area. No setting brings back fine detail the compression destroyed, and none was seen to damage detail it left intact; the settings differ on it only where it was partly destroyed. So `-q 3 -n 3` is the setting to use: more iterations change nothing visible. The metrics that rank it low count as lost detail what the eye does not (next section).

**A detail measure that sees faint lines** (`detail_kept.py`). The spot where the axes' detail measure found `-q 3 -n 3` losing the most against its q50 JPEG (one full-size illustration, a dark outline with a pale stripe beside it) is no loss to the user's eye: single pixels changed colour, but the line kept its shape and its colour as a whole, and the JPEG's artifacts around it hid those pixels as much as jpegQS's changes did. The loss the eye does see is elsewhere in the same crop: the tip of a 1 px line only 4–9 luma levels darker than the flat dark area around it, gone in the JPEG and in jpegQS alike, replaced by a blur. Such a line's energy is spread thin over an 8×8 block's high frequencies, each coefficient smaller than half its quantisation step, so all of them round to zero and nothing is left for jpegQS to restore; a strong outline's coefficients are many steps tall and survive with only rounding error. On the flat area around it, nothing masks the line from the eye, which is why its loss shows more than its size suggests. Measures in absolute levels miss it: on that line's pixels Butteraugli's map reads less than at the harmless spot (1.47 against 2.07 for the JPEG), and SSIM's map barely drops (0.86 against 0.97). `detail_kept.py` normalises by the detail's own contrast: in CIELAB L*, it splits the processed copy's 1 px band-pass detail into the share of the original's structure still in place (*kept*, 0–1; a line a little paler or a pixel off in colour still counts) and the structure added (*added*, blocks, ringing, noise), per band of the original's detail contrast, the faint band only where nothing stronger lies within 2 px. On the crop it reads the user's line as 0.07 kept in the JPEG and 0.08 after jpegQS, the harmless spot as 0.95 in both. Over the T40 work folder (the workspace's `Research\results\lower-quality\detail-kept.txt`), isolated faint detail is what JPEG loses most (at full size q50 keeps about 0.43 of it, q85 0.61; strong detail 0.89 and 0.97); jpegQS brings none of it back (`-q 3` 0.37, `-q 6` 0.40), and removes most of the structure the JPEG added around it. q70 keeps more faint detail than q50 with jpegQS, as the user saw on the blush lines. The user checked that drop on its largest instance over the set (faint brush shading beside an outline, 0.70 kept in the q50 JPEG, 0.11 after `-q 3 -n 3`): the shading is fainter after jpegQS, but what the JPEG "keeps" there is compression noise that happens to follow the shading's shape, not the shading as it was. So *kept* overrates a JPEG wherever its noise lines up with faint detail, and `detail_kept.py` also reports *legible*: kept, discounted by the added structure burying it. On the faint band of the T40 set it reads q50 0.18, `-q 3` 0.19, `-q 6` 0.20, q70 0.24, q85 0.35 at full size (25 %: 0.18, 0.20, 0.21, 0.24, 0.34): jpegQS neither removes nor restores faint detail, as the user judged, and q70 keeps more of it. It reads the user's faint line as 0.01 in the JPEG and 0.02 after jpegQS, and the strong-line spot as 0.74 and 0.83, jpegQS's cleaner edge counting for it. On the brush shading it still prefers the JPEG (0.15 against 0.07), where the noise follows the shape too closely to be discounted.

The published full-reference metrics, by the same evidence (piq 0.8 on torch, the workspace's `Research\results\lower-quality\iqa_test.py` and `iqa-test.txt`). Test 1 pastes the JPEG's pixels into the original at one place only, over the faint line (erasing it, a loss the user sees) or over the strong-line spot (a change the user judged no loss), on areas of about the same size; a metric that sees what the eye sees rates the first worse. Right: the three learned metrics, PieAPP by far the widest margin (a distance about 40 times the other's), DISTS (about 11 times), LPIPS (barely: 1.4 times), and `detail_kept.py`; SSIM and GMSD by hair-width margins. Wrong: PSNR, MS-SSIM, VIF, FSIM, SR-SIM, MS-GMSD, VSI, HaarPSI, MDSI, DSS, as Butteraugli. Test 2 is the blind rankings of the jpegQS settings, the share of the pairs the user ordered that a metric orders the same way (round 1 of 99, round 2 of 67): none does well. FSIM and SR-SIM come closest (64–65 and 44–47), the learned ones near chance (LPIPS and DISTS 45, PieAPP 43; round 2 29–41), `detail_kept.py`'s faint *kept* nearly always the other way (7, 19): the user ranked the settings by the artifacts they remove, and the stronger smoothing they preferred keeps less faint detail. Its faint *added* follows round 1 (79) but not round 2 (22), where the settings differ least; the blocks axis (72, 52) stays the closest match for that. So for "is this fine detail still there", DISTS or PieAPP over a region, or `detail_kept.py` for a map of where; for "which restoration looks better", none of them, the user's eye or the blocks axis. One planted example and two rounds of rankings are thin evidence.

The jpegQS / jpeg2png A/B trials through the same measures (`ab_detail.py`, `ab-detail.txt` beside `iqa_test.py`): jpeg2png keeps less of the detail in all 24 trials by `detail_kept.py`'s legible medium and strong bands and by PieAPP, in 19 by DISTS; on the faintest band the two are within 0.03 of each other, jpeg2png slightly ahead on the 25 % copies and jpegQS on the larger ones. LPIPS rates jpeg2png closer in 22, the one measure that does. Against the user's picks the legible bands and PieAPP agree in 16 of the 21 decided trials (SSIMULACRA2 in 18). In the five trials the user preferred jpeg2png, these measures still have it keeping less detail: there the user weighed its cleaner result over the detail.

These are a metric's readings; the user's eye has the last word.

Real files: of the 1,523 distinct JPEGs in the user's four real runs, 91 % carry libjpeg's standard tables at one quality, most at q90 (1,109) and q85 (177), where FBCNN's result is worth about a q95 or better and a q93 on a drawing by SSIMULACRA2 (a q92 and a q89 by fine detail), a q92 and a q88 on a photograph, and jpegQS's 2–5 points less on a drawing; 130 carry other tables.

## Other lossy formats (T40a)

No tool restores WebP, AVIF, HEIC or JPEG XL within the file's own quantisation, and there is little room for one: their decoders already filter block edges in the loop (JPEG XL even clamps its filter to the intervals), and a constrained restorer would have to re-create each codec's prediction and filtering around its coefficients. The learned restorers that work on any picture invent detail.

Palette images (GIF, PNG8) have a constraint of their own: each pixel's colour before quantising lay nearer its palette entry than any other. `palette_smooth.py` smooths a quantised crop (edge-preserving, OpenCV's bilateral filter) while keeping each pixel in its entry's cell: on two illustrations at 256, 64 and 16 colours it gains 0.1–1.7 SSIMULACRA2 points, against 0.0–0.9 for the same smoothing unconstrained; a dithered file has no per-pixel cell (its error went to the neighbours), and free smoothing gains it at most 0.6. A restorer built for it, as jpegQS is for JPEG, could do more; at these gains it is not worth a feature.

## The quality of WebP, AVIF and HEIC files (T69)

The Quality column names each format's own number, `WebP q75`, `AVIF q60`, `HEIC q70`, read from the file's headers in microseconds (`adCodecQuality.cpp`; `plan/tools/codec_header.py` is the same reader in Python). Nothing is decoded and no other database field is needed: a lossy record keeps the number in `jpegQuality` and 10 in `jpegChroma`, and one without it is read again from the file's header.

* **WebP**: the VP8 frame's quantiser index, of the coarsest of its segments, through cwebp's own curve back to its `-q`. The encoder gives the segments of one frame different quantisers around the one it was set to, and the coarsest one is the nearest to it: over 1,684 made files the number is exact on 1,597, within 1 on 1,638, and at worst 13 off (small flat pictures). An animation is read by its first frame.
* **AVIF**: the AV1 frame's `base_q_idx`, through libavif's table of quality 0 to 100. Files of other encoders get the libavif quality of the same quantiser. The record also keeps the file's kind (`codecKind`: whether the frame names a quantiser matrix, and whether blocks may take a quantiser of their own), which decides what the number is compared with ([below](#on-files-other-programs-wrote)).
* **JPEG XL**: the distance its encoder was given, as cjxl's quality for it, or the JPEG inside it ([The quality of JPEG XL files](#the-quality-of-jpeg-xl-files-t106)).
* **HEIC**: the HEVC slice's quantiser (QP), as 100 − 2·QP: no encoder's scale is common enough to name, so this one is only a ruler of the program's own. A picture stored as a grid of tiles gets their mean.
* **Not read, `lossy?`**: JPEG XL in its modular mode, irreversible JPEG 2000, block-compressed DDS.
* Checked on 457 real files, where the program's reader and the Python one agree on every one, and on made files at known qualities (`compression_test\`). On other encoders' files: *On files other programs wrote*, below.

**Across formats** the numbers do not compare: a WebP q75 looks like a JPEG q63, an AVIF q60 like a q75. `codec_quality.py` saved 123 originals (drawings, photographs, old and small pictures) at 12 to 13 quantisers in each format and found, for each file, the 4:4:4 JPEG quality whose SSIMULACRA2 against the original is the same. The medians, with the 10th to 90th percentile of the pictures:

| Own number | WebP | AVIF 4:2:0 | HEIC |
|---|---|---|---|
| 90 | 83 (77–90) | 91 (85–94) | |
| 80 | 71 (62–81) | 87 (80–92) | 94 at 84 (87–97) |
| 75 | 63 (50–79) | 84 (77–90) | 93 at 76 (87–96) |
| 70 | 59 (46–77) | 82 (74–88) | 90 at 68 (84–94) |
| 60 | 52 (40–72) | 75 (64–83) | 85 (78–91) |
| 50 | 46 (35–68) | 64 (43–75) | 78 at 52 (68–88) |
| 40 | 39 at 41 (30–61) | 45 (26–64) | 57 (38–76) |

A 4:4:4 AVIF reads 2 to 5 points higher. The estimate is SSIMULACRA2's alone: Butteraugli rates the AVIF and HEVC files near JPEG q80 even where the codec loses nothing, because those encoders' conversion to YCbCr shifts the whole picture by up to a level.

**The red mark** compares two files of one format by their own numbers, from 3 apart, and two formats by these medians, from 15 apart (`CoreImageInfo.WorseQuality`). "One format" means one scale (`OwnScale`): two WebPs, two HEICs, two AVIFs of one kind, two JPEG XL files whose distance was read exactly. Every other pair of lossy files goes by the JPEG quality each equals. The margin is set by how often the estimate ranks two files of one picture the wrong way round, counted on pairs where SSIMULACRA2 and Butteraugli's 3-norm agree which file is the closer one:

| Least distance | 0 | 4 | 8 | 10 | 12 | 15 | 20 |
|---|---|---|---|---|---|---|---|
| Two formats, wrong | 6.1 % | 3.2 % | 1.7 % | 1.3 % | 1.0 % | 0.8 % | 0.5 % |
| One format, wrong | 1.8 % | 0.7 % | 0.5 % | 0.4 % | 0.4 % | 0.3 % | 0.2 % |

### On files other programs wrote

The reader's scales and the table above were set on files Pillow wrote (libwebp; libavif 1.4 with libaom 3.13) and on HEVC pictures ffmpeg's x265 coded at a fixed QP. `codec_other_encoders.py` runs the reader over another project's collection of 14,896 WebP, AVIF and HEIC files: 3,109 posts of two image boards, picked across source sites and years; 569 files of the formats' public test sets; and 73 source pictures (Kodak's photographs, test pictures, illustrations) saved by every version of cwebp 1.0 to 1.6, avifenc 0.9 to 1.4, heif-enc 1.3 to 1.23 (x265, libaom, SVT-AV1) and ffmpeg 5.1 to 9.1 (libwebp, libaom, SVT-AV1, rav1e) that Alpine Linux has shipped, 11,218 files whose setting is known. Every file checked, with what was read of it, is listed in the workspace's `Research\results\codec-other-encoders\files.tsv`; the report is beside it.

* **Every ordinary file is read.** All the site files and all the made ones; 36 files are not, all of the HEIF conformance set: 15 VVC pictures, 11 picture sequences, and 10 with a construction no ordinary encoder writes (a derived or tone-mapped primary item, an AVC item, the `mini` box, tiles predicted from one another). The program's reader answers as the Python one on all 14,896 (`codec_other_encoders.py cases`, then `compression_test\run.cmd`); two differences, on ten test-set files, were closed in the Python reader first: a WebP at the coarsest quantisers reads 1, 0 being the program's "no number", and a tiled picture with a tile the reader cannot follow gets no number.
* **WebP holds.** cwebp's `-q 50`, `80` and `95` read as 50, 80 and 95 in each of its thirteen versions (within 2 on 96 %, 100 % and 100 % of 949 files each), and a file of any version is worth the same. ffmpeg's libwebp at its default of 75 reads 75 to 77.
* **HEIC from libheif holds, on its own ruler.** heif-enc's `-q 50`, `75` and `90` read 56, 82 and 96 in every version: it runs x265 at a rate factor of (100 − q) / 2, and the slice's QP comes out 3 under that. Every such file lets blocks differ from the slice's QP.
* **One phone**: 197 photographs of one Android phone (among the wide set's source photographs) all carry the same slice QP, 18, so all read `HEIC q64`; 24 let blocks differ. A phone's number says which setting the camera has, not how one photograph came out. No file of an Apple device is at hand.
* **AVIF holds from about 80 up, not below.** `base_q_idx` is one number of several that set an AV1 picture's steps, and encoders differ in the others. What the header shows beyond it: the chroma layout, a quantiser matrix (coarser steps for the high frequencies than `base_q_idx` says), offsets of the chroma steps, and whether each block may take a quantiser of its own. libaom from 3.13 on, as libavif 1.4, libheif 1.23 and Pillow run it, writes all three together (matrix level 8 or 9, a quantiser per block, chroma offsets): *shaped* below. Older libaom, and SVT-AV1 through libheif, write flat steps; rav1e and SVT-AV1 through ffmpeg write a quantiser per block without a matrix. Of the 891 site AVIFs 76 are shaped and 19 others let blocks differ.

What each number is worth, measured: every lossy file of a source that all tools coded (37 sources for AVIF and WebP, 45 for HEIC; plain 8-bit RGB pictures of at most 4.5 megapixels) decoded and placed on that source's own 4:4:4 JPEG curve by SSIMULACRA2 (`codec_other_encoders.py score`), the median with the 10th to 90th percentile, then the medians of the illustrations and of the photographs and test pictures, then what the program's table takes the number for:

| Written by | Reads | Worth as JPEG | Illustrations / photographs | Program |
|---|---|---|---|---|
| cwebp 1.0–1.6 `-q 95` | WebP 95 | 92 (87–94) | 90 / 93 | 88 |
| cwebp `-q 80` | WebP 80 | 70 (59–77) | 72 / 68 | 71 |
| ffmpeg libwebp, default | WebP 75 | 59 (46–68) | 64 / 57 | 63 |
| cwebp `-q 50` | WebP 50 | 38 (31–47) | 43 / 38 | 46 |
| heif-enc 1.3–1.23 x265 `-q 90` | HEIC 96 | 95 (80–99) | 92 / 97 | 94 |
| heif-enc x265 `-q 75` | HEIC 82 | 94 (80–97) | 91 / 95 | 94 |
| heif-enc x265 `-q 50` | HEIC 56 | 76 (68–81) | 76 / 76 | 82 |
| avifenc 1.4, quantiser 13, 4:4:4 shaped | AVIF 83 | 89 (88–93) | 92 / 89 | 88 |
| avifenc 0.9–1.3, quantiser 13, 4:4:4 | AVIF 83 | 87 (83–93) | 92 / 87 | 88 |
| heif-enc 1.16–1.19 libaom `-q 80`, 4:2:0 | AVIF 83 | 85 (79–89) | 85 / 84 | 88 |
| heif-enc 1.23 SVT-AV1 `-q 80`, 4:2:0 | AVIF 84 | 83 (78–87) | 85 / 83 | 88 |
| heif-enc 1.23 libaom `-q 80`, 4:2:0 shaped | AVIF 80 | 87 (85–89) | 88 / 87 | 87 |
| ffmpeg rav1e, default, 4:4:4, a quantiser per block | AVIF 76 | 73 (70–80) | 79 / 72 | 85 |
| avifenc 1.4, quantiser 25, 4:4:4 shaped | AVIF 67 | 79 (77–87) | 85 / 78 | 80 |
| avifenc 0.9–1.3, quantiser 25, 4:4:4 | AVIF 67 | 71 (64–84) | 80 / 70 | 80 |
| ffmpeg SVT-AV1, default, 4:2:0, a quantiser per block | AVIF 61 | 38 (30–54) | 50 / 37 | 76 |
| heif-enc 1.23 SVT-AV1 `-q 50`, 4:2:0 | AVIF 58 | 37 (32–46) | 44 / 36 | 73 |
| ffmpeg libaom, default, 4:4:4 | AVIF 57 | 60 (52–80) | 78 / 57 | 72 |
| heif-enc 1.16–1.19 libaom `-q 50`, 4:2:0 | AVIF 57 | 44 (37–59) | 52 / 42 | 72 |
| heif-enc 1.23 libaom `-q 50`, 4:2:0 shaped | AVIF 50 | 48 (40–66) | 60 / 46 | 64 |
| avifenc 1.4, quantiser 38, 4:4:4 shaped | AVIF 48 | 47 (38–66) | 62 / 45 | 60 |
| avifenc 0.9–1.3, quantiser 38, 4:4:4 | AVIF 48 | 31 (27–46) | 42 / 30 | 60 |

* WebP and HEIC are worth what the program takes them for, within 8, and the same in every version of the encoder. Two exceptions are not about the quantiser: libheif up to 1.12 converts the colours a little differently (3 to 7 lower at the same QP), and 1.3.2's files decode with too much contrast in today's libheif (ImageMagick 7.1.2: darks up to 12 levels too dark, lights up to 17 too light, the middle right; measured per brightness level at q90), which SSIMULACRA2 rates like a JPEG q25. No header number shows either.
* An AVIF number from about 80 up is worth what the program takes it for, within 5, whoever wrote the file.
* Lower, one number covers very different files. At 57 or 58: 37 from SVT-AV1, 44 from older libaom in 4:2:0, 60 from ffmpeg's libaom in 4:4:4, where the program takes 72. Its table was set on shaped files of mostly drawn pictures, and for those it holds (60 to 62 measured on the illustrations at 48 to 50, against 60 to 64); flat files and photographs lie 15 to 40 under it.
* So two AVIFs' numbers, from 3 apart, would point the wrong way below about 70 when two encoders wrote them: libheif's `-q 50` reads 57 from versions to 1.19 and 50 from 1.23, and the file that reads 50 is the closer one, by 4. And between an AVIF below about 70 and another format, one table for every AVIF would not cover a flat file within the 15 points' margin.
* Typing the same quality gives another quantiser from 1.23 on: libheif's `-q 80` is `base_q_idx` 52 before and 60 after, its `-q 50` 128 and 148. The number read is libavif 1.4's quality for the quantiser, whatever the writer called it.
* 324 of the 891 site AVIFs read under 70, so the weak range is common in real files.

**What the program does with an AVIF's kind** (T105). The header shows which of three ways the steps were set, and the number is read against the files of that way only (`codec_other_encoders.py report --scores`, *AVIF by kind*: every tool together, the 37 common sources, the 10th percentile, median and 90th):

| Kind | Reads | Files | Worth as JPEG |
|---|---|---|---|
| flat: no matrix, one quantiser | 48 | 222 | 31 (27–46) |
| | 57–58 | 518 | 52 (37–72) |
| | 67 | 222 | 71 (64–84) |
| | 83–84 | 481 | 85 (81–90) |
| a quantiser per block, no matrix | 56 | 74 | 31 (27–41) |
| | 60–61 | 176 | 40 (34–54) |
| | 66 | 9 | 57 (48–68) |
| | 71–74 | 65 | 74 (72–80) |
| | 75–77 | 120 | 73 (69–79) |
| shaped: a matrix, with or without a quantiser per block | 48–50 | 185 | 48 (40–66) |
| | 67 | 74 | 79 (77–87) |
| | 80–83 | 185 | 88 (86–90) |

* Two AVIFs are compared by their numbers, from 3 apart, only when both are of one kind. Otherwise each number goes through its kind's table (`AVIF_FLAT_AS_JPEG`, `AVIF_BLOCKS_AS_JPEG`, and `AVIF_AS_JPEG` for a shaped file or one whose kind was not read) and the two are compared like two formats, from 15 apart. Against a JPEG, a WebP or an HEIC the same tables apply.
* The two new tables follow the medians above and join the shaped table from 90 up, where the kinds agree. They rest on fewer pictures than the first table (37 sources against 123), mostly photographs and test pictures, and the per-block kind has two encoders only (rav1e and SVT-AV1 through ffmpeg).
* Checked: `quality_labels.ps1` holds the pairs (two flat files by number, flat against shaped by table, a file whose kind is not read); the core reads the kind of all 14,896 files as the Python reader does, and that check fails with the per-block bit dropped from the core.

Not covered: files of Apple's devices and programs, HEIC from any encoder but x265 with a known setting, AVIF and WebP as phones write them.

## The quality of JPEG XL files (T106)

A JPEG XL file stores no quality number, but its headers hold enough to work one out. `plan/tools/jxl_header.py` reads, without decoding a pixel, whether a file is lossless, lossy or a recompressed JPEG, and for a lossy one the distance its encoder was given (cjxl's `-d`; 1.0 is its default and its `-q 90`). The core's `adJxlQuality.cpp` is the same reader in C++, and the Quality column shows what it reads ([In the program](#in-the-program), below).

**What is read**: the container's boxes (a `jbrd` box holds a JPEG's reconstruction data), the image header (XYB colour, or the original's), each frame's header (VarDCT or modular, its flags, upsampling) and table of contents, and at the start of the shown VarDCT frame the quantiser's two integers, `global_scale` and `quant_dc`.

* **Lossy**: XYB colour, which cjxl uses for every lossy save unless told not to; and any VarDCT frame that is not a JPEG's.
* **A recompressed JPEG**: a VarDCT frame without XYB whose quantiser is 65536 and 1, the JPEG's own coefficients, with or without the `jbrd` box. The first step of each of the JPEG's quantisation tables lies at the frame's start and fits two to five libjpeg qualities (`JPEG q74-75`; anything from q96 up reads `q96-100`); the other 63 steps need the decoder. A program's own table misleads it: one test file reads q86–89 by its first step, and its rebuilt JPEG's table is nearest a q93's.
* **Lossless**: a modular frame without XYB whose trees and transforms show no lossy step (below). Pixels changed before a lossless save cannot show, nor can libjxl's lossy modular mode without squeeze at its fastest efforts.
* **Lossy modular**: a modular frame with XYB, or one without XYB whose trees divide the values (a leaf multiplier over 1), whose palette holds differences (a lossy palette), or which is stored smaller than the picture. Its distance is read from the largest multiplier and the LF weights' units ([On files of other encoders](#on-files-of-other-encoders-t108)).
* **Unknown**: a modular frame squeezed under a tree that treats every channel alike, as libjxl's fastest efforts write lossy and lossless progressive files alike; the program shows it as lossy without a number.

**The distance.** From libjxl 0.10 on, at cjxl's efforts 5 to 7 (7 is its default), `global_scale` is `int(5111.8 / distance)` whatever the picture, so the distance reads back exactly. Older versions and other efforts set the quantiser along another curve, or from the picture, and the file does not say which: the reader infers the encoder's generation from `quant_dc`, the frame's `x_qm_scale` and a separate low-frequency frame, takes the mean where two fit, and marks that figure with `~`. On 73 pictures saved by seven cjxl versions at three distances (1,533 files of another project's collection, [above](#on-files-other-programs-wrote); `jxl_check.py`):

| cjxl | asked 1 | asked 2.5 | asked 5 |
|---|---|---|---|
| 0.10.2, 0.10.3, 0.10.4, 0.11.2, 0.12.0 | 1.000 | 2.500 | 4.999 |
| 0.8.2 | 0.96 to 1.05 | 2.29 to 2.67 | 4.17 to 5.24, 55 of 73 files within 10 % |
| "0.7.0" (a 0.6.1 snapshot that calls itself 0.7.0) | 0.991 | 2.813 in every file | 5.005 |

Every file reads within 25 % of what was asked. With cjxl 0.12.0 at other efforts and distances (24 pictures; the reader's own account, the workspace's `Research\results\jxl-quality\reader-report.md`): efforts 5 and 7 exact from distance 0.05 to 8 and for `-q` 30 to 99; efforts 1 and 3 exact except between about 1.3 and 2.6, where a distance of 2 reads 1.7; effort 9 within 5 % except at 2, where it reads as low as 1.66. Past distance 10 cjxl 0.12 saves a half-size picture at about a quarter of the distance, which the frame header says (upsampling 2) and the label repeats: `lossy d3.3 (q65) 1/2 size` for `-d 12`.

**It takes an entropy decoder.** Three things lie before the quantiser as entropy-coded data with no length in bytes: an ICC profile, a permuted table of contents, and patches (repeated shapes such as letters, stored once). Without decoding them, 461 of the 1,533 files do not give up their quantiser: 364 for patches (46 of the 73 pictures at distance 5, photographs among them, in every version), 57 for a profile, 40 for a permuted table. With the reader's decoder (prefix codes and ANS, a third of its code) all 1,566 files of the collection, 33 of libjxl's conformance and test sets among them, are followed to their last byte. Guessing past patches is not an option: with the patches flag misread, every section size still adds up and the 46 patched files at distance 5 read as anything from 0 to 64.

**Checks**: each frame's section sizes end at the file's last byte in all 1,566 (`toc_ok`); libjxl's jxlinfo agrees on size, bit depth, lossy or not, alpha, animation and reconstruction data in all 1,566; `jxl_check.py cases` makes eight files with a cjxl and checks their labels (four distances, lossless, lossy modular, a JPEG with and without its reconstruction data), and fails when the reader's JPEG test or its patches flag is broken. Every file checked is listed in the workspace's `Research\results\jxl-quality\files.tsv`.

**What a distance is worth as a JPEG** (`jxl_check.py score`: each file against its source by SSIMULACRA2, placed on that source's own 4:4:4 JPEG curve; the 45 plain sources, median and 10th to 90th percentile):

| Distance (cjxl's `-q`) | 1 (90) | 2.5 (73) | 5 (46) |
|---|---|---|---|
| cjxl 0.10.2 to 0.12.0 | 90 (87 to 93) | 67 to 68 (58 to 80) | 34 to 36 (27 to 56) |
| cjxl "0.7.0" (0.6.1 snapshot), 0.8.2 | 89 (87 to 92) | 67 (61 to 76) | 34 to 36 (28 to 54) |

So, unlike an AVIF's quantiser, one distance is worth the same in every cjxl version tried; and cjxl's own quality number is a JPEG's only near 90 (its 73 is a JPEG's 67, its 46 a JPEG's 35).

### In the program

The core reads a JPEG XL file with its own copy of the reader (`adJxlQuality.cpp`, entropy decoder included; `adCompression.cpp` turns the reading into the record) and the Quality column shows:

| Label | The file | Record |
|---|---|---|
| `lossless` | a modular frame without XYB and without a lossy step | lossless |
| `JXL q90` | lossy, the distance read exactly, as cjxl's `--quality` for it | lossy, the number, kind *distance* |
| `JXL ~q88` | lossy, the distance inferred (an older encoder, a setting the range read leaves open), a lossy modular frame's distance as the VarDCT distance that measures the same, or a picture stored at half its size | lossy, the number, kind *distance, about* |
| `q85 in JXL`, `~q85 in JXL`, `q50 in q90 in JXL` | a recompressed JPEG with its reconstruction data: libjxl rebuilds the JPEG's bytes (`TJxl::RebuildJpeg`) and they are read as any JPEG is, tables, chroma layout, an earlier save's trace and the worth restored | JPEG, kind *JPEG* |
| `~q75 in JXL` | a recompressed JPEG without that data: the middle of the qualities its tables' first steps fit, or the one nearest the luminance step | lossy, the number, kind *JPEG* |
| `JPEG in JXL` | the same, when not even the steps are read | lossy, kind *JPEG* |
| `lossy?` | a lossy frame without a distance: a modular one at libjxl's fastest efforts, a VarDCT frame without XYB, a file of an encoder that is not libjxl; a picture stored at a quarter of its size or less | lossy |
| `lossy?` | a file whose modular stream does not say whether it is lossless (mostly progressive files saved lossless at libjxl's fastest efforts) | lossy, kind *undecided* |

* **A half-size picture** (upsampling 2) is counted as the larger of 4 × the distance read − 1 (cjxl halves the picture itself from distance 10 on and codes it at a quarter of the distance asked and a quarter more) and 6 + 2 × the distance read (what a picture halved on request measures at a small distance), marked `~`.
* **libjxl's public API alone would not do**: it gives XYB or not and the `jbrd` box, nothing of the frame header or the quantiser, so a JPEG recompressed without its reconstruction data and a lossy file without XYB would both read as lossless, and no file would get a number.
* **The mark** (`OwnScale`): two files whose distance was read exactly go by their numbers, from 3 apart. A number marked `~`, a JPEG read by its first steps, and any JPEG XL file against another format go by the JPEG quality each equals, from 15 apart: for a distance, `JXL_AS_JPEG`, the medians of `jxl_check.py curve` (cjxl 0.12 on the 45 plain sources, each distance placed on the source's own 4:4:4 JPEG curve); for a JPEG inside, its own quality less the chroma layout's cost. A JPEG rebuilt from its file is a JPEG among JPEGs.

| cjxl's quality (distance) | 98 (0.3) | 96 (0.5) | 93 (0.75) | 90 (1) | 84 (1.5) | 79 (2) | 73 (2.5) | 68 (3) | 57 (4) | 46 (5) | 30 (6.4) | 23 (8) | 18 (10) | 15 (12) | 10 (15) | 5 (20) | 1 (25) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Worth as JPEG | 99 | 96 | 94 | 90 | 83 | 76 | 68 | 60 | 45 | 36 | 30 | 24 | 18 | 16 | 14 | 12 | 10 |

From distance 10 on the files are cjxl's half-size ones. Per source and distance: the workspace's `Research\results\jxl-quality\curve.tsv`.

* **Checks**: `jxl_check.py core-cases` writes what the core should read of every file (class, number, kind), worked out from the Python reader, and `compression_test\run.cmd` runs the core's reader on them: all 1,566 files of the collection agree, as do nine files made with the installed cjxl (four distances, a half-size picture, lossless, lossy modular, a JPEG with and without its reconstruction data); with the reader's patches flag broken the check fails. Through the built program's core (`core_search.py --images`) the JPEG rebuilt from a `.jxl` gets the quality, chroma layout and worth restored of the JPEG it was made from. `quality_labels.ps1` holds the labels and the marks.
* **Field by field** (`jxl_reader_test/`): the core's reader and the Python one agree in every field they read, the real-valued ones to the last digit, on 3,077 files (the collection's 1,566, 14 of libjxl's test set and 1,497 made with cjxl 0.12 at a grid of distances, efforts and options, 320 of them recompressed JPEGs in five chroma layouts, each read with the layout it was made with). The check was seen failing on five one-line breaks (a flag's bit, a constant of the distance, a context swap, an alias table's end, the subsampling shifts).
* **A damaged or hostile file** costs a bounded amount: every read is checked against the file's end; the entropy decoder has an allowance of work that grows with the file's size and is capped (the fullest valid file uses under a twentieth of it), past which the reader stops with nothing read; an LZ77 window is a fixed 2²⁰ values; any error, a failed allocation included, ends in *not read* (`lossy?`, or no label). Fuzzed with nine kinds of damage on those files: 2,000,000 inputs through the optimised reader without a crash, the slowest 181 ms; 1,200,000 under AddressSanitizer without a report (its slowest, 1.06 s, is the sanitizer's cost: the same reader optimised stays under 200 ms on inputs built to use the whole allowance); the most memory 8.9 MB, set by the window and the tables, not by the file. With the bit reader's bound loosened the sanitizer reports within 20,000 inputs. Where the Python reader has no such bound it runs on for minutes on some of those inputs; of 5,021 fuzz inputs compared, the two readers agree on 5,013, and the other 8 are a nested LZ77 stream libjxl itself rejects, which the core refuses and the Python one follows.
* **Time**: about 21 µs a file over the collection (35 ms for all of it, the slowest file 13 ms), read from the bytes the search has in memory anyway.

The field-by-field check, the fuzzing and the time above are of the reader before it read the modular stream; for the reader as it is they are at the end of the next section.

### On files of other encoders (T108)

49,489 files from cjxl 0.3.7 to 0.13 (from Alpine's packages and built from libjxl's tags), every front end over libjxl that could be installed or scripted (ffmpeg 6 to 9, ImageMagick, libvips, GraphicsMagick, two Pillow plugins and imagecodecs, Qt's and gdk-pixbuf's plugins, GIMP, Krita) and the encoders that are not libjxl (libjxl-tiny, hydrium, zune-jpegxl), each over settings from `-d 0.05` to 25, efforts 1 to 10, the modular options, half size, alpha, 16 bits and JPEG transcodes; made in containers by a subagent, as the gallery-dl research folder makes its ladder (its report, tables and scripts: the workspace's `Research\results\jxl-quality\other-encoders\`). What the reader before got wrong, worst first:

* **Lossy files read as lossless**: 1,505 files of libjxl's lossy modular mode without XYB, its lossy palette and frames stored at half size (libjxl's jxlinfo says *possibly lossless* for them as well). The headers do not show it; the modular stream does, so the reader decodes each modular stream's tree (its largest leaf multiplier, the properties it splits on) and transforms (a palette's differences, squeeze), and calls a frame lossy where the trees divide, the palette holds differences or a channel is stored smaller. Checked against the pixels of every file read as lossless or unknown (12,787): none read as lossy is identical to its source; 375 read as lossless differ: 144 of libjxl 0.11 to 0.13's lossy modular mode without squeeze at efforts 1 and 3 (4 to 26 levels off), 140 of cjxl 0.3.7 and 0.5 one level off in a few pixels, and 91 where the program changed the pixels before a truly lossless save. 725 truly lossless progressive files at efforts 1 to 3 read as unknown.
* **Exact-looking distances that were wrong**: on real libjxl 0.7.0 (the earlier collection's `0.7.0` folder held a 0.6.1 snapshot), on the 0.3 to 0.6 line and at efforts 1 to 4 and 8 to 10. The reader takes the distance per libjxl generation, each known by its LF curve and its cap on `global_scale`, and called exact only where one round setting lies in the range read: the asked distance lies in the range read for 98.1 % to 99.8 % of the files of each version (10.6 % to 90.4 % before), and 47 of 18,663 exact labels are more than 2 % off (626 of 10,304 before).
* **Numbers that mean nothing**: a VarDCT frame without XYB measures 26 to 28 points under its distance's worth, and libjxl-tiny's and hydrium's quantisers follow other rules; such files get no number.
* **No number for lossy modular XYB files**: their distance is in the trees' multipliers and the LF weights, read exactly for 5,200 of the 5,877 such files of libjxl 0.7 to 0.13 (nearly all the rest made at efforts 1 to 3, whose fixed tree has no multiplier); it is worth what a VarDCT frame of another distance is (`modular_as_vardct`), and the label is marked `~`.
* **Half size**: a picture halved on request at a small distance measured 6 to 16 points under what 4 × d − 1 gives; the larger of that and 6 + 2 × d brings the median to within 1.3.

The C++ reader agrees with the Python one in every field on 49,570 files; three rules broken in turn each made the comparison fail; AddressSanitizer reported nothing over the corpus, 4,944 damaged files and 100,000 mutations, the slowest input under 60 ms. Reading the modular stream costs about 0.3 ms a lossy modular file and 0.6 ms another modular one, a VarDCT file nothing more. In the built core: `compression_test\run.cmd` has the class, number and kind of all 49,489 files and of the earlier collection's 1,566 as the Python reader works them out (381 of 9,000 files fail with the half-size rule broken), and `core_search.py --images` shows the same on 1,342 of them searched from disk, a JPEG inside with the exact number of the file rebuilt from it; one file of cjxl 0.3.7 is a damaged image to the program, as djxl 0.12 cannot decode it either.

**A file read as unknown shows `lossy?` and is never marked the worse of a pair for it** (`AD_JXL_UNDECIDED`, `CoreImageInfo.KnownLossy`): of the 1,025 such files of the corpus 725 are lossless in fact and 300 lossy, and nothing in the file tells the two apart. A file known to be lossy without a number shows the same label and is marked beside a lossless one. `compression_test\run.cmd` holds the kind of every such file, `quality_labels.ps1` the missing mark.

Not covered: JPEG XL files from sites and phones beyond the earlier collection; animations and layered files past their first shown frame; CMYK. The user's archive holds no JPEG XL file (Everything's index).

## A JPEG saved as a lossless file (T40b)

`jpeg_from_pixels.py` rebuilds the JPEG a lossless file was decoded from, so that jpegQS works on a PNG as on the JPEG: the decoder's own 8-bit planes recovered from the RGB, the block grid and the chroma's 16 px phase, the chroma layout and the tables each tried by rebuilding a window, decoding it again exactly as libjpeg does and counting the pixels missed (its docstring has the details). `jpegcoef\` reads and writes a JPEG's coefficients, so the rebuilt file can be compared coefficient by coefficient. `jpeg_rebuild_check.py` checks it on the illustrations' JPEGs decoded by Pillow (libjpeg-turbo, fancy chroma upsampling) and by `djpeg -nosmooth` (chroma repeated), on the grid and 3 and 5 px off it.

Per quality, 32 files each: four pictures, 4:2:0 and 4:4:4, two decoders, on and off the grid. "Read right": the layout, the 16 px phase and both tables' quality; the share of non-zero coefficients rebuilt exactly, over the files read right; and SSIMULACRA2's gain over the PNG of jpegQS (`-q 3`) on the real JPEG and on the rebuilt one.

| Quality | Read right | Non-zero coefficients exact: luma, chroma (lowest, median) | jpegQS's gain: real JPEG, rebuilt |
|---|---|---|---|
| 30 | 30 of 32 | 94.4, 99.6 %; 99.6, 100 % | +3.76, +3.66 |
| 50 | 31 | 94.6, 99.7; 99.5, 100 | +3.46, +3.42 |
| 60 | 31 | 97.9, 99.6; 99.3, 100 | +4.01, +3.94 |
| 75 | 31 | 97.2, 99.5; 98.7, 99.9 | +2.91, +2.81 |
| 85 | 31 | 94.3, 97.4; 87.4, 92.5 | +2.23, +1.49 |
| 90 | 32 | 94.1, 96.6; 86.6, 90.2 | +1.45, +0.96 |
| 95 | 12 | 88.3, 90.1; 88.8, 90.7 | +0.35, +0.13 |

The six misreadings up to q85 were all one case, a 4:2:0 picture decoded with fancy upsampling and cut off the grid, whose own 16 px phase the chroma alone ranked below others; trying every layout in the joint check reads all six right (and the on-grid files as before, rechecked). What is not rebuilt exactly is mostly in blocks the decoder clipped at 0 or 255, which the check skips; at q85 and up, more coefficients are lost in the rounding, and jpegQS on the rebuilt file still gains, if less. A file not read is rebuilt with steps of 1: jpegQS then leaves it within 0.2 of the PNG, never far worse.

What it doesn't rebuild:

* Tables that are neither libjpeg's scaled standard ones nor in `jpeg_tables.tsv` (*Other tables*, below).
* Other decoders' IDCTs: libjpeg's fast integer IDCT misreads the quality. Windows' GDI+ gave the same pixels as Pillow on every test file. Photoshop's, ffmpeg's and browsers' other than libjpeg-turbo's were not tried.
* A picture changed after decoding, or decoded elsewhere. The real runs' saved pairs hold three distinct PNGs with a JPEG trace (`jpeg_history`): the Tumblr run's pair 154 (q75, 4:2:0) is rebuilt exactly; its pair 143 (trace about q60, off the grid by 6 and 5 px) converts as libjpeg's output does but fits no table short of q100's steps of 1, which fit anything, so it was most likely changed after decoding; the 2026-11 run's pair 1521 (trace q85) fits none either.
* WebP, AVIF and the others saved as PNG: their prediction and loop filters make the coefficients unrecoverable from pixels.

**Other tables.** Cameras, Photoshop and some sites write tables of their own: 284 of the 2,016 colour JPEGs sampled from the user's archive and real runs, in 57 different pairs of tables, the two commonest in 65 and 37 files. `jpeg_tables.py` collects such pairs into `jpeg_tables.tsv` (numbers only), and `jpeg_from_pixels.py` tries them as it tries libjpeg's qualities, taking the one that misses the fewest pixels. On 89 real JPEGs, two per table and 16 with libjpeg's, decoded and read back from their pixels (`jpeg_real_rebuild_check.py`), 76 come out with the layout, the grid and every step in use right; most of the other 13 are fine tables (about q95 and up), where nothing is lost that a restorer could bring back, or pictures so plain that several tables fit every pixel.

A table that is in neither list is read step by step from the spacing of its coefficients, and that mostly fails: with the saved tables withheld, 1 of 73 such files comes out wholly right. At 4:4:4 the luma is often nearly right and the chroma not; at 4:2:0 nothing usable is read. Such a file is then left as it is (`rebuild` with `only_read`). To teach the tool a new table, run `jpeg_tables.py` on a folder that holds JPEGs of that program or site.

## What the PR could hold

Each is a property of one image, computed once and kept with its record, or of a pair, computed on the pair's overlap:

1. **A blown-up copy, marked.** On a pair of different sizes showing the same picture (the aligned search's transform gives the overlap): `line_detail` under its threshold, or resdet's question at the smaller's size above a confidence bar. The mark goes on the larger image.
2. **The JPEG quality, as the file has it and as the pixels show it.** The IJG quality of the file's table; for any file, the strongest JPEG save its pixels show (`jpeg_history`), so a PNG made from a q50 JPEG shows as such. `better_copy`'s effective quality is the lower of the two.
3. **Restorable to, on two axes.** For a JPEG, and for a lossless file that rebuilds into its JPEG: what jpegQS (`-q 3 -n 3`) leaves of each kind of loss (the table above). The blocks go, whatever the quality; the fine detail stays at about the file's own quality. So the file's quality still ranks copies by detail, and "restorable" says the blocks of the lower one need not count against it: a q50 JPEG of a picture with little fine detail is worth more than its number. How to show that in one place is the design's question.

Costs, as measured here: the file's table is read from its header; `jpeg_history` takes about 0.4 s per image on a 1536 px crop ([07](07-settings-study.md#which-copy-is-worse)); resdet about 0.9 s on a 1536 × 1018 picture, only for the larger image of a pair of different sizes; `line_detail` works on the pair's overlap at the smaller's size. Rebuilding a JPEG from a PNG takes tens of seconds per picture in Python, nearly all of it trying 100 qualities and the saved tables in 9 chroma layouts on one window, and is needed only for a lossless file with a JPEG trace.

### Design draft

All three parts go into the first PR, shown in the preview and as results columns (the user's choices).

Where it goes: the pair preview already shows, per image, file size, image size, type, blockiness and blurring in labels (`ImagePreviewPanel.SetImageInfo`), the worse of the pair's two values in `ThemeColors.Worse`; the horizontal results table has the same as columns (`ResultsListView.ColumnsTypeHorizontal`, `FirstBlockiness` …). The PR adds to both, computed in the core with the image's other data (`adDataCollector`, kept in the image database like blockiness), so a results list sorts by them without a new search.

1. **Quality label**, per image: the JPEG quality as `q85`, from the file's table when it is a JPEG, else from the pixels' JPEG trace (`jpeg_history`), shown then as `PNG ← q60`; nothing for a file without either. A file whose table is not libjpeg's shows the nearest IJG quality with `≈`. Red on the lower of the pair, as the other labels.
2. **Upscale mark**, per pair: on the larger image's size label, `↑ from 1024×768` (the smaller's size) when `line_detail`, on the overlap the transform gives, is under its threshold; red like the other worse values. Built as scale marks (T68 step 4, T70): ▲ on the larger, ▼ on the smaller of a genuine pair, and resdet's question asked through libresdet linked into the core (`adScaleCheck`), beside a search for a blown-up JPEG's grown 8-pixel blocks (`adResdet.h`, `TUpscaleEvidence`): ● on the smaller when its size is named on both axes in the larger (resdet at 0.6, at 0.75 on a larger JPEG's own block traces, or the grid at 5), or on one axis in each of two larger copies; `~` for one axis in one copy. A pair with transparency is measured over white and over black, the result that marks less kept.
3. **Restorable**: no mark per file, after all (the user's choice): every JPEG saved once can have its blocks removed to about a q100's while its detail stays at its quality (*A detail measure that sees faint lines*), so a mark would say the same of every JPEG; the one case it would tell apart, a JPEG re-saved from a stronger one, already shows as `q50 in q90`, and jpegQS removes only about a quarter of the earlier save's blocks there (on four illustrations, the blocks axis 1.11-2.07 before, 0.84-1.45 after, against 0.00-0.03 for the q50 JPEG itself). The help and the tooltip say it instead: where a JPEG stands beside another lossy format, compare the pictures themselves. Not restorable at all: WebP, AVIF, HEIC and lossy JPEG XL (no restorer works in their quantisation). That was jpegQS; with the networks a JPEG's worth restored differs from file to file, and the personal branch shows it as a column ([The estimate in the program](#the-estimate-in-the-program-the-restore-column-s6)).
4. **Not in the PR**: running jpegQS or rebuilding a PNG's JPEG (T40b) as an action, AI-upscale detection (on the personal branch only: its [detector](#ai-upscales-by-a-detector-of-their-own) needs a network runtime and a 53 MB file), the detail measure itself (`detail_kept.py` judges restorers, not copies of a picture).

Costs: the table is read from the header; `jpeg_history` about 0.4 s per image on a 1536 px crop, run only for lossless files; `line_detail` only on pairs of different sizes, on the overlap at the smaller's size.

## Tools

`qs_gain.py` (with `--axes`, `--jpeg2png`), `upscale_grid.py` (with `--ai`), `upscale_check.py --resdet`, `ird_check.py`, `jpeg_rebuild_check.py`, `jpeg_real_rebuild_check.py`, `jpeg_tables.py`, `jpeg_from_pixels.py`, `codec_header.py`, `codec_quality.py`, `restore_compare.py`, `jpegcoef\` and `palette_smooth.py`; see [tools/README.md](tools/README.md).
