"""Run AntiDupl's core (AntiDupl.dll) on a folder and print the duplicate pairs.

Usage:
    python core_search.py DLL_DIR USER_DIR SEARCH_DIR... [--size N] [--threshold N]
                          [--turbo 0|1] [--algorithm 0|1|3|4|5] [--runs N] [--use-db]
                          [--details] [--collect-threads N] [--compare-threads N]
                          [--transformed]
                          [--images FILE] [--butteraugli-size N] [--frame N]
                          [--any-ratio] [--across] [--shifted] [--compare-hardlinks]
                          [--hidden]

DLL_DIR     folder holding AntiDupl.dll (e.g. bin\\Release of a build)
USER_DIR    the engine's user folder (settings, image database); created if
            missing. Refuses the real %LOCALAPPDATA%\\AntiDupl.NET and any
            folder with an AntiDupl program next to it (an installed copy's).
SEARCH_DIR  folders to search (subfolders included), with compare-inside-one-
            folder on. A search stops at the core's resultCountMax results
            (100,000 by default), with the rest unscored and nothing said.
--size      reduced image size (AntiDupl's default 32; the user's 128)
--threshold threshold difference in % (default 1); fractions only with builds
            that take them (a double in the compare options)
--turbo     use libjpeg-turbo (default 1)
--algorithm 0 = mean square, 1 = SSIM (default 1), 3 = local colour (builds
            with it only), 4 = Butteraugli (builds with it only; the threshold
            is in Butteraugli's units, and the scores are kept in
            USER_DIR\\butteraugli.adp for the next run), 5 = Butteraugli with
            alignment (the same)
--runs      repeat the search N times in one engine (float-noise checks)
--use-db    like the GUI's "use database of image": load the image database
            from USER_DIR\\images\\<size>x<size> before each search and save it
            after, so a later run (another build, too) starts from the cache
--details   also print the search time, the defect results (files that did
            not decode are AD_DEFECT_UNKNOWN), and for every image in a result
            its type, size and non-empty EXIF fields
--collect-threads  number of threads that decode images (timing)
--compare-threads  number of threads that compare them; 0 is the core's
            default (all logical processors from 100,000 images or with
            --transformed, half of them otherwise)
--cache-mb N  the most memory Butteraugli keeps decoded images in, MB, 0
            for no limit (a core with the advanced option
            ButteraugliCacheSize; exits when the core doesn't keep N)
--cache-percent N  the share of the free memory it may take
            (ButteraugliCachePercent; exits likewise)
--transformed      also search rotated and mirrored copies ("Search rotated
            and mirror image dupls")
--images FILE      also write every image that is in a result, with the
            core's type, size, blockiness, blurring, quality label, a
            JPEG's chroma layout, and the record's lossy trace, quality
            number, codec kind and a JPEG's worth restored (with its bounds) and as it is,
            as UTF-8 TSV
--butteraugli-size N  longest side of the images Butteraugli compares
            (builds with T12 only; the build's default otherwise)
--frame N   Ignore frame width in % (AntiDupl's 0 to 12; default 0)
--any-ratio turns the "same aspect ratio only" filter off, as the user's
            settings do; crops and new canvases need it. Without it the
            filter is on, whatever the build's default, so that a command
            gives what it gave before builds changed their defaults
--across    compare images of different search folders only
--compare-hardlinks  turns off "Do not compare hardlinked duplicates"
--hidden    also searches hidden files and folders ("Search hidden
            folders/files")
--shifted   also search shifted copies ("Search shifted image dupls"; mean
            square and SSIM only)
--paths     prints each image's full path instead of its file name
--max-size N  the largest side searched, in pixels (8196 when not given,
            the core's former default, which leaves taller images out; the
            user's settings say 99999)
--alpha-ignored  turns off "Improve transparent image comparison": the
            colour under transparent pixels counts, as before the option
--ignore-transparent  turns on "Ignore areas with transparency in both
            images" (off in a fresh engine; needs the option above on)
--no-jpeg-history  turns off Options > Defects' "Find JPEG re-encodes":
            no image's pixels are read for an earlier JPEG save (builds
            with readJpegHistory only; exits on a core without it)
--aligned-level N  the aligned search's keypoint level, 1 and up, or 0 for
            Auto, the highest that fits in memory and the time limit (a fresh
            engine's); builds with levels print the level used, its memory
            and estimated time with --details
--aligned-time N  the aligned search's time limit for Auto, in minutes, 0
            for none (a fresh engine's is the core's default)
--tsv FILE  also writes the pairs to FILE in UTF-8: difference, transform,
            first and second path (the printed names lose what isn't ASCII),
            for a pair an explanation brought under the threshold its
            plain difference, the pair's peak reading where it has one, and
            the share of its tiles that are the same in both files and
            their largest difference where those were read, and how it was
            laid out: 1 for two laid over each other, 2 for two that are
            there only because they align
--no-explain  turns off the explained score of Butteraugli pairs over the
            threshold (builds with it only)
--no-peak   turns off the reading of where a Butteraugli pair's difference
            sits (builds with it only)
--no-tiles  turns off the reading of what a pair's files share bit for bit
            (builds with it only)
--tile-pairs  turns on the pairs that share tiles whatever their difference
            (off in a fresh engine; builds with it only)
--aligned-pairs  turns on the pairs whose pictures lie on each other
            whatever their difference (the aligned search; off in a fresh
            engine; builds with it only)
--drop-same-name  takes the pairs whose two files have the same name,
            extension aside, out of the results (printed, written and saved);
            a DeviantArt download name counts as the archive's (name_key)
--drop-pairs TSV  takes the pairs of another run's --tsv file out of the
            results, in either order (printed, written and saved): what a
            looser search adds to a stricter one
--filename-filter R  the Paths window's "Filename Filter (Regex)" for the
            search: files whose name matches R are left out
--refresh-filter R  sets that filter after the search and refreshes the
            results, as Search > Refresh results does
--min-size N  the smallest side searched, in pixels (64 when not given,
            the core's former default, which leaves small images out; the
            user's settings say 1)
--save-results FILE  saves the result list as an AntiDupl results file
            (.adr): saved as <profile>.adr in the profiles folder of a
            scratch settings folder, a build started with -s on that folder
            shows it. The file is read back at once, and the run fails
            unless it gives the same pairs, differences, plain
            differences, peak and tile readings
--settings defaults|expanded  takes the options below from a settings set
            (settings/<name>.json): defaults leaves them at the build's own
            defaults, expanded sets them as that file does (the user's
            settings without the options that leave pairs out). Each
            option given on the command line still wins. Without
            --settings the defaults above stay, so that commands written
            earlier give what they gave: --size, --threshold, --algorithm,
            --turbo, the ratio filter (--any-ratio), --max-size, --min-size.
            The set's name goes to stderr.

Prints one line per pair: difference with full precision, the 2-decimal value
the UI shows, and the two file names; for a pair found as a rotated or mirrored
copy, the transform's number (AD_TRANSFORM_*) after them, for a pair an
explanation brought under the threshold its plain difference, a peak
reading or a share of equal tiles over 0, and "laid" for two laid over each
other, "aligns" for two there only because they align. Output is ASCII-only.
"""
import argparse
import ctypes
import json
import os
import re
import sys
import time

