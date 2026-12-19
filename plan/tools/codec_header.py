"""The quality a lossy WebP, AVIF or HEIC file was saved with, read from
its headers without decoding (plan/08-lower-quality.md): what the core's
adCodecQuality.cpp does, in Python, to check it against.

    py -3 codec_header.py FILE...

One line per file: the path, the format, the quantiser as the codec has it
(WebP: VP8's base index 0-127, and the four segments' when it uses them;
AVIF: AV1's base_q_idx 0-255; HEIC: HEVC's slice QP, the mean over the
tiles; for both, whether blocks may differ from it), whether the file is
lossless, and the number on the format's usual scale (own_quality).

read(path or bytes) returns the same as a dict; None for another format or
a file it can't follow.
"""
import struct
import sys


class Bits:
    """Bits of a byte string, the highest first."""

    def __init__(self, data):
        self.data, self.pos = data, 0

    def u(self, n):
        v = 0
        for _ in range(n):
            byte = self.pos >> 3
            if byte >= len(self.data):
                raise ValueError("past the end")
            v = v << 1 | self.data[byte] >> (7 - (self.pos & 7)) & 1
            self.pos += 1
        return v

    def ue(self):
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 32:
                raise ValueError("no Exp-Golomb code")
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self):
        v = self.ue()
        return (v + 1) // 2 if v & 1 else -(v // 2)


# ------------------------------------------------------------------ WebP

class BoolDecoder:
    """VP8's arithmetic decoder (RFC 6386, section 7), for its header."""

    def __init__(self, data):
        self.data, self.pos = data, 2
        self.value = data[0] << 8 | data[1]
        self.range, self.count = 255, 0

    def bit(self, probability=128):
        split = 1 + ((self.range - 1) * probability >> 8)
        if self.value >= split << 8:
            r = 1
            self.range -= split
            self.value -= split << 8
        else:
            r = 0
            self.range = split
        while self.range < 128:
            self.value <<= 1
            self.range <<= 1
            self.count += 1
            if self.count == 8:
                self.count = 0
                if self.pos < len(self.data):
                    self.value |= self.data[self.pos]
                self.pos += 1
        return r

    def u(self, n):
        v = 0
        for _ in range(n):
            v = v << 1 | self.bit()
        return v

    def signed(self, n):
        v = self.u(n)
        return -v if self.bit() else v


def vp8(data):
    """A VP8 key frame's quantiser indices: the base, and each segment's."""
    if len(data) < 12 or data[0] & 1 or data[3:6] != b"\x9d\x01\x2a":
        return None
    d = BoolDecoder(data[10:])
    d.u(2)  # colour space, clamping
    absolute, segment = 0, None
    if d.bit():
        update_map, update_data = d.bit(), d.bit()
        if update_data:
            absolute = d.bit()
            segment = [d.signed(7) if d.bit() else 0 for _ in range(4)]
            for _ in range(4):
                if d.bit():
                    d.signed(6)
        if update_map:
            for _ in range(3):
                if d.bit():
                    d.u(8)
    d.u(1 + 6 + 3)  # the loop filter
    if d.bit() and d.bit():
        for _ in range(8):
            if d.bit():
                d.signed(6)
    d.u(2)  # partitions
    base = d.u(7)
    if segment is None:
        return base, [base]
    return base, [min(max(v if absolute else base + v, 0), 127) for v in segment]


def webp(data):
    def chunks(pos, end):
        while pos + 8 <= end:
            name, length = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
            if name == b"VP8L":
                return {"format": "webp", "lossless": True, "quantiser": 0, "segments": []}
            if name == b"VP8 ":
                q = vp8(data[pos + 8:pos + 8 + min(length, 4096)])
                return q and {"format": "webp", "lossless": False, "quantiser": q[0], "segments": q[1]}
            if name == b"ANMF":
                return chunks(pos + 24, min(pos + 8 + length, end))
            pos += 8 + length + (length & 1)
        return None
    return chunks(12, len(data))


# ------------------------------------------------------- ISO media boxes

