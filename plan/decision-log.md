# The decision log (`decisions.jsonl`)

The personal build records what happens to each result pair, so other programs can learn from the user's choices (T17; the settings study, [07](07-settings-study.md), and other tools of the user's). `DecisionLog` in `src/AntiDupl.NET.WinForms/DecisionLog.cs` writes it; `tools/decisions_check.py` (`read_log`, `replay`) is the reference reader.

## The file

* `decisions.jsonl` in the program's settings folder: the `user\` folder next to the personal build's program, or the folder given with `-s`. Never in a searched folder, unless the settings folder is put inside one.
* Append-only: never rotated or trimmed, since other programs read past lines (`DecisionLog.Write` opens it only with `FileMode.Append`). UTF-8 without BOM, one JSON object per line, lines ending in LF. Paths are written verbatim (long paths, any Unicode; JSON escapes only what it must).
* Writing never stops the program: a line that can't be written is lost.
* Every line has `time` (local time with its offset, ISO 8601), `schema` and `event`. `schema` is 9 for the format below. Up to version 8, a `scale` mark of `down` was also given to a crop at the larger's scale, not only to a reduced copy. Up to version 7, a pair had no `peak` and the settings no `butteraugliPeak`. Up to version 6, a pair had no `plain` and the settings no `butteraugliExplained`. Up to version 5, pairs had no `scale`. Up to version 4, a Butteraugli `difference` (and a `threshold` in Butteraugli's units) was google/butteraugli's; from 5 it is libjxl's, at a 400-nit display, about 1.45 times as high below 6 and 1.65 times above (the defaults went from 8.5 to 12 at 768 px). Version 3 wrote the first 10,000 results of a search as `result` lines right after its `search` line, whose `resultLines` said how many; version 2 all of them, up to the core's limit of 100,000. Those lines were 98 % of the log and nothing read them: `tools/log_strip.py` takes them out of an existing log, keeping the original compressed beside it, and leaves every other line as it was. Version 1 (lines without `schema`) had no `start` or `close` events, no `ignore`, `commandLineFolders` or full settings on `search`, and no group actions. In versions 1 and 2, and in version 3 before the build of 2026-11-03, an undo or redo by Ctrl+Z or Ctrl+Y in the results list wrote no `undo` or `redo` (only the menu did): `replay` counts such a key press on the list as one.

## Events