MAX_PATH_EX = 32768
MAX_EXIF_SIZE = 260
AD_OPTIONS_SEARCH, AD_OPTIONS_COMPARE, AD_OPTIONS_DEFECT, AD_OPTIONS_ADVANCED = 0, 1, 2, 3
SEARCH_HIDDEN_OFFSET = 4                        # adSearchOptions: system, hidden, ...
AD_PATH_SEARCH = 0
AD_FILE_RESULT, AD_FILE_IMAGE_DATA_BASE = 1, 3
AD_LOCAL_ACTION_MISTAKE, AD_TARGET_SELECTED = 13, 1
AD_GLOBAL_ACTION_SET_HINT, AD_GLOBAL_ACTION_SET_GROUP, AD_GLOBAL_ACTION_REFRESH = 0, 1, 2
AD_SORT_BY_DIFFERENCE = 38
AD_RESULT_DEFECT_IMAGE, AD_RESULT_DUPL_IMAGE_PAIR = 1, 2
IMAGE_TYPES = ["NONE", "BMP", "GIF", "JPEG", "PNG", "TIFF", "EMF", "WMF", "EXIF", "ICON", "JP2", "PSD",
               "DDS", "TGA", "WEBP", "HEIF", "AVIF", "JXL"]
DEFECTS = ["NONE", "UNKNOWN", "JPEG_END_MARKER_IS_ABSENT", "BLOCKINESS", "BLURRING"]


def compare_options(threshold_type, shifted=False):
    class CompareOptions(ctypes.Structure):
        _fields_ = [("checkOnEquality", ctypes.c_int32), ("transformedImage", ctypes.c_int32)] + \
                   ([("shiftedImage", ctypes.c_int32)] if shifted else []) + \
                   [("sizeControl", ctypes.c_int32), ("typeControl", ctypes.c_int32),
                    ("ratioControl", ctypes.c_int32), ("thresholdDifference", threshold_type),
                    ("minimalImageSize", ctypes.c_int32), ("maximalImageSize", ctypes.c_int32),
                    ("compareInsideOneFolder", ctypes.c_int32), ("compareInsideOneSearchPath", ctypes.c_int32),
                    ("algorithmComparing", ctypes.c_int32)]
    return CompareOptions


# Builds with fractional thresholds hold it as a double (which also moves
# the fields after it); the others as a whole-percent int. Builds with the
# shifted search have one more flag before the threshold, in what is padding
# in the double layout, so there everything after it stays where it was.
INT_LAYOUTS = (compare_options(ctypes.c_int32, shifted=True), compare_options(ctypes.c_int32))
DOUBLE_LAYOUTS = (compare_options(ctypes.c_double, shifted=True), compare_options(ctypes.c_double))
# The core's defaults: the maximal image size and the aspect ratio filter,
# as builds before and after the defaults' change set them. What a fresh
# engine holds tells the layout; the search itself uses the former ones.
CORE_DEFAULTS = ((8196, 1), (99999, 0))
MINIMAL_IMAGE_SIZE_FORMER, MAXIMAL_IMAGE_SIZE_FORMER = 64, 8196
# What a run without --settings uses for the options a set can take.
FORMER = {"size": 32, "threshold": 1, "algorithm": 1, "turbo": 1, "ratio": 1,
          "max_size": MAXIMAL_IMAGE_SIZE_FORMER, "min_size": MINIMAL_IMAGE_SIZE_FORMER}
# A settings set's profile entries that a core search uses, and the option
# each one fills; the set's other entries are the program's alone.
SET_OPTIONS = {
    "compareoptions/algorithmcomparing": ("algorithm", lambda v: ALGORITHMS[v.lower()]),
    "compareoptions/thresholddifference": ("threshold", float),
    "compareoptions/ratiocontrol": ("ratio", lambda v: 1 if v.lower() == "true" else 0),
    "compareoptions/maximalimagesize": ("max_size", int),
    "compareoptions/minimalimagesize": ("min_size", int),
    "advancedoptions/reducedimagesize": ("size", int),
    "advancedoptions/uselibjpegturbo": ("turbo", lambda v: 1 if v.lower() == "true" else 0),
    "compareoptions/butterauglisize": ("butteraugli_size", int),
}
# The program's names for the algorithms (AlgorithmComparing), lower case.
ALGORITHMS = {name.lower(): number for name, number in
              (("SquaredSum", 0), ("SSIM", 1), ("LocalColor", 3), ("Butteraugli", 4), ("ButteraugliAligned", 5))}