def boxes(data, pos, end):
    while pos + 8 <= end:
        size, name = struct.unpack_from(">I4s", data, pos)
        head = 8
        if size == 1:
            size, head = struct.unpack_from(">Q", data, pos + 8)[0], 16
        elif size == 0:
            size = end - pos
        if size < head or pos + size > end:
            return
        yield name, pos + head, pos + size
        pos += size


def items(data):
    """The primary picture's coded items: (type, its bytes, its properties)."""
    meta = next(((a, b) for n, a, b in boxes(data, 0, len(data)) if n == b"meta"), None)
    if meta is None:
        return []
    top = {n: (a, b) for n, a, b in boxes(data, meta[0] + 4, meta[1])}

    def number(pos, size):
        return int.from_bytes(data[pos:pos + size], "big"), pos + size

    a, b = top[b"pitm"]
    primary = number(a + 4, 2 if data[a] == 0 else 4)[0]

    kinds = {}
    a, b = top[b"iinf"]
    for n, x, y in boxes(data, a + (6 if data[a] == 0 else 8), b):
        if n == b"infe" and data[x] >= 2:
            item, p = number(x + 4, 2 if data[x] == 2 else 4)
            kinds[item] = data[p + 2:p + 6]

    places = {}
    a, b = top[b"iloc"]
    version = data[a]
    offset_size, length_size = data[a + 4] >> 4, data[a + 4] & 15
    base_size, index_size = data[a + 5] >> 4, data[a + 5] & 15 if version else 0
    count, p = number(a + 6, 2 if version < 2 else 4)
    for _ in range(count):
        item, p = number(p, 2 if version < 2 else 4)
        method = 0
        if version:
            method, p = number(p, 2)
        p += 2
        base, p = number(p, base_size)
        extents, p = number(p, 2)
        for i in range(extents):
            p += index_size
            offset, p = number(p, offset_size)
            length, p = number(p, length_size)
            if i == 0:
                places[item] = (method & 15, base + offset, length)

    links = {}
    if b"iref" in top:
        a, b = top[b"iref"]
        wide = 4 if data[a] else 2
        for n, x, y in boxes(data, a + 4, b):
            source, p = number(x, wide)
            count, p = number(p, 2)
            if n == b"dimg":
                links[source] = [number(p + wide * i, wide)[0] for i in range(count)]

    properties, own = [], {}
    a, b = top[b"iprp"]
    for n, x, y in boxes(data, a, b):
        if n == b"ipco":
            properties = [(m, u, v) for m, u, v in boxes(data, x, y)]
        elif n == b"ipma":
            version, flags = data[x], data[x + 3]
            count, p = number(x + 4, 4)
            for _ in range(count):
                item, p = number(p, 2 if version < 1 else 4)
                amount, p = number(p, 1)
                for _ in range(amount):
                    index, p = number(p, 2 if flags & 1 else 1)
                    own.setdefault(item, []).append(index & (0x7FFF if flags & 1 else 0x7F))

    result = []
    idat = top.get(b"idat", (0, 0))[0]
    for item in links.get(primary, [primary]) if kinds.get(primary) in (b"grid", b"iovl") else [primary]:
        method, offset, length = places.get(item, (9, 0, 0))
        if method > 1:
            continue
        offset += idat if method == 1 else 0
        used = {properties[i - 1][0]: data[properties[i - 1][1]:properties[i - 1][2]]
                for i in own.get(item, []) if 0 < i <= len(properties)}
        result.append((kinds.get(item), data[offset:offset + min(length, 1 << 16)], used))
    return result


# ------------------------------------------------------------------ HEVC

def unescaped(nal):
    """A NAL unit's bytes without the emulation prevention ones."""
    out, zeros = bytearray(), 0
    for v in nal:
        if zeros >= 2 and v == 3:
            zeros = 0
            continue
        zeros = zeros + 1 if v == 0 else 0
        out.append(v)
    return bytes(out)


