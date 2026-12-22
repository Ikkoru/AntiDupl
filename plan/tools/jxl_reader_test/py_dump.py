"""Dump what jxl_header.read(path, entropy=True) found, in the columns of
harness.cpp's dump, and compare two such dumps.

    py_dump.py list FILES.TSV ROOT OUT_LIST [extra folders...]
    py_dump.py dump LIST OUT.tsv [--base DIR] [--timeout SECONDS]
    py_dump.py compare CPP.tsv PY.tsv

list writes the paths of jxl_check.py scan's table under ROOT, and of
every .jxl file of the extra folders, one a line, for the harness and for
dump. compare exits 1 where a file differs in any field.
"""
import math
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import jxl_header  # noqa: E402

COLUMNS = (
    "storage container jbrd header width height xyb want_icc color_space "
    "extra_channels preview animation icc_size frame type modular flags "
    "do_ycbcr subsampling upsampling group_size_shift x_qm_scale passes "
    "frame_size toc_entries toc_permuted patches splines lf_dequant "
    "global_scale quant_dc frames_read toc_ok decoded stopped distance exact "
    "low high jpeg_quality jpeg_steps chroma followed epf_iters "
    "ec_upsampling trees shared_tree multiplier transforms delta_palette "
    "own_trees channel_properties trees_checked basis vardct_distance "
    "no_distance").split()
REAL = {"distance", "low", "high", "lf_dequant", "vardct_distance"}
SPACES = {"rgb": 0, "gray": 1, "xyb": 2, "unknown": 3}
DECODED = {"icc": 1, "toc_permutation": 2, "patches": 4, "splines": 8,
           "modular_trees": 16}
RUN_PAST = "a frame's sections run past the end of the codestream"


def num(value):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return "%.17g" % value
    if isinstance(value, (tuple, list)):
        return ",".join(num(v) for v in value)
    return str(value)


def row(path):
    info = jxl_header.read(path, True)
    header = "xyb" in info
    frame = "encoding" in info
    get = info.get
    space = get("color_space")
    if space is not None:
        space = SPACES[space] if space in SPACES else int(space[7:])
    stopped = info["stopped"]
    if stopped and stopped.startswith(RUN_PAST):
        stopped = RUN_PAST
    elif stopped and stopped.startswith("error"):
        stopped = "error"
    decoded = sum(DECODED[d] for d in info["entropy_decoded"])
    modular = get("encoding") == "modular"
    types = jxl_header.FRAME_TYPES
    # what the frame's trees showed, as far as they were read; the
    # transforms and the properties that tell channels apart a bit each
    trees = get("modular") or {}
    transforms = sum(1 << jxl_header.MODULAR_TRANSFORMS.index(name)
                     for name in trees.get("transforms", ()))
    properties = sum(1 << p for p in trees.get("properties", ())
                     if p in jxl_header.TREE_CHANNEL_PROPERTIES)
    out = {
        "storage": info.get("storage", "?"),
        "container": info["container"], "jbrd": info["jbrd"],
        "header": header, "width": get("width") if header else None,
        "height": get("height") if header else None,
        "xyb": get("xyb"), "want_icc": get("want_icc"), "color_space": space,
        "extra_channels": len(info["extra_channels"]) if header else None,
        "preview": get("preview") or None,
        "animation": bool(get("animation")) if header else None,
        "icc_size": get("icc_stream_size"),
        "frame": frame,
        "type": types.index(info["frame_type"]) if frame else None,
        "modular": modular if frame else None,
        "flags": get("flags"), "do_ycbcr": get("do_ycbcr"),
        "subsampling": get("subsampling"), "upsampling": get("upsampling"),
        "group_size_shift": get("group_size_shift"),
        "x_qm_scale": get("x_qm_scale"), "passes": get("passes"),
        "frame_size": get("frame_size"), "toc_entries": get("toc_entries"),
        "toc_permuted": get("toc_permuted"), "patches": get("patches"),
        "splines": get("splines"), "lf_dequant": get("lf_dequant"),
        "global_scale": get("global_scale"), "quant_dc": get("quant_dc"),
        "frames_read": get("frames_read"), "toc_ok": get("toc_ok"),
        "decoded": decoded, "stopped": stopped,
        "distance": get("distance"),
        "exact": get("distance_exact") if "distance" in info else None,
        "low": get("distance_range", (None, None))[0],
        "high": get("distance_range", (None, None))[1],
        "jpeg_quality": get("jpeg_quality"),
        "jpeg_steps": (info["jpeg_dc_steps"][:2]
                       if "jpeg_dc_steps" in info else None),
        "chroma": None,     # the Python reader has no such field
        "followed": info["stopped"] is None,
        "epf_iters": get("epf_iters"),
        "ec_upsampling": (max([1] + info["extra_channel_upsampling"])
                          if frame else None),
        "trees": "modular" in info if frame else None,
        "shared_tree": trees.get("tree"),
        "multiplier": trees.get("multiplier"),
        "transforms": transforms if trees else None,
        "delta_palette": trees.get("delta_palette"),
        "own_trees": trees.get("own_trees"),
        "channel_properties": properties if trees else None,
        "trees_checked": trees.get("checked"),
        "basis": get("distance_basis"),
        "vardct_distance": get("vardct_distance"),
        "no_distance": get("no_distance"),
    }
    return "\t".join(num(out[c]) for c in COLUMNS)