def settings_options(name):
    """The options a run takes from settings set name: {} for defaults
    (the build's own), FORMER when no set is named."""
    if name is None:
        return dict(FORMER)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings", name + ".json")
    if not os.path.exists(path):
        sys.exit(f"no settings set '{name}' ({path})")
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    out = {}
    for key, value in spec.get("profile", {}).items():
        if key.lower() in SET_OPTIONS:
            option, convert = SET_OPTIONS[key.lower()]
            out[option] = convert(str(value))
    return out
# Builds with Butteraugli (T12) have its working size after the algorithm,
# in what is padding in the double layout of older builds.
BUTTERAUGLI_SIZE_OFFSET, BUTTERAUGLI_SIZES = 52, (512, 768)  # the defaults builds have had


def read_compare_options(core, h):
    """The engine's compare options in the layout its build uses, told by
    where the defaults land on a fresh engine: the maximal image size and
    the aspect ratio filter (either set of CORE_DEFAULTS), beside the type
    filter off, which the shifted flag moves. Also the buffer they are a view of: adOptionsSet gets the
    buffer, so fields this script doesn't know keep the values the engine
    gave."""
    buf = (ctypes.c_byte * 128)()  # room for every layout, the core writes the whole struct
    core.adOptionsGet(h, AD_OPTIONS_COMPARE, buf)
    for cls in DOUBLE_LAYOUTS + INT_LAYOUTS:
        options = cls.from_buffer(buf)
        if (options.maximalImageSize, options.ratioControl) in CORE_DEFAULTS and options.typeControl == 0:
            return options, buf
    sys.exit("unknown compare options layout")


class AdvancedOptions(ctypes.Structure):
    _fields_ = [("deleteToRecycleBin", ctypes.c_int32), ("mistakeDataBase", ctypes.c_int32),
                ("ratioResolution", ctypes.c_int32), ("compareThreadCount", ctypes.c_int32),
                ("collectThreadCount", ctypes.c_int32), ("reducedImageSize", ctypes.c_int32),
                ("undoQueueSize", ctypes.c_int32), ("resultCountMax", ctypes.c_int32),
                ("ignoreFrameWidth", ctypes.c_int32), ("useLibJpegTurbo", ctypes.c_int32),
                # Cores before the setting don't have it and leave it alone.
                ("butteraugliCacheSize", ctypes.c_int32), ("butteraugliCachePercent", ctypes.c_int32),
                # Room for fields a later core adds: adOptionsGet writes its
                # whole struct, and a shorter buffer here would be overrun.
                ("spare", ctypes.c_int32 * 16)]


class AlignedMemory(ctypes.Structure):
    """adAlignedMemory, of builds with levels chosen by memory alone."""
    _fields_ = [("wanted", ctypes.c_int32), ("used", ctypes.c_int32), ("wantedBytes", ctypes.c_uint64),
                ("usedBytes", ctypes.c_uint64), ("freeBytes", ctypes.c_uint64), ("imageCount", ctypes.c_uint64)]


class AlignedSearch(ctypes.Structure):
    """adAlignedSearch: the level chosen by memory and time, and the progress."""
    _fields_ = [("wanted", ctypes.c_int32), ("used", ctypes.c_int32), ("memoryLevel", ctypes.c_int32),
                ("timeLevel", ctypes.c_int32)] + [(n, ctypes.c_uint64) for n in (
                    "wantedBytes", "usedBytes", "freeBytes", "wantedSeconds", "usedSeconds", "topSeconds", "limitSeconds", "loadSeconds",
                    "imageCount", "alignedImages", "alignedSeconds")]


class ExifInfoW(ctypes.Structure):
    _fields_ = [("isEmpty", ctypes.c_int32)] + [
        (n, ctypes.c_wchar * MAX_EXIF_SIZE) for n in
        ("imageDescription", "equipMake", "equipModel", "softwareUsed", "dateTime", "artist", "userComment")]


def image_info(extra):
    """extra: how many fields the build has between blurring and the EXIF."""
    class ImageInfoW(ctypes.Structure):
        _fields_ = [("id", ctypes.c_size_t), ("path", ctypes.c_wchar * MAX_PATH_EX),
                    ("size", ctypes.c_uint64), ("time", ctypes.c_uint64), ("hash", ctypes.c_uint32),
                    ("type", ctypes.c_int32), ("width", ctypes.c_uint32), ("height", ctypes.c_uint32),
                    ("blockiness", ctypes.c_double), ("blurring", ctypes.c_double)] + \
                   [("compression", ctypes.c_int32), ("jpegQuality", ctypes.c_int32),
                    ("jpegQualityStandard", ctypes.c_int32), ("jpegTrace", ctypes.c_int32),
                    ("jpegChroma", ctypes.c_int32), ("lossyTrace", ctypes.c_int32),
                    ("codecKind", ctypes.c_int32), ("restoredQuality", ctypes.c_int32),
                    ("ownQuality", ctypes.c_int32), ("restoredLow", ctypes.c_int32),
                    ("restoredHigh", ctypes.c_int32)][:extra] + \
                   [("exifInfo", ExifInfoW)]
    return ImageInfoW


def result_layout(extra, tail):
    """tail: how many of the fields a result ends with the build has: the
    plain difference, the peak, the shared tiles, the largest difference
    and how the pair was laid out (the last fills what was padding, which a
    build without it leaves 0)."""
    class ResultW(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int32), ("first", image_info(extra)),
                    ("second", image_info(extra)),
                    ("defect", ctypes.c_int32), ("difference", ctypes.c_double), ("transform", ctypes.c_int32),
                    ("group", ctypes.c_size_t), ("groupSize", ctypes.c_size_t), ("hint", ctypes.c_int32)] + \
                   [("plainDifference", ctypes.c_double), ("peak", ctypes.c_double),
                    ("sharedTiles", ctypes.c_double), ("largestDifference", ctypes.c_int32),
                    ("aligned", ctypes.c_int32)][:tail]
    return ResultW