def hevc_sps(b):
    """(chroma layouts, separate planes, SAO): what a slice header needs."""
    b.u(16 + 4)
    layers = b.u(3)
    b.u(1 + 88 + 8)
    present = [(b.u(1), b.u(1)) for _ in range(layers)]
    if layers:
        b.u(2 * (8 - layers))
    for profile, level in present:
        b.u(88 * profile + 8 * level)
    b.ue()
    chroma = b.ue()
    separate = b.u(1) if chroma == 3 else 0
    b.ue(), b.ue()
    if b.u(1):
        for _ in range(4):
            b.ue()
    b.ue(), b.ue(), b.ue()
    for _ in range(layers + 1 if b.u(1) else 1):
        b.ue(), b.ue(), b.ue()
    for _ in range(6):
        b.ue()
    if b.u(1) and b.u(1):  # scaling lists
        for size in range(4):
            for _ in range(0, 6, 3 if size == 3 else 1):
                if not b.u(1):
                    b.ue()
                    continue
                if size > 1:
                    b.se()
                for _ in range(min(64, 1 << (4 + (size << 1)))):
                    b.se()
    b.u(1)
    return chroma, separate, b.u(1)


def hevc_pps(b):
    b.u(16)
    b.ue(), b.ue()
    b.u(1)
    output, extra = b.u(1), b.u(3)
    b.u(2)
    b.ue(), b.ue()
    qp = 26 + b.se()
    b.u(2)
    return {"output": output, "extra": extra, "qp": qp, "varies": b.u(1)}


def hevc(config, data):
    """(slice QP, whether blocks may have their own) of an hvc1 item."""
    length_size = (config[21] & 3) + 1
    sps = pps = None
    pos = 23
    for _ in range(config[22]):
        kind = config[pos] & 63
        count = config[pos + 1] << 8 | config[pos + 2]
        pos += 3
        for _ in range(count):
            size = config[pos] << 8 | config[pos + 1]
            nal = Bits(unescaped(config[pos + 2:pos + 2 + size]))
            pos += 2 + size
            if kind == 33 and sps is None:
                sps = hevc_sps(nal)
            elif kind == 34 and pps is None:
                pps = hevc_pps(nal)
    pos = 0
    while pos + length_size + 2 < len(data):
        size = int.from_bytes(data[pos:pos + length_size], "big")
        pos += length_size
        kind = data[pos] >> 1 & 63
        if 16 <= kind <= 21:
            b = Bits(unescaped(data[pos:pos + 64]))
            b.u(16)
            if not b.u(1):  # not the picture's first slice
                return None
            b.u(1)
            b.ue()
            b.u(pps["extra"])
            b.ue()
            b.u(pps["output"])
            b.u(2 * sps[1])
            if kind not in (19, 20):
                return None  # its header goes on with picture order counts
            if sps[2]:
                b.u(1)
                if sps[0] and not sps[1]:
                    b.u(1)
            return pps["qp"] + b.se(), bool(pps["varies"])
        pos += size
    return None


# ------------------------------------------------------------------- AV1

def av1_units(data):
    pos = 0
    while pos < len(data):
        head = data[pos]
        pos += 2 if head & 4 else 1
        if head & 2:
            size = shift = 0
            while True:
                v = data[pos]
                pos += 1
                size |= (v & 127) << shift
                shift += 7
                if v < 128:
                    break
        else:
            size = len(data) - pos
        yield head >> 3 & 15, data[pos:pos + size]
        pos += size


