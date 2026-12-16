# What two files share bit for bit: the part and shared-tiles marks, and the list's switch

Design of T56's marks and of T85's switch. The measurements behind the rules are in [09 § Animation frames](09-research-audit.md#animation-frames-and-what-two-files-share-exactly) and [09 § The score range without variants](09-research-audit.md#the-score-range-without-variants); the steps they serve in [README, *The user's workflow*](README.md#the-users-workflow).

## The reading

* **An image's table** (`TImageData::tiles`, `FillTiles` in `adTiles.cpp`): the picture's whole 64 px tiles (`TILE_SIZE`) from the top left corner, each a 64-bit hash of its pixels as B, G, R bytes, whose lowest bit says whether the tile holds detail: an 8 × 8 block whose luma spans 16 levels or more (`TILE_BLOCK_SIZE`, `TILE_DETAIL_RANGE`; whole-number luma, so a block on the limit falls on one side everywhere). An image with transparency is hashed over white when *Improve transparent image comparison* is on: what lies under a fully transparent pixel is not a difference.
* **Where it is kept**: in the image database (`FILE_VERSION` 15), 8 bytes per tile: 8 KB for a 2048 × 2048 picture. A record of an older build has none, so the first search after the upgrade reads and decodes every file once more (`TilesFillingNeed`, `FillTileTable`); nothing else of the record is made again.
* **A pair's reading** (`TTileReader`, for two files of one pixel size, neither turned): `sharedTiles`, the share of the tiles with detail in either file that are equal, and from half of them on (`TILE_LARGEST_SHARE_MIN`) `largestDifference`, the largest difference of one channel in one pixel, for which both files are decoded. None for two files with the same pixels. It depends on the two files alone, not on the algorithm or the score, and an aligned pair of one size has it too.

## The marks

In front of the number in the Difference column (`ResultMarks.cs`), with `!` (T78) first: the column cuts the end of a text that doesn't fit, and a mark cut off is a variant missed. The cell's tooltip says what the mark means and how much of the picture is the same.

| Mark | Rule | Says |
|---|---|---|
| `#` | half the tiles or more are equal, and some pixel is 24 levels apart | a part was edited, the rest is the same file's export |
| `=` | a fifth of the tiles or more are equal, not all, and no `#` | one export, or a JPEG saved again at its own settings |

The option *Mark a pair whose files are identical in places but not all over (# =)* (`adCompareOptions::tileMarks`) is on by default.

## The pairs no search shows

With *Show such pairs over the threshold too* (`adCompareOptions::tilePairs`, off by default) two images that share a fifth of their tiles (`TILE_PAIR_SHARE_MIN`) are a pair in the results whatever they score, with every algorithm: for the Extra step, since in the steps before it such a pair is only in the way.

* Each comparer keeps its own images by size (`TImageComparer::m_tiled`) and holds an image's table against theirs, beside whatever index the algorithm uses. The options that keep a pair out (folders, type, size, hard links) count here as well, and a pair the search has already found is not added twice.
* The pair gets the difference the algorithm gives it, however large (`WholeDifference`), with the peak reading where Butteraugli has one. Where the difference is over the threshold list's largest value, only this option shows it.
* The aligned search asks first whether an alignment makes it a pair (`TImageComparer_ButteraugliAligned::Finish`), and adds it plainly only where none does.
* A folder of animation frames holds tens of thousands of such pairs, and a full results list ends the search. So these pairs stop once the list is half full (`TResultStorage::HalfFull`), and the other half is left to the pairs under the threshold.

## The switch

A list in the tool bar, and *View > Pairs shown*: All, Unmarked, Marked, with how many each shows ("Unmarked: 120 of 134"). A marked pair has `!`, `#` or `=`; `*` (the explained score) is no variant mark, and a defect is unmarked.

* It filters in the interface only (`ResultsListView.SetResults`): the core has all results, and each shown row knows its result's index there.
* **A hidden pair is never acted on.** Its selection is taken off in the core whenever the list is filled, and the current result is always a shown one, or none. Deleting a file still removes every pair it is in, hidden ones included, and a group action takes the whole group.
* After an action the next shown pair is taken, as without the filter.
* It is at All at every start: a list that opens with pairs missing would look finished.

The decision log has the filter and the count of all rows on each `view` and `action`, and the two readings on each pair ([decision-log.md](decision-log.md), schema 10).

## Checks

* `tools/tile_cases.py`: drawn pairs through the core, each reading compared with `exact_part.py`'s; the pairs over the threshold with every algorithm; an older build's database; files locked or open elsewhere. Fails with the detail bit ignored, without file sharing, and with found pairs added again.
* `tools/ui_variant_marks_check.ps1`: marks, switch, actions and log in the running program. Fails with the row taken for the core's index, and with hidden pairs left selected.
* On the stored sets (the study's, the wide set's pixel art and manga, the layer variants, the same-settings JPEGs) the core's readings are `exact_part.py`'s, and on one animation's frames the pairs it finds are exactly those whose tables share a fifth.

## Limits

* A variant saved again or resized shares no tile: that is `!`'s case, or the aligned map's (T56).
* The limits were chosen on the sets they are measured on. On the user's decisions: the readings are in the log for that.
* A tile is coarse for a picture a few hundred pixels wide: under 64 px there is none, and at 128 px a changed tile is a quarter of the picture.
* The table is compared with every image of the same size: one size with tens of thousands of images takes time with the second option on.