# Builds that classify how a file stores its image (T68) hold the class,
# a JPEG's quality and the JPEG trace in four more fields after blurring, which moves
# everything after them, and those that read a JPEG's chroma layout (T76) a
# fifth; which layout a build has is told from its first result
# (result_type). The fifth field fills what was padding, so the structure
# is as large with it as without. The two are told apart by the EXIF's
# isEmpty, 0 or 1: read with four fields, a build with five has its chroma
# field there, which is never 0 or 1 (adCompression.cpp, NO_CHROMA). So
# the layout with four is tried before the one with five. Builds that look
# for a lossy WebP or AVIF save in a lossless file's pixels have a sixth,
# which makes an image's record longer: read with another layout, a pair's
# second path is not where it is looked for. So do the two after it, what
# a lossy AVIF's or JPEG XL's headers show beside the number and what a
# JPEG is worth restored, and the three after those: what a JPEG is worth
# as it is and the bounds of its worth restored. Read with too few or too
# many of these, an image's EXIF does not read as the core fills it
# (exif_plausible).
# Builds with the explained score (T73) end a result with the pair's plain
# difference, those with the peak reading (T78) with that after it, and
# those with the tiles' reading (T56) with two more fields, each of which
# makes the structure longer: with one result any length reads it,
# and a longer one's last fields are then whatever the buffer held (zeros);
# with more, only the right length finds the second result where it is. So
# the longer layouts are tried first, on two results.
COMPRESSION = {1: "lossy?", 3: "palette", 4: "lossless"}
# The formats whose own quality the core reads, as the GUI names them.
CODEC = {14: "WebP", 15: "HEIC", 16: "AVIF"}
JXL = 17
RESULT_LAYOUTS = (result_layout(11, 5), result_layout(8, 5), result_layout(6, 5), result_layout(6, 2), result_layout(4, 2), result_layout(5, 2), result_layout(4, 1), result_layout(5, 1),
                  result_layout(4, 0), result_layout(5, 0), result_layout(0, 1), result_layout(0, 0))
CHROMA = {11: "4:4:4", 21: "4:2:2", 12: "4:4:0", 22: "4:2:0", 41: "4:1:1", 42: "4:1:0"}


def ascii(s):
    return s.encode("ascii", "replace").decode()


def describe(info):
    kind = IMAGE_TYPES[info.type] if 0 <= info.type < len(IMAGE_TYPES) else str(info.type)
    exif = [f"{n}={ascii(getattr(info.exifInfo, n))!r}" for n, _ in ExifInfoW._fields_[1:]
            if getattr(info.exifInfo, n)]
    return f"{ascii(os.path.basename(info.path))}: {kind} {info.width}x{info.height} exif: {' '.join(exif) or '-'}"


def exif_plausible(exif):
    """Whether an EXIF read with some layout makes sense: it says whether
    it is empty, and is empty exactly when it holds no text (the core
    clears the flag with the first text it stores). A layout with one
    field too few or too many before the EXIF reads every text two
    characters off, as empty or cut, under a flag that says otherwise."""
    texts = (exif.imageDescription, exif.equipMake, exif.equipModel, exif.softwareUsed, exif.dateTime, exif.artist, exif.userComment)
    return exif.isEmpty in (0, 1) and (exif.isEmpty == 1) == (not any(texts)) and \
        not any(t and ord(t[0]) < 32 for t in texts)


def plausible(result):
    """Whether a result read with some layout makes sense: a pair's second
    path is a Windows path, the type and image types are in range, the
    images' EXIF is as the core fills it."""
    pair = result.type == AD_RESULT_DUPL_IMAGE_PAIR
    p = result.second.path if pair else result.first.path
    return result.type in (AD_RESULT_DEFECT_IMAGE, AD_RESULT_DUPL_IMAGE_PAIR) and \
        (p[1:3] == ":\\" or p.startswith("\\\\")) and 0 <= result.first.type < len(IMAGE_TYPES) and \
        exif_plausible(result.first.exifInfo) and (not pair or exif_plausible(result.second.exifInfo))


def result_type(core, h):
    """The result layout of this build: the first that reads the first two
    results plausibly (a buffer for two of the longest layout holds two of
    any)."""
    longest = max(ctypes.sizeof(layout) for layout in RESULT_LAYOUTS)
    raw = (ctypes.c_byte * (2 * longest))()
    start, count = ctypes.c_size_t(0), ctypes.c_size_t(2)
    core.adResultGetW(h, ctypes.byref(start), raw, ctypes.byref(count))
    if count.value == 0:
        return RESULT_LAYOUTS[0]
    for layout in RESULT_LAYOUTS:
        size = ctypes.sizeof(layout)
        if all(plausible(layout.from_buffer_copy(bytes(raw)[i * size:(i + 1) * size])) for i in range(count.value)):
            return layout
    raise SystemExit("cannot tell this build's result layout")


def get_results(core, h):
    results, page_size = [], 256
    ResultW = result_type(core, h)
    while True:
        start, count = ctypes.c_size_t(len(results)), ctypes.c_size_t(page_size)
        page = (ResultW * page_size)()
        core.adResultGetW(h, ctypes.byref(start), page, ctypes.byref(count))
        results.extend(page[:count.value])
        if count.value < page_size:
            break
    return results


def name_key(path):
    """A file's name without its extension, with DeviantArt's download name
    (deviantart_<id>_<title>) read as the archive's (<date> <id> <title>)."""
    stem = os.path.splitext(os.path.basename(path))[0].casefold()
    m = re.match(r"(?:\d{4}\.\d\d\.\d\d |deviantart_)(\d+)[ _](.*)$", stem)
    return (m.group(1), m.group(2)) if m else stem


def same_name(r):
    return r.type == AD_RESULT_DUPL_IMAGE_PAIR and name_key(r.first.path) == name_key(r.second.path)