def av1_sequence(b):
    s = {"profile": b.u(3)}
    b.u(1)
    s["reduced"] = b.u(1)
    s["decoder_model"] = s["equal_interval"] = 0
    s["time_bits"] = 0
    points = [0]
    if s["reduced"]:
        b.u(5)
    else:
        if b.u(1):  # timing
            b.u(64)
            s["equal_interval"] = b.u(1)
            if s["equal_interval"]:
                zeros = 0
                while not b.u(1):
                    zeros += 1
                b.u(zeros)
            s["decoder_model"] = b.u(1)
            if s["decoder_model"]:
                delay = b.u(5) + 1
                b.u(32)
                s["removal_bits"] = b.u(5) + 1
                s["time_bits"] = b.u(5) + 1
        display = b.u(1)
        points = []
        for _ in range(b.u(5) + 1):
            point = b.u(12)
            if b.u(5) > 7:
                b.u(1)
            has = 0
            if s["decoder_model"]:
                has = b.u(1)
                if has:
                    b.u(2 * delay + 1)
            points.append((point, has))
            if display and b.u(1):
                b.u(4)
    s["points"] = points
    wide, high = b.u(4) + 1, b.u(4) + 1
    s["wide"], s["high"] = wide, high
    s["width"], s["height"] = b.u(wide) + 1, b.u(high) + 1
    s["ids"] = 0
    if not s["reduced"]:
        s["ids"] = b.u(1)
        if s["ids"]:
            s["delta_id"] = b.u(4) + 2
            s["id"] = b.u(3) + s["delta_id"] + 1
    s["sb128"] = b.u(1)
    b.u(2)
    s["screen"], s["integer"], s["order"] = 2, 2, 0
    if not s["reduced"]:
        b.u(4)
        order = b.u(1)
        if order:
            b.u(2)
        s["screen"] = 2 if b.u(1) else b.u(1)
        if s["screen"]:
            s["integer"] = 2 if b.u(1) else b.u(1)
        if order:
            s["order"] = b.u(3) + 1
    s["superres"] = b.u(1)
    b.u(2)
    # colour
    deep = b.u(1)
    twelve = b.u(1) if s["profile"] == 2 and deep else 0
    s["mono"] = 0 if s["profile"] == 1 else b.u(1)
    matrix = 2
    if b.u(1):
        primaries, transfer, matrix = b.u(8), b.u(8), b.u(8)
        srgb = primaries == 1 and transfer == 13 and matrix == 0
    else:
        srgb = False
    s["separate_delta"] = 0
    if s["mono"]:
        b.u(1)
        sub = (1, 1)
    elif srgb:
        sub = (0, 0)
        s["separate_delta"] = b.u(1)
    else:
        b.u(1)
        if s["profile"] == 0:
            sub = (1, 1)
        elif s["profile"] == 1:
            sub = (0, 0)
        elif twelve:
            x = b.u(1)
            sub = (x, b.u(1) if x else 0)
        else:
            sub = (1, 0)
        if sub == (1, 1):
            b.u(2)
        s["separate_delta"] = b.u(1)
    s["identity"] = matrix == 0
    s["chroma"] = {(1, 1): 22, (1, 0): 21, (0, 0): 11}[sub]
    return s