| `event` | When | Fields |
|---|---|---|
| `start` | the program opens | `version` (the product version), `built` (the program file's time, UTC: tells personal builds of one version apart), `userFolder` |
| `search` | a search ends (or is stopped) | `settings` (full, below), `folders` (searched, with subfolders), `ignore` (ignored folders), `commandLineFolders` (true when `-search` replaced the profile's folders), `images`, `pairs`, `defects`, `seconds` |
| `view` | the user moves to a pair (repeats of the same pair are left out) | `row`, `rows`, the pair |
| `action` | an action is about to be applied | `action`, `target` (`Current`, `Selected`, `CurrentGroup`), `detail` (where the action takes a name: the new path of a rename, the folder of a group move, the name of a group rename), `row`, `rows`, `settings` (short), `pairs` (a list of pairs) |
| `undo`, `redo` | the user undoes or redoes the last action | none |
| `key` | a hot key or Ctrl+Z / Ctrl+Y is pressed, whatever has the focus | `key`, `hotKey` (its action), `to` and `window` (the control and window it went to), `progressWindowOpen`, `repeat` (held down) |
| `close` | the program closes | `resultsLeft` (results still in the list) |

Results loaded when the program opens (the profile's results file) are those of the last earlier `search` with `commandLineFolders` false: a `-search` run never reads or writes the profile's results file.

**A pair** has `type` (`DuplImagePair` or `DefectImage`), `difference` (unrounded, -1 for hard links to one file, otherwise in the Difference column's units: percent for SSIM, mean square and local colour, Butteraugli's own units for `Butteraugli` and `ButteraugliAligned`), `plain` only when the explained score brought the pair under the threshold (its score without the explanation, in the same units and over `difference`, which is then the explained score), `peak` only for a Butteraugli pair with a reading over 0 (how far the largest value of the pair's difference map stands above the rest of the map, in Butteraugli's units: the list marks a pair over 2 with `!`, a difference in one place as a small edit makes; [10 § The peak mark](10-explained-residual-core.md#the-peak-mark-t78)), `transform` (`Turn_0` unless the transformed search turned or mirrored one image), `hint`, `first` and, for a pair, `second`, or `defect` for a defect. Each image has `path`, `size` (bytes), `modified` (UTC), `format`, `width`, `height`, `blockiness` and `blurring` (AntiDupl's own estimates). A pair is identified by its two paths in either order: a search puts the lesser path first, but sorting by one image's property (a *1:* or *2:* column) can swap the sides, so one `view` or `action` may name them the other way round than another.

**`scale`** on a pair is the scale check (T68, T70) as the program showed it when the line was written: whether the larger image was blown up from a picture the smaller's size or slightly larger ([08 § Upscaled copies](08-lower-quality.md#upscaled-copies-t37)). Left out where the marks don't apply: *Mark blown-up copies and their sources* turned off, or two images of about one size (the larger under 1.21 times the smaller's area). `measured` false: not measured yet, with `pending` true while it waited to be, false for a pair too large to be measured; so a decision taken before the mark came shows. Once measured: `firstMark` and `secondMark` (`up`, `down`, `source`, `likely`, or empty for none: the marks after each image's size; `down` is given to a reduced copy only, a crop at the larger's scale has none), `lineDetail` (the core's line detail, null for a pair it can't judge or a check that failed), `resdetAcross` and `resdetDown` (resdet's confidence that the smaller's width and height were resized from, 0 for none), `gridAcross` and `gridDown` (the JPEG block grid's strength at the smaller's size), `echoAcross` and `echoDown` (resdet's detection lay on the larger JPEG's own block traces), `sourceWidth` and `sourceHeight` (the size looked for: the whole larger at the smaller's scale). A mark can change after the line: a `source` needs two larger copies measured.

**`hint`** is AntiDupl's own suggestion of what to do with the pair (`DeleteFirst`, `DeleteSecond`, `RenameFirstToSecond`, `RenameSecondToFirst`, or `None`). It is not a judgement of which copy is better: the user never follows it and finds it often points at the copy they keep. The build has no measured "which copy is worse" rule; the study's (`better_copy` in `tools/settings_study.py`) can be run on the logged paths.

**`settings`** on actions: `algorithm`, `threshold`, `reducedImageSize`, and for both Butteraugli algorithms `butteraugliSize` and `butteraugliExplained` (whether pairs over the threshold were scored again without what saving a copy does) and `butteraugliPeak` (whether pairs got the `peak` reading: without it, no pair has one). On `search` also `checkOnEquality`, `transformedImage`, `shiftedImage`, `sizeControl`, `typeControl`, `ratioControl`, `minimalImageSize`, `maximalImageSize`, `compareInsideOneFolder`, `compareInsideOneSearchPath`, `ignoreFrameWidth`, `mistakeDataBase`, `deleteToRecycleBin`.

## Actions and what they mean for a pair

| `action` | The pair's decision (`replay`) |
|---|---|
| `DeleteFirst`, `DeleteSecond`, `DeleteBoth`, `DeleteDefect` | deleted (to the Recycle Bin when `deleteToRecycleBin`) |
| `RenameFirstToSecond`, `RenameSecondToFirst` | deleted: one replaces the other under its name |
| `PerformHint` | deleted when the pair's `hint` deletes or replaces one, otherwise nothing |
| `Mistake` | mistake: not duplicates, both kept (AntiDupl remembers it when `mistakeDataBase`) |
| `RenameFirst`, `RenameSecond` (`detail`: the new path), `RenameFirstLikeSecond`, `RenameSecondLikeFirst`, `RenameCurrentGroupAs` | linked: both kept as related pictures, one renamed after the other |
| `MoveFirstToSecond`, `MoveSecondToFirst`, `MoveAndRenameFirstToSecond`, `MoveAndRenameSecondToFirst`, `MoveCurrentGroupToDirectory` | moved: both kept, one next to the other |

A pair looked at (`view`) with no action is left: kept for now, the user moved on. An `undo` takes back the last action's decisions and a `redo` applies them again; a new action clears what can be redone, and a new `search` or `start` leaves nothing to undo.