def worker(base, names, queue):
    for name in names:
        queue.put((name, None))             # started
        queue.put((name, row(os.path.join(base, name))))
    queue.put((None, None))


def dump(list_path, out_path, base, timeout):
    """One process reads the files; one that stays on a file longer than
    the timeout is ended, the file marked, and another carries on."""
    with open(list_path, encoding="utf-8") as handle:
        names = [line.rstrip("\r\n") for line in handle if line.strip()]
    done = {}
    todo = list(names)
    timed_out = []
    while todo:
        queue = multiprocessing.Queue()
        process = multiprocessing.Process(target=worker,
                                          args=(base, todo, queue))
        process.start()
        current = None
        while True:
            try:
                name, line = queue.get(timeout=timeout)
            except Exception:
                process.terminate()
                process.join()
                timed_out.append(current)
                done[current] = "TIMEOUT"
                break
            if name is None:
                process.join()
                break
            if line is None:
                current = name
            else:
                done[name] = line
        todo = [n for n in todo if n not in done]
    with open(out_path, "w", encoding="utf-8", newline="\n") as out:
        out.write("file\t" + "\t".join(COLUMNS) + "\n")
        for name in names:
            out.write(name + "\t" + done[name] + "\n")
    print("dumped %d files, %d timed out" % (len(names), len(timed_out)))


def load(path):
    rows = {}
    with open(path, encoding="utf-8") as handle:
        header = handle.readline().rstrip("\r\n").split("\t")
        for line in handle:
            cells = line.rstrip("\r\n").split("\t")
            rows[cells[0]] = dict(zip(header[1:], cells[1:]))
    return rows


def same(column, a, b):
    if a == b:
        return True
    if column == "chroma":
        return b == "-"
    if column in REAL and "-" not in (a, b):
        try:
            # MSVC's printf writes a NaN with its sign bit set as -nan(ind).
            xs = [float(v.replace("-nan(ind)", "nan")) for v in a.split(",")]
            ys = [float(v) for v in b.split(",")]
        except ValueError:
            return False
        return len(xs) == len(ys) and all(
            (math.isnan(x) and math.isnan(y)) or x == y
            or abs(x - y) <= 1e-9 * max(abs(x), abs(y))
            for x, y in zip(xs, ys))
    return False


def compare(cpp_path, py_path):
    cpp, py = load(cpp_path), load(py_path)
    names = [n for n in cpp if n in py]
    print("files in both: %d (C++ only %d, Python only %d)" % (
        len(names), len(cpp) - len(names), len(py) - len(names)))
    different = 0
    timeouts = 0
    exact_reals = 0
    by_column = {}
    shown = 0
    for name in names:
        a, b = cpp[name], py[name]
        if "storage" not in b:      # a TIMEOUT line
            timeouts += 1
            print("  Python timed out: %s (C++ stopped: %s)" % (
                name, a["stopped"]))
            continue
        bad = [c for c in COLUMNS if not same(c, a[c], b[c])]
        exact_reals += all(a[c] == b[c] for c in REAL)
        if bad:
            different += 1
            for c in bad:
                by_column[c] = by_column.get(c, 0) + 1
            if shown < 40:
                shown += 1
                print("  %s:" % name)
                for c in bad:
                    print("      %-16s C++ %s | Python %s" % (c, a[c], b[c]))
    compared = len(names) - timeouts
    print("compared %d: %d agree in every field, %d differ; Python timed "
          "out on %d" % (compared, compared - different, different, timeouts))
    print("real-valued fields identical to the last digit in %d" % exact_reals)
    if by_column:
        print("differing fields: " + ", ".join(
            "%s %d" % kv for kv in sorted(by_column.items())))
    return 1 if different else 0


def make_list(files_tsv, root, out_list, extra):
    paths = []
    with open(files_tsv, encoding="utf-8") as handle:
        handle.readline()
        for line in handle:
            paths.append(os.path.join(root, line.split("\t")[0]).replace(
                "/", "\\"))
    for folder in extra:
        for base, _, files in os.walk(folder):
            paths.extend(os.path.join(base, f) for f in sorted(files)
                         if f.lower().endswith(".jxl"))
    missing = [p for p in paths if not os.path.isfile(p)]
    with open(out_list, "w", encoding="utf-8", newline="\n") as out:
        out.write("\n".join(paths) + "\n")
    print("%d paths, %d missing" % (len(paths), len(missing)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if args[0] == "dump":
        base = args[args.index("--base") + 1] if "--base" in args else ""
        timeout = (float(args[args.index("--timeout") + 1])
                   if "--timeout" in args else 600)
        dump(args[1], args[2], base, timeout)
    elif args[0] == "compare":
        sys.exit(compare(args[1], args[2]))
    elif args[0] == "list":
        make_list(args[1], args[2], args[3], args[4:])