def av1_tiles(b, s, width, height):
    """tile_info(), to get past it."""
    cols4, rows4 = 2 * ((width + 7) >> 3), 2 * ((height + 7) >> 3)
    shift = 5 if s["sb128"] else 4
    cols, rows = (cols4 + (1 << shift) - 1) >> shift, (rows4 + (1 << shift) - 1) >> shift
    size = shift + 2
    most_wide, most_area = 4096 >> size, 4096 * 2304 >> 2 * size

    def log2(unit, target):
        k = 0
        while unit << k < target:
            k += 1
        return k

    low = log2(most_wide, cols)
    low_tiles = max(low, log2(most_area, rows * cols))
    if b.u(1):
        c = low
        while c < log2(1, min(cols, 64)) and b.u(1):
            c += 1
        tile = (cols + (1 << c) - 1) >> c
        c = log2(1, -(-cols // tile))
        r = max(low_tiles - c, 0)
        while r < log2(1, min(rows, 64)) and b.u(1):
            r += 1
        tile = (rows + (1 << r) - 1) >> r
        r = log2(1, -(-rows // tile))
    else:
        def uneven(total, most):
            start = widest = count = 0
            while start < total:
                n = min(total - start, most)
                w = n.bit_length() - 1 if n > 1 else 0
                m = (1 << w + 1) - n if n > 1 else 1
                v = b.u(w) if n > 1 else 0
                if n > 1 and v >= m:
                    v = (v << 1) - m + b.u(1)
                widest = max(widest, v + 1)
                start += v + 1
                count += 1
            return count, widest
        count, widest = uneven(cols, most_wide)
        c = log2(1, count)
        area = rows * cols >> low_tiles + 1 if low_tiles else rows * cols
        r = log2(1, uneven(rows, max(area // widest, 1))[0])
    if c or r:
        b.u(c + r + 2)


def av1_blocks_differ(b, s, base):
    """(whether blocks may be coded at another quantiser than base_q_idx:
    a segment with a quantiser of its own, or a delta sent per superblock;
    the luma quantiser matrix's level 0-15, None for flat steps: a lower
    level takes the high frequencies in coarser steps than base_q_idx
    says). Read from where the frame header's quantiser deltas end; a
    header cut short says (False, None)."""
    matrix = None
    try:
        if b.u(1):  # quantiser matrices
            matrix = b.u(4)
            b.u(4 + (4 if s["separate_delta"] else 0))
        differ = False
        if b.u(1):  # segmentation; an intra frame always sends its data
            for _ in range(8):
                for bits, signed in ((8, 1), (6, 1), (6, 1), (6, 1), (6, 1), (3, 0), (0, 0), (0, 0)):
                    if b.u(1):
                        value = b.u(bits + signed)
                        differ = differ or (bits == 8 and value != 0)
        return differ or bool(base > 0 and b.u(1)), matrix
    except ValueError:
        return False, matrix


def av1_frame(b, s):
    """(base_q_idx, whether the frame is lossless, av1_blocks_differ's
    two, the luma DC step's and the chroma steps' offsets from it)."""
    screen = s["screen"]
    if s["reduced"]:
        update = not b.u(1)
        if screen == 2:
            screen = b.u(1)
        if screen and s["integer"] == 2:
            b.u(1)
        override = 0
    else:
        if b.u(1):
            return None
        kind, shown = b.u(2), b.u(1)
        if kind not in (0, 2):
            return None
        if shown and s["decoder_model"] and not s["equal_interval"]:
            b.u(s["time_bits"])
        if not shown:
            b.u(1)
        error = 1 if kind == 0 and shown else b.u(1)
        update = not b.u(1)
        if screen == 2:
            screen = b.u(1)
        if screen and s["integer"] == 2:
            b.u(1)
        if s["ids"]:
            b.u(s["id"])
        override = b.u(1)
        b.u(s["order"])
        if s["decoder_model"] and b.u(1):
            for _, has in s["points"]:
                if has:
                    b.u(s["removal_bits"])
        flags = 255 if kind == 0 and shown else b.u(8)
        if flags != 255 and error and s["order"]:
            for _ in range(8):
                b.u(s["order"])
    width, height = s["width"], s["height"]
    if override:
        width, height = b.u(s["wide"]) + 1, b.u(s["high"]) + 1
    full = width
    if s["superres"] and b.u(1):
        divisor = b.u(3) + 9
        width = (width * 8 + divisor // 2) // divisor
    if b.u(1):
        b.u(32)
    if screen and full == width:
        b.u(1)
    if not s["reduced"] and update:
        b.u(1)
    av1_tiles(b, s, width, height)
    base = b.u(8)

    def delta():
        if not b.u(1):
            return 0
        v = b.u(7)
        return v - 128 if v & 64 else v
    deltas = [delta()]
    if not s["mono"]:
        different = b.u(1) if s["separate_delta"] else 0
        deltas += [delta() for _ in range(4 if different else 2)]
    return (base, base == 0 and not any(deltas)) + av1_blocks_differ(b, s, base) + (deltas,)


def av1(config, data):
    sequence = None
    for part in (config[4:], data):
        for kind, payload in av1_units(part):
            if kind == 1:
                sequence = av1_sequence(Bits(payload))
            elif kind in (3, 6) and sequence:
                q = av1_frame(Bits(payload), sequence)
                return q and (q[0], q[1], sequence) + q[2:]
    return None


def picture(data):
    """An AVIF or HEIC file."""
    found, varies, lossless, chroma, name, extra = [], False, True, 0, None, {}
    for kind, payload, used in items(data)[:64]:
        if kind == b"hvc1" and b"hvcC" in used:
            q = hevc(used[b"hvcC"], payload)
            if not q:
                # One tile not followed (a slice predicted from another
                # item, say) leaves the picture without a number, as in
                # the core: the tiles read need not stand for the rest.
                return None
            found.append(q[0])
            varies, lossless, name = varies or q[1], False, "heic"
        elif kind == b"av01" and b"av1C" in used:
            q = av1(used[b"av1C"], payload)
            if not q:
                return None
            found.append(q[0])
            varies = varies or q[3]
            extra = {"matrix": q[4], "deltas": q[5]}
            # The same pixels take the picture's own colours coded
            # without a loss: an RGB picture's other matrices round.
            lossless = lossless and q[1] and (q[2]["identity"] or q[2]["mono"])
            name, chroma = "avif", q[2]["chroma"]
    if not found:
        return None
    return {"format": name, "lossless": lossless, "quantiser": sum(found) / len(found), "segments": [],
            "varies": varies, "chroma": chroma, **extra}


def read(source):
    data = source if isinstance(source, bytes) else open(source, "rb").read()
    try:
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            r = webp(data)
        elif data[4:8] == b"ftyp":
            r = picture(data)
        else:
            return None
    except (ValueError, IndexError, KeyError, struct.error):
        return None
    if r:
        r["own"] = own_quality(r)
    return r


# avifenc's and Pillow's quality behind AV1's base_q_idx: libavif 1 with
# libaom, the same for every picture.
AVIF_QUALITY = ((0, 100), (16, 95), (32, 90), (48, 85), (60, 80), (76, 75), (92, 70), (120, 60), (148, 50),
                (172, 40), (196, 30), (216, 20), (236, 10), (255, 0))


def along(points, x):
    """Along the points in order of x, level beyond their ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


# 0.9 * strength / 100 / 128 per step of 127, at the default strength, 50.
SEGMENT_RANGE = 0.9 * 50 / 100 / 128 * 127


def webp_quality(segments):
    """cwebp's -q behind a file's segment quantisers (libwebp's
    VP8SetSegmentParams). A quality gives a compression c; each segment's
    is c to a power between 1 - x and 1 + x with how easy its blocks are,
    where x is SEGMENT_RANGE at the default strength of spatial noise
    shaping. The coarsest segment is at the far end in nearly every
    picture. Several qualities can give one index: the middle one."""
    coarsest = max(segments)
    power = 1 if min(segments) == coarsest else 1 + SEGMENT_RANGE

    def error(quality):
        linear = quality / 100 * (2 / 3) if quality < 75 else 2 * quality / 100 - 1
        return abs(int(127 * (1 - linear ** (power / 3))) - coarsest)
    errors = [error(quality) for quality in range(101)]
    fits = [quality for quality, e in enumerate(errors) if e == min(errors)]
    return (fits[0] + fits[-1] + 1) // 2


def own_quality(r):
    """The number on the scale the format's usual encoder takes: cwebp's
    -q, avifenc's -q, and for HEIC libheif's, whose x265 runs at a QP of
    (100 - quality) / 2."""
    if r["lossless"]:
        return None
    if r["format"] == "webp":
        return max(1, webp_quality(r["segments"]))  # 0 is the core's "no number"
    quality = along(AVIF_QUALITY, r["quantiser"]) if r["format"] == "avif" else 100 - 2 * r["quantiser"]
    return int(min(max(quality, 1), 100) + 0.5)


def main():
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for path in sys.argv[1:]:
        r = read(path)
        if r is None:
            print(path, "not read", sep="\t")
        else:
            print(path, r["format"], round(r["quantiser"], 2), r["segments"], r.get("varies", ""),
                  "lossless" if r["lossless"] else r["own"], sep="\t")


if __name__ == "__main__":
    main()