def drop_results(core, h, results, test, what):
    """Takes the results `test` picks out of the result list, through the
    core's Mistake action on them as a selection: the list then saves as the
    GUI would leave it. The action only adds them to the engine's mistake
    list, which this script never saves; it touches no file."""
    core.adSelectionSet.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_size_t, ctypes.c_int32]
    core.adResultApplyTo.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32]
    assert core.adSelectionSet(h, ctypes.byref(ctypes.c_size_t(0)), len(results), 0) == 0
    marked = [i for i, r in enumerate(results) if test(r)]
    for i in marked:
        assert core.adSelectionSet(h, ctypes.byref(ctypes.c_size_t(i)), 1, 1) == 0
    if marked:
        assert core.adResultApplyTo(h, AD_LOCAL_ACTION_MISTAKE, AD_TARGET_SELECTED) == 0
    left = get_results(core, h)
    if len(left) != len(results) - len(marked) or any(test(r) for r in left):
        sys.exit(f"dropping {what} left the wrong results")
    return left


def drop_same_name(core, h, results):
    """Takes the pairs whose files share a name (extension aside) out."""
    return drop_results(core, h, results, same_name, "the same-name pairs")


def read_pairs(tsv):
    """The pairs of a --tsv file, each as a set of its two paths."""
    with open(tsv, encoding="utf-8") as f:
        next(f)
        return {frozenset(os.path.normcase(p) for p in line.rstrip("\n").split("\t")[2:4]) for line in f}


def drop_pairs(core, h, results, pairs):
    """Takes out the pairs that are in `pairs` (read_pairs), whichever file
    is first."""
    def known(r):
        return r.type == AD_RESULT_DUPL_IMAGE_PAIR and \
            frozenset((os.path.normcase(r.first.path), os.path.normcase(r.second.path))) in pairs
    return drop_results(core, h, results, known, "the known pairs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll_dir")
    ap.add_argument("user_dir")
    ap.add_argument("search_dir", nargs="+")
    ap.add_argument("--size", type=int)
    ap.add_argument("--threshold", type=float)
    ap.add_argument("--turbo", type=int)
    ap.add_argument("--cache-mb", type=int)
    ap.add_argument("--cache-percent", type=int)
    ap.add_argument("--algorithm", type=int)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--use-db", action="store_true")
    ap.add_argument("--details", action="store_true")
    ap.add_argument("--collect-threads", type=int)
    ap.add_argument("--compare-threads", type=int)
    ap.add_argument("--transformed", action="store_true")
    ap.add_argument("--images")
    ap.add_argument("--butteraugli-size", type=int)
    ap.add_argument("--frame", type=int, default=0)
    ap.add_argument("--any-ratio", action="store_true")
    ap.add_argument("--across", action="store_true")
    ap.add_argument("--shifted", action="store_true")
    ap.add_argument("--compare-hardlinks", action="store_true")
    ap.add_argument("--hidden", action="store_true")
    ap.add_argument("--paths", action="store_true")
    ap.add_argument("--tsv")
    ap.add_argument("--no-explain", action="store_true")
    ap.add_argument("--no-peak", action="store_true")
    ap.add_argument("--no-tiles", action="store_true")
    ap.add_argument("--tile-pairs", action="store_true")
    ap.add_argument("--aligned-pairs", action="store_true")
    ap.add_argument("--max-size", type=int)
    ap.add_argument("--alpha-ignored", action="store_true")
    ap.add_argument("--ignore-transparent", action="store_true")
    ap.add_argument("--aligned-level", type=int)
    ap.add_argument("--no-jpeg-history", action="store_true")
    ap.add_argument("--aligned-time", type=int)
    ap.add_argument("--drop-same-name", action="store_true")
    ap.add_argument("--save-results")
    ap.add_argument("--drop-pairs")
    ap.add_argument("--min-size", type=int)
    ap.add_argument("--filename-filter")
    ap.add_argument("--refresh-filter")
    ap.add_argument("--settings", choices=("defaults", "expanded"))
    a = ap.parse_args()
    # The command line's options win over the set's; what neither names is
    # left as the engine has it (the build's defaults).
    chosen = settings_options(a.settings)
    for option in ("size", "threshold", "algorithm", "turbo", "max_size", "min_size", "butteraugli_size"):
        if getattr(a, option) is None and option in chosen:
            setattr(a, option, chosen[option])
    ratio = 0 if a.any_ratio else chosen.get("ratio")
    if a.settings:
        print(f"settings: {a.settings}", file=sys.stderr)

    real = os.path.normcase(os.path.join(os.environ.get("LOCALAPPDATA", ""), "AntiDupl.NET"))
    if os.path.normcase(os.path.abspath(a.user_dir)).startswith(real):
        sys.exit("refusing to use the real AntiDupl user folder")
    # An installed AntiDupl's own settings: a folder with the program next to
    # it (a portable install, such as the user's everyday personal build).
    parent = os.path.dirname(os.path.abspath(a.user_dir).rstrip("\\/"))
    if any(os.path.exists(os.path.join(parent, exe)) for exe in ("AntiDupl.NET.WinForms.exe", "AntiDupl.NET.exe")):
        sys.exit("refusing to use the settings folder of an installed AntiDupl (the program sits next to it)")
    os.makedirs(a.user_dir, exist_ok=True)
    # Given a folder that doesn't exist, the core searches elsewhere.
    for folder in a.search_dir:
        if not os.path.isdir(folder):
            sys.exit(f"no such folder: {folder}")

    os.add_dll_directory(os.path.abspath(a.dll_dir))
    core = ctypes.CDLL(os.path.join(os.path.abspath(a.dll_dir), "AntiDupl.dll"))
    core.adCreateW.restype = ctypes.c_void_p
    core.adCreateW.argtypes = [ctypes.c_wchar_p]
    for name in ("adRelease", "adSearch"):
        getattr(core, name).argtypes = [ctypes.c_void_p]
    core.adOptionsGet.argtypes = core.adOptionsSet.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p]
    core.adPathWithSubFolderSetW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_void_p, ctypes.c_size_t]
    core.adResultSort.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32]
    core.adResultGetW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p,
                                  ctypes.POINTER(ctypes.c_size_t)]
    core.adSaveW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_wchar_p]
    core.adLoadW.argtypes = [ctypes.c_void_p, ctypes.c_int32, ctypes.c_wchar_p, ctypes.c_int32]
    core.adClear.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    core.adResultApply.argtypes = [ctypes.c_void_p, ctypes.c_int32]

    h = core.adCreateW(os.path.abspath(a.user_dir))
    if not h:
        sys.exit("adCreateW failed")
    try:
        cmp_, cmp_buf = read_compare_options(core, h)
        if a.threshold is not None:
            if isinstance(cmp_, INT_LAYOUTS) and a.threshold != int(a.threshold):
                sys.exit("this build takes whole-percent thresholds only")
            cmp_.thresholdDifference = a.threshold if isinstance(cmp_, DOUBLE_LAYOUTS) else int(a.threshold)
        if a.algorithm is not None:
            cmp_.algorithmComparing = a.algorithm
        cmp_.compareInsideOneFolder = 1
        cmp_.compareInsideOneSearchPath = 0 if a.across else 1
        cmp_.checkOnEquality = 1
        cmp_.transformedImage = 1 if a.transformed else 0
        # Without --settings the former defaults unless asked otherwise, so
        # that a build with the newer ones gives the same results for the
        # same command (FORMER).
        if ratio is not None:
            cmp_.ratioControl = ratio
        if a.max_size is not None:
            cmp_.maximalImageSize = a.max_size
        if a.min_size is not None:
            cmp_.minimalImageSize = a.min_size
        if a.shifted:
            if not hasattr(cmp_, "shiftedImage"):
                sys.exit("this build has no shifted search")
            cmp_.shiftedImage = 1
        # The hard link flag comes after the algorithm, or after the working
        # size in builds with one; the transparency flag after it, both on in
        # a fresh engine of a build that has them; then the flag for ignoring
        # transparent areas, off (a build without it has no check here).
        hardlinks = 56 if ctypes.c_int32.from_buffer(cmp_buf, 52).value in BUTTERAUGLI_SIZES else 52
        if a.compare_hardlinks:
            flag = ctypes.c_int32.from_buffer(cmp_buf, hardlinks)
            if flag.value != 1:
                sys.exit("this build has no hard link option")
            flag.value = 0
        if a.alpha_ignored:
            flag = ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 4)
            if flag.value != 1:
                sys.exit("this build has no transparency option")
            flag.value = 0
        if a.ignore_transparent:
            ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 8).value = 1
        if a.aligned_level is not None:
            ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 12).value = a.aligned_level
        if a.aligned_time is not None:
            ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 16).value = a.aligned_time
        if a.no_explain:
            flag = ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 20)
            if flag.value != 1:
                sys.exit("this build has no explained score")
            flag.value = 0
        if a.no_peak:
            flag = ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 24)
            if flag.value != 1:
                sys.exit("this build has no peak reading")
            flag.value = 0
        if a.no_tiles or a.tile_pairs:
            # On in a fresh engine, and so the sign of a build that has both.
            flag = ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 28)
            if flag.value != 1:
                sys.exit("this build has no tile reading")
            flag.value = 0 if a.no_tiles else 1
            ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 32).value = 1 if a.tile_pairs else 0
        if a.aligned_pairs:
            ctypes.c_int32.from_buffer(cmp_buf, hardlinks + 36).value = 1
        if a.butteraugli_size is not None:
            size = ctypes.c_int32.from_buffer(cmp_buf, BUTTERAUGLI_SIZE_OFFSET)
            if not isinstance(cmp_, DOUBLE_LAYOUTS) or size.value not in BUTTERAUGLI_SIZES:
                sys.exit("this build has no Butteraugli working size")
            size.value = a.butteraugli_size
        assert core.adOptionsSet(h, AD_OPTIONS_COMPARE, cmp_buf) == 0
        # The core puts a value outside an option's range back to its
        # default without an error (TOption::Validate): a threshold of 1000
        # searches at 5, and the results look like a real run's.
        back = (ctypes.c_byte * len(cmp_buf))()
        core.adOptionsGet(h, AD_OPTIONS_COMPARE, back)
        if a.aligned_level is not None and ctypes.c_int32.from_buffer(back, hardlinks + 12).value != a.aligned_level:
            sys.exit("this build has no aligned level, or the level is out of its range")
        if a.aligned_time is not None and ctypes.c_int32.from_buffer(back, hardlinks + 16).value != a.aligned_time:
            sys.exit("this build has no aligned time limit, or the limit is out of its range")
        if a.aligned_pairs and ctypes.c_int32.from_buffer(back, hardlinks + 36).value != 1:
            sys.exit("this build has no pairs that align")
        if bytes(back) != bytes(cmp_buf):
            sys.exit("the core reset a compare option out of its range (the threshold goes to 50 at most)")
        if a.hidden:
            search_buf = (ctypes.c_byte * 256)()        # room for the file types any core has
            core.adOptionsGet(h, AD_OPTIONS_SEARCH, search_buf)
            ctypes.c_int32.from_buffer(search_buf, SEARCH_HIDDEN_OFFSET).value = 1
            assert core.adOptionsSet(h, AD_OPTIONS_SEARCH, search_buf) == 0
        adv = AdvancedOptions()
        core.adOptionsGet(h, AD_OPTIONS_ADVANCED, ctypes.byref(adv))
        if a.size is not None:
            adv.reducedImageSize = a.size
        if a.turbo is not None:
            adv.useLibJpegTurbo = a.turbo
        adv.mistakeDataBase = 0
        adv.ignoreFrameWidth = a.frame
        if a.collect_threads is not None:
            adv.collectThreadCount = a.collect_threads
        if a.compare_threads is not None:
            adv.compareThreadCount = a.compare_threads
        if a.cache_mb is not None:
            adv.butteraugliCacheSize = a.cache_mb
        if a.cache_percent is not None:
            adv.butteraugliCachePercent = a.cache_percent
        assert core.adOptionsSet(h, AD_OPTIONS_ADVANCED, ctypes.byref(adv)) == 0
        db_dir = os.path.join(os.path.abspath(a.user_dir), "images",
                              f"{adv.reducedImageSize}x{adv.reducedImageSize}")
        if a.cache_mb is not None or a.cache_percent is not None:
            back_adv = AdvancedOptions()
            core.adOptionsGet(h, AD_OPTIONS_ADVANCED, ctypes.byref(back_adv))
            if a.cache_mb is not None and back_adv.butteraugliCacheSize != a.cache_mb:
                sys.exit(f"the core keeps a cache limit of {back_adv.butteraugliCacheSize} MB, not {a.cache_mb}: "
                         "out of its range, or a core without the setting")
            if a.cache_percent is not None and back_adv.butteraugliCachePercent != a.cache_percent:
                sys.exit(f"the core keeps a cache of {back_adv.butteraugliCachePercent} %, not {a.cache_percent}: "
                         "out of its range, or a core without the setting")
        if a.no_jpeg_history:
            # adDefectOptions: six ints, and readJpegHistory as a seventh in
            # builds that have it (T68). A sentinel in the seventh tells
            # whether the core wrote one.
            defect = (ctypes.c_int32 * 16)()
            defect[6] = 12345
            core.adOptionsGet(h, AD_OPTIONS_DEFECT, defect)
            if defect[6] == 12345:
                sys.exit("--no-jpeg-history: this core has no such option")
            defect[6] = 0
            assert core.adOptionsSet(h, AD_OPTIONS_DEFECT, defect) == 0

        bufs = ((ctypes.c_wchar * (MAX_PATH_EX + 1)) * len(a.search_dir))()
        for buf, folder in zip(bufs, a.search_dir):
            p = os.path.abspath(folder)
            buf[:len(p)] = p
            buf[MAX_PATH_EX] = "\x01"                   # include subfolders
        assert core.adPathWithSubFolderSetW(h, AD_PATH_SEARCH, ctypes.byref(bufs), len(a.search_dir)) == 0
        if a.filename_filter is not None or a.refresh_filter is not None:
            core.adIgnoreFilenameFilterSetW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        if a.filename_filter is not None:
            assert core.adIgnoreFilenameFilterSetW(h, a.filename_filter) == 0

        for run in range(a.runs):
            if a.use_db:                                # same order as SearchExecuterForm
                os.makedirs(db_dir, exist_ok=True)
                core.adLoadW(h, AD_FILE_IMAGE_DATA_BASE, db_dir, 0)
            t0 = time.perf_counter()
            err = core.adSearch(h)
            if err:
                sys.exit(f"adSearch error {err}")
            if a.details:
                print(f"search took {time.perf_counter() - t0:.3f} s")
                if hasattr(core, "adAlignedSearchGet"):
                    s = AlignedSearch()
                    core.adAlignedSearchGet(ctypes.c_void_p(h), ctypes.byref(s))
                    if s.used:
                        print(f"aligned level {s.used} (wanted {s.wanted}, memory allows {s.memoryLevel}, time "
                              f"{s.timeLevel}), {s.imageCount} images: keypoints up to {s.usedBytes / 2**20:.0f} MB "
                              f"({s.wantedBytes / 2**20:.0f} MB wanted), {s.freeBytes / 2**20:.0f} MB free for them; "
                              f"estimated {s.loadSeconds} s to load, {s.usedSeconds} s to align ({s.wantedSeconds} s wanted, limit {s.limitSeconds} s); "
                              f"aligned {s.alignedImages} images in {s.alignedSeconds} s")
                elif hasattr(core, "adAlignedMemoryGet"):
                    memory = AlignedMemory()
                    core.adAlignedMemoryGet(ctypes.c_void_p(h), ctypes.byref(memory))
                    if memory.used:
                        print(f"aligned level {memory.used} (wanted {memory.wanted}), {memory.imageCount} images: keypoints up to "
                              f"{memory.usedBytes / 2**20:.0f} MB ({memory.wantedBytes / 2**20:.0f} MB wanted), "
                              f"{memory.freeBytes / 2**20:.0f} MB free for them")
            # As the GUI does after a search. NOT optional for a saved list:
            # a pair without a group fails the core's check when the results
            # file loads (invalid file format), and the GUI then shows none.
            core.adResultApply(h, AD_GLOBAL_ACTION_SET_GROUP)
            core.adResultApply(h, AD_GLOBAL_ACTION_SET_HINT)
            if a.refresh_filter is not None:              # as Search > Refresh results
                assert core.adIgnoreFilenameFilterSetW(h, a.refresh_filter) == 0
                assert core.adResultApply(h, AD_GLOBAL_ACTION_REFRESH) == 0
            if a.use_db:
                err = core.adSaveW(h, AD_FILE_IMAGE_DATA_BASE, db_dir)
                if err:
                    sys.exit(f"saving the image database failed: error {err}")
                core.adClear(h, AD_FILE_IMAGE_DATA_BASE)
            core.adResultSort(h, AD_SORT_BY_DIFFERENCE, 1)
            results = get_results(core, h)
            if a.drop_same_name:
                results = drop_same_name(core, h, results)
            if a.drop_pairs:
                results = drop_pairs(core, h, results, read_pairs(a.drop_pairs))
            if a.save_results:
                err = core.adSaveW(h, AD_FILE_RESULT, os.path.abspath(a.save_results))
                if err:
                    sys.exit(f"saving the results failed: error {err}")
                # The file must give the list back as it was saved.
                core.adClear(h, AD_FILE_RESULT)
                err = core.adLoadW(h, AD_FILE_RESULT, os.path.abspath(a.save_results), 0)
                if err:
                    sys.exit(f"loading the saved results failed: error {err}")
                core.adResultSort(h, AD_SORT_BY_DIFFERENCE, 1)

                def saved(r):
                    return (r.type, r.first.path, r.second.path, r.difference, getattr(r, "plainDifference", 0),
                            getattr(r, "peak", 0), getattr(r, "sharedTiles", 0), getattr(r, "largestDifference", 0),
                            getattr(r, "aligned", 0), r.transform)
                if sorted(map(saved, get_results(core, h))) != sorted(map(saved, results)):
                    sys.exit("the saved results, read back, are not the list that was saved")
            if a.runs > 1:
                print(f"-- run {run + 1}")
            images = {}
            values = {}
            if a.tsv:
                with open(a.tsv, "w", encoding="utf-8", newline="\n") as f:
                    f.write("difference\ttransform\tfirst\tsecond\tplain\tpeak\ttiles\tlargest\taligned\n")
                    for r in results:
                        if r.type == AD_RESULT_DUPL_IMAGE_PAIR:
                            plain, peak = getattr(r, "plainDifference", 0), getattr(r, "peak", 0)
                            tiles, largest = getattr(r, "sharedTiles", 0), getattr(r, "largestDifference", 0)
                            f.write(f"{r.difference:.9f}\t{r.transform}\t{r.first.path}\t{r.second.path}\t"
                                    f"{f'{plain:.9f}' if plain > r.difference else ''}\t"
                                    f"{f'{peak:.9f}' if peak > 0 else ''}\t"
                                    f"{f'{tiles:.9f}' if tiles > 0 else ''}\t{largest or ''}\t{getattr(r, 'aligned', 0) or ''}\n")
            for r in results:
                values[r.first.path] = r.first
                if r.type == AD_RESULT_DEFECT_IMAGE:
                    if a.details:
                        defect = DEFECTS[r.defect] if 0 <= r.defect < len(DEFECTS) else str(r.defect)
                        print(f"defect {defect}  {describe(r.first)}")
                    continue
                if r.type != AD_RESULT_DUPL_IMAGE_PAIR:
                    continue
                values[r.second.path] = r.second
                images[r.first.path] = describe(r.first)
                images[r.second.path] = describe(r.second)
                n1, n2 = r.first.path, r.second.path
                if not a.paths:
                    n1, n2 = os.path.basename(n1), os.path.basename(n2)
                transform = f"  transform {r.transform}" if r.transform else ""
                plain = getattr(r, "plainDifference", 0)
                explained = f"  plain {plain:.9f}" if plain > r.difference else ""
                peak = getattr(r, "peak", 0)
                peak = f"  peak {peak:.9f}" if peak > 0 else ""
                tiles = getattr(r, "sharedTiles", 0)
                tiles = f"  tiles {tiles:.6f} largest {r.largestDifference}" if tiles > 0 else ""
                laid = ("", "  laid", "  aligns")[getattr(r, "aligned", 0)]
                print(f"{r.difference:.9f}  shows {r.difference:.2f}  {ascii(n1)} | {ascii(n2)}{transform}{explained}{peak}{tiles}{laid}")
            if a.details:
                for path in sorted(images):
                    print(f"  {images[path]}")
            if a.images:
                with open(a.images, "w", encoding="utf-8", newline="\n") as f:
                    f.write("path\ttype\twidth\theight\tblockiness\tblurring\tquality\tchroma\tlossy_trace\tnumber\tkind\trestored\town\tlow\thigh\n")
                    for path in sorted(values):
                        i = values[path]
                        kind = IMAGE_TYPES[i.type] if 0 <= i.type < len(IMAGE_TYPES) else str(i.type)
                        # As the GUI shows it; empty for a build without the fields.
                        c = getattr(i, "compression", 0)
                        codec_kind = getattr(i, "codecKind", 0)
                        q = (("q" if i.jpegQualityStandard else "~q") + str(i.jpegQuality)) if c == 2 \
                            else (f"~q{i.jpegQuality} in JXL" if i.jpegQuality > 0 else "JPEG in JXL") if c == 1 and i.type == JXL and codec_kind == 3 \
                            else f"JXL {'' if codec_kind == 1 else '~'}q{i.jpegQuality}" if c == 1 and i.type == JXL and i.jpegQuality > 0 \
                            else f"{CODEC[i.type]} q{i.jpegQuality}" if c == 1 and i.type in CODEC and i.jpegQuality > 0 \
                            else COMPRESSION.get(c, "")
                        if getattr(i, "jpegTrace", 0) > 0 and (c == 4 or i.jpegTrace <= i.jpegQuality - 5):
                            q = f"q{i.jpegTrace} in " + ("LL" if c == 4 else q)
                        elif c == 4 and getattr(i, "lossyTrace", 0) > 0:
                            q = "WebP in LL" if i.lossyTrace >= 316 else "WebP? in LL"
                        if c == 2 and i.type == JXL:
                            q += " in JXL"
                        # A JPEG's chroma layout; empty for another file,
                        # a JPEG that states none, a build without the field.
                        chroma = getattr(i, "jpegChroma", -1)
                        chroma = CHROMA.get(chroma, str(chroma) if chroma > 10 else "")
                        # The lossy trace as the record holds it; empty for
                        # a build without the field.
                        lossy = getattr(i, "lossyTrace", "")
                        number = getattr(i, "jpegQuality", "")
                        restored = getattr(i, "restoredQuality", "")
                        f.write(f"{path}\t{kind}\t{i.width}\t{i.height}\t{i.blockiness}\t{i.blurring}\t{q}\t{chroma}\t{lossy}"
                                f"\t{number}\t{getattr(i, 'codecKind', '')}\t{restored}\t{getattr(i, 'ownQuality', '')}"
                                f"\t{getattr(i, 'restoredLow', '')}\t{getattr(i, 'restoredHigh', '')}\n")
    finally:
        core.adRelease(h)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
