"""Read how a JPEG XL file stores its picture, from its headers alone.

No pixel is decoded. `read()` follows the container boxes, the codestream's
image header, each frame header and its table of contents (TOC), and for a
VarDCT frame the start of the LfGlobal section, where the quantiser's two
integers sit.

The field layouts follow libjxl's `fields.cc`, `headers.cc`,
`image_metadata.cc`, `color_encoding_internal.cc`, `frame_header.cc`,
`loop_filter.cc`, `toc.cc`, `quant_weights.cc` and `quantizer.cc`.

Three things lie in the way as entropy-coded data with no length in bytes:

* an ICC profile stream after the image header (`want_icc`), before the
  first frame;
* a permuted TOC: the permutation sits before the section sizes;
* patches and splines: they sit before the quantiser in LfGlobal.

`read(source)` stops at each of them and names it in `stopped`; it never
guesses past. `read(source, entropy=True)` decodes them with the entropy
decoder in this file (libjxl's `dec_ans.cc`, `dec_huffman.cc`,
`dec_context_map.cc`), only to find where they end, and lists what it
decoded in `entropy_decoded`.

With the entropy decoder it also reads, of the frame it describes when
that is modular, the tree at the start of each section's stream and the
transforms (libjxl's `dec_ma.cc`, `encoding.h`, `transform.h`): a tree
that divides values, or a palette of differences, is how a modular frame
loses data, and nothing before them in the file shows it.

From what was read, `storage` says lossless, lossy or a recompressed
JPEG; for a lossy frame `distance` is the distance the encoder was asked
for, worked back from a VarDCT frame's quantiser or from the numbers a
modular frame's trees multiply by, and for a recompressed JPEG
`jpeg_quality` is the range of libjpeg qualities its DC steps fit. The
distance is libjxl's scale for XYB pictures: a frame without XYB, or one
no libjxl would have written, gets none, and `no_distance` says which.

As a program: `jxl_header.py [--headers-only] FILE...` prints one
tab-separated line per file, with the entropy decoder on unless
`--headers-only` is given.
"""

import math
import struct
import sys

CONTAINER_SIGNATURE = b"\x00\x00\x00\x0cJXL \r\n\x87\n"
CODESTREAM_SIGNATURE = b"\xff\x0a"

FRAME_TYPES = ("regular", "lf", "reference_only", "skip_progressive")
REGULAR, LF_FRAME, REFERENCE_ONLY, SKIP_PROGRESSIVE = range(4)

FLAG_NOISE = 1
FLAG_PATCHES = 2
FLAG_SPLINES = 16
FLAG_USE_LF_FRAME = 32
FLAG_SKIP_ADAPTIVE_LF_SMOOTHING = 128
FLAG_NAMES = (
    (FLAG_NOISE, "noise"),
    (FLAG_PATCHES, "patches"),
    (FLAG_SPLINES, "splines"),
    (FLAG_USE_LF_FRAME, "use_lf_frame"),
    (FLAG_SKIP_ADAPTIVE_LF_SMOOTHING, "skip_adaptive_lf_smoothing"),
)

EXTRA_CHANNEL_TYPES = {
    0: "alpha", 1: "depth", 2: "spot_color", 3: "selection_mask",
    4: "black", 5: "cfa", 6: "thermal", 15: "unknown", 16: "optional",
}
COLOR_SPACES = {0: "rgb", 1: "gray", 2: "xyb", 3: "unknown"}

# Chroma subsampling: horizontal and vertical shift of each channel mode.
SUBSAMPLING_HSHIFT = (0, 1, 1, 0)
SUBSAMPLING_VSHIFT = (0, 1, 0, 1)

# Width over height of the fixed aspect ratios a size header can name.
ASPECT_RATIOS = ((1, 1), (12, 10), (4, 3), (3, 2), (16, 9), (5, 4), (2, 1))

# Section sizes in a TOC: U32 with 10, 14, 22 or 30 bits.
TOC_SIZE = ((10, 0), (14, 1024), (22, 17408), (30, 4211712))


class Stop(Exception):
    """The reader cannot go on; the message is the `stopped` reason."""


def val(value):
    """A U32 distribution that is a constant."""
    return (0, value)


def bits_offset(bits, offset=0):
    """A U32 distribution that reads `bits` bits and adds `offset`."""
    return (bits, offset)


def ceil_div(a, b):
    return -(-a // b)


def unpack_signed(u):
    """Undo libjxl's PackSigned (0, -1, 1, -2, ...)."""
    return (u >> 1) ^ -(u & 1)


class BitReader:
    """Reads bit fields, least significant bit first, from a bytes object,
    from byte `byte_pos` up to byte `byte_end`, or to the last."""

    def __init__(self, data, byte_pos=0, byte_end=None):
        self.data = data
        self.pos = byte_pos * 8
        self.end = (len(data) if byte_end is None else byte_end) * 8

    def bits(self, count):
        if count == 0:
            return 0
        end = self.pos + count
        if end > self.end:
            raise Stop("data ends inside a header")
        first = self.pos >> 3
        chunk = self.data[first:(end + 7) >> 3]
        value = int.from_bytes(chunk, "little") >> (self.pos & 7)
        self.pos = end
        return value & ((1 << count) - 1)

    def peek(self, count):
        """The next `count` bits without consuming them; zeros past the end."""
        first = self.pos >> 3
        chunk = self.data[first:(self.pos + count + 7) >> 3]
        value = int.from_bytes(chunk, "little") >> (self.pos & 7)
        return value & ((1 << count) - 1)

    def skip(self, count):
        self.pos += count
        if self.pos > self.end:
            raise Stop("data ends inside a header")

    def bool(self):
        return self.bits(1) == 1

    def u32(self, d0, d1, d2, d3):
        """A 2-bit selector, then the chosen distribution."""
        count, offset = (d0, d1, d2, d3)[self.bits(2)]
        return self.bits(count) + offset

    def u64(self):
        selector = self.bits(2)
        if selector == 0:
            return 0
        if selector == 1:
            return 1 + self.bits(4)
        if selector == 2:
            return 17 + self.bits(8)
        value = self.bits(12)
        shift = 12
        while self.bits(1):
            if shift == 60:
                value |= self.bits(4) << shift
                break
            value |= self.bits(8) << shift
            shift += 8
        return value

    def enum(self):
        return self.u32(val(0), val(1), bits_offset(4, 2), bits_offset(6, 18))

    def f16(self):
        """An IEEE half-precision float."""
        return struct.unpack("<e", struct.pack("<H", self.bits(16)))[0]

    def name(self):
        length = self.u32(val(0), bits_offset(4), bits_offset(5, 16),
                          bits_offset(10, 48))
        return bytes(self.bits(8) for _ in range(length)).decode(
            "utf-8", "replace")

    def extensions(self):
        """Skip the fields a later format version appended to a bundle."""
        present = self.u64()
        total = sum(self.u64() for _ in range(bin(present).count("1")))
        if self.pos + total > self.end:
            raise Stop("data ends inside a header")
        self.pos += total

    def to_byte_boundary(self):
        self.pos = (self.pos + 7) & ~7

    def byte_pos(self):
        return self.pos >> 3


def read_boxes(data, info):
    """Return the codestream of a container file, joined from its boxes.

    Records the box types, whether a `jbrd` box (JPEG reconstruction data)
    is present, and the file offset of the first codestream byte. `jxlp`
    boxes are joined in the order of their index fields, which is not
    always their order in the file.
    """
    parts = []
    boxes = []
    pos = 0
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        header = 8
        if size == 1:
            if pos + 16 > len(data):
                break
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
            header = 16
        end = len(data) if size == 0 else pos + size
        if size != 0 and size < header:
            info["stopped"] = "box with an impossible size"
            break
        kind = kind.decode("latin-1")
        if kind == "brob" and pos + header + 4 <= len(data):
            inner = data[pos + header:pos + header + 4].decode("latin-1")
            boxes.append("brob(%s)" % inner)
        else:
            boxes.append(kind)
        payload = pos + header
        if kind == "jxlc":
            parts.append((0, payload, min(end, len(data))))
        elif kind == "jxlp" and payload + 4 <= len(data):
            index = struct.unpack(">I", data[payload:payload + 4])[0]
            parts.append((index & 0x7FFFFFFF, payload + 4,
                          min(end, len(data))))
        elif kind == "jbrd":
            info["jbrd"] = True
        elif kind == "jxll" and payload < len(data):
            info["level"] = data[payload]
        if end > len(data):
            info["truncated_box"] = kind
            break
        pos = end
    info["boxes"] = boxes
    if [index for index, _, _ in parts] != sorted(
            index for index, _, _ in parts):
        info["jxlp_out_of_order"] = True
        parts.sort()
    if parts:
        info["codestream_offset"] = parts[0][1]
    return b"".join(data[a:b] for _, a, b in parts if b > a)


# ---------------------------------------------------------------------------
# Entropy decoder, used only by read(..., entropy=True).

ANS_TABLE_BITS = 12
ANS_TABLE_SIZE = 1 << ANS_TABLE_BITS
ANS_FINAL_STATE = 0x13 << 16
PREFIX_MAX_BITS = 15
LZ77_WINDOW = 1 << 20

# Order in which the code-length code's own lengths are stored.
CODE_LENGTH_ORDER = (1, 2, 3, 4, 0, 5, 17, 6, 16, 7, 8, 9, 10, 11, 12, 13,
                     14, 15)
# Fixed prefix code for those lengths: (bits used, value) by the next 4 bits.
CODE_LENGTH_LENGTHS = ((2, 0), (2, 4), (2, 3), (3, 2), (2, 0), (2, 4),
                       (2, 3), (4, 1), (2, 0), (2, 4), (2, 3), (3, 2),
                       (2, 0), (2, 4), (2, 3), (4, 5))
# Fixed prefix code for an ANS histogram's log-counts: (bits used, value)
# by the next 7 bits. Entries 1 mod 16 depend on the three bits above.
_LOGCOUNT_LOW = ((3, 10), None, (3, 7), (4, 3), (3, 6), (3, 8), (3, 9),
                 (4, 5), (3, 10), (4, 4), (3, 7), (4, 1), (3, 6), (3, 8),
                 (3, 9), (4, 2))
_LOGCOUNT_HIGH = ((7, 12), (5, 0), (6, 11), (5, 0), (7, 13), (5, 0),
                  (6, 11), (5, 0))
LOGCOUNT_CODE = tuple(_LOGCOUNT_LOW[i & 15] or _LOGCOUNT_HIGH[i >> 4]
                      for i in range(128))
LOGCOUNT_REPEAT = ANS_TABLE_BITS + 1


def ceil_log2(value):
    return (value - 1).bit_length()


def read_varlen(br, length_bits):
    """libjxl's DecodeVarLenUint8 (3 length bits) and Uint16 (4)."""
    if not br.bool():
        return 0
    count = br.bits(length_bits)
    return br.bits(count) + (1 << count) if count else 1


def read_uint_config(br, log_alphabet_size):
    """HybridUintConfig: (split_exponent, msb_in_token, lsb_in_token)."""
    split_exponent = br.bits(ceil_log2(log_alphabet_size + 1))
    msb = lsb = 0
    if split_exponent != log_alphabet_size:
        msb = br.bits(ceil_log2(split_exponent + 1))
        if msb > split_exponent:
            raise Stop("invalid hybrid integer configuration")
        lsb = br.bits(ceil_log2(split_exponent - msb + 1))
    if msb + lsb > split_exponent:
        raise Stop("invalid hybrid integer configuration")
    return split_exponent, msb, lsb


def read_hybrid_uint(br, config, token):
    """Turn a token into an integer, reading its extra bits."""
    split_exponent, msb, lsb = config
    split_token = 1 << split_exponent
    if token < split_token:
        return token
    count = (split_exponent - msb - lsb
             + ((token - split_token) >> (msb + lsb))) & 31
    low = token & ((1 << lsb) - 1)
    token >>= lsb
    high = (1 << msb) | (token & ((1 << msb) - 1))
    return (((high << count) | br.bits(count)) << lsb) | low


class PrefixCode:
    """A prefix code built from (symbol, length) pairs in canonical order.

    Codes are matched least significant bit first, as in Brotli.
    """

    def __init__(self, pairs):
        coded = [(symbol, length) for symbol, length in pairs if length]
        self.single = None
        self.table = {}
        if len(coded) <= 1:
            self.single = pairs[0][0] if not coded else coded[0][0]
            return
        key = 0
        for symbol, length in coded:
            self.table[(length, key)] = symbol
            step = 1 << (length - 1)
            while key & step:
                step >>= 1
            key = (key & (step - 1)) + step
        self.lengths = sorted({length for _, length in coded})

    @classmethod
    def from_lengths(cls, lengths):
        pairs = sorted((length, symbol)
                       for symbol, length in enumerate(lengths) if length)
        return cls([(symbol, length) for length, symbol in pairs] or [(0, 0)])

    def read(self, br):
        if self.single is not None:
            return self.single
        window = br.peek(PREFIX_MAX_BITS)
        for length in self.lengths:
            symbol = self.table.get((length, window & ((1 << length) - 1)))
            if symbol is not None:
                br.skip(length)
                return symbol
        raise Stop("invalid prefix code")


def read_prefix_code(br, alphabet_size):
    """A prefix code as stored in the stream (HuffmanDecodingData)."""
    if alphabet_size == 1:
        return PrefixCode([(0, 0)])
    kind = br.bits(2)
    if kind == 1:
        symbol_bits = (alphabet_size - 1).bit_length()
        count = br.bits(2) + 1
        symbols = [br.bits(symbol_bits) for _ in range(count)]
        if len(set(symbols)) != count or max(symbols) >= alphabet_size:
            raise Stop("invalid prefix code")
        if count == 4 and br.bool():
            first, second = symbols[:2]
            return PrefixCode([(first, 1), (second, 2)]
                              + [(s, 3) for s in sorted(symbols[2:])])
        if count == 1:
            return PrefixCode([(symbols[0], 0)])
        if count == 3:
            return PrefixCode([(symbols[0], 1)]
                              + [(s, 2) for s in sorted(symbols[1:])])
        return PrefixCode([(s, count // 2) for s in sorted(symbols)])

    length_lengths = [0] * len(CODE_LENGTH_ORDER)
    space = 32
    used = 0
    for index in CODE_LENGTH_ORDER[kind:]:
        if space <= 0:
            break
        count, value = CODE_LENGTH_LENGTHS[br.peek(4)]
        br.skip(count)
        length_lengths[index] = value
        if value:
            space -= 32 >> value
            used += 1
    if used != 1 and space != 0:
        raise Stop("invalid prefix code")
    length_code = PrefixCode.from_lengths(length_lengths)

    lengths = [0] * alphabet_size
    symbol = 0
    previous = 8
    repeat = 0
    repeat_length = 0
    space = 32768
    while symbol < alphabet_size and space > 0:
        length = length_code.read(br)
        if length < 16:
            repeat = 0
            lengths[symbol] = length
            symbol += 1
            if length:
                previous = length
                space -= 32768 >> length
            continue
        extra = length - 14
        new_length = previous if length == 16 else 0
        if repeat_length != new_length:
            repeat = 0
            repeat_length = new_length
        before = repeat
        if repeat > 0:
            repeat = (repeat - 2) << extra
        repeat += br.bits(extra) + 3
        delta = repeat - before
        if symbol + delta > alphabet_size:
            raise Stop("invalid prefix code")
        for i in range(symbol, symbol + delta):
            lengths[i] = repeat_length
        symbol += delta
        if repeat_length:
            space -= delta << (15 - repeat_length)
    if space != 0:
        raise Stop("invalid prefix code")
    return PrefixCode.from_lengths(lengths)


def read_ans_histogram(br):
    """Symbol counts of one ANS distribution; they add up to 4096."""
    if br.bool():
        count = br.bits(1) + 1
        symbols = [read_varlen(br, 3) for _ in range(count)]
        counts = [0] * (max(symbols) + 1)
        if count == 1:
            counts[symbols[0]] = ANS_TABLE_SIZE
        else:
            if symbols[0] == symbols[1]:
                raise Stop("invalid ANS histogram")
            counts[symbols[0]] = br.bits(ANS_TABLE_BITS)
            counts[symbols[1]] = ANS_TABLE_SIZE - counts[symbols[0]]
        return counts
    if br.bool():
        size = read_varlen(br, 3) + 1
        return [ANS_TABLE_SIZE // size + (i < ANS_TABLE_SIZE % size)
                for i in range(size)]

    log = 0
    while log < 3 and br.bool():
        log += 1
    shift = (br.bits(log) | (1 << log)) - 1
    if shift > ANS_TABLE_BITS + 1:
        raise Stop("invalid ANS histogram")
    length = read_varlen(br, 3) + 3
    logcounts = [0] * length
    repeats = [0] * length
    omit_log = omit_pos = -1
    i = 0
    while i < length:
        count, value = LOGCOUNT_CODE[br.peek(7)]
        br.skip(count)
        logcounts[i] = value
        if value == LOGCOUNT_REPEAT:
            run = read_varlen(br, 3)
            repeats[i] = run + 5
            i += run + 4
            continue
        if value > omit_log:
            omit_log = value
            omit_pos = i
        i += 1
    if omit_pos < 0:
        raise Stop("invalid ANS histogram")

    counts = [0] * length
    total = 0
    previous = 0
    remaining = 0
    for i in range(length):
        if repeats[i]:
            remaining = repeats[i] - 1
            previous = counts[i - 1] if i else 0
        if remaining > 0:
            counts[i] = previous
            remaining -= 1
        else:
            code = logcounts[i]
            if i == omit_pos or code == 0:
                continue
            if code == 1:
                counts[i] = 1
            else:
                logcount = code - 1
                precision = max(0, min(
                    logcount, shift - ((ANS_TABLE_BITS - logcount) >> 1)))
                counts[i] = (1 << logcount) + (
                    br.bits(precision) << (logcount - precision))
        total += counts[i]
    counts[omit_pos] = ANS_TABLE_SIZE - total
    if counts[omit_pos] <= 0:
        raise Stop("invalid ANS histogram")
    return counts


class AliasTable:
    """Maps an ANS state's low 12 bits to (symbol, offset, frequency).

    Built as libjxl's InitAliasTable does: the order in which over-full
    entries give slots to under-full ones fixes the mapping.
    """

    def __init__(self, counts, log_alphabet_size):
        counts = list(counts)
        while counts and counts[-1] == 0:
            counts.pop()
        if not counts:
            counts = [ANS_TABLE_SIZE]
        size = 1 << log_alphabet_size
        if len(counts) > size:
            raise Stop("ANS alphabet too large")
        self.counts = counts + [0] * (size - len(counts))
        self.entry_bits = ANS_TABLE_BITS - log_alphabet_size
        self.single = None
        if ANS_TABLE_SIZE in counts:
            self.single = counts.index(ANS_TABLE_SIZE)
            return
        entry_size = 1 << self.entry_bits
        cutoffs = list(self.counts)
        right = list(range(size))
        offsets = [0] * size
        over = [i for i in range(len(counts)) if cutoffs[i] > entry_size]
        under = [i for i in range(len(counts)) if cutoffs[i] < entry_size]
        under.extend(range(len(counts), size))
        while over:
            giver = over.pop()
            if not under:
                raise Stop("invalid ANS histogram")
            taker = under.pop()
            cutoffs[giver] -= entry_size - cutoffs[taker]
            right[taker] = giver
            offsets[taker] = cutoffs[giver]
            if cutoffs[giver] < entry_size:
                under.append(giver)
            elif cutoffs[giver] > entry_size:
                over.append(giver)
        for i in range(size):
            if cutoffs[i] == entry_size:
                right[i] = i
                offsets[i] = 0
                cutoffs[i] = 0
            else:
                offsets[i] -= cutoffs[i]
        self.cutoffs = cutoffs
        self.right = right
        self.offsets = offsets

    def lookup(self, value):
        if self.single is not None:
            return self.single, value, ANS_TABLE_SIZE
        entry = value >> self.entry_bits
        pos = value & ((1 << self.entry_bits) - 1)
        if pos >= self.cutoffs[entry]:
            symbol = self.right[entry]
            return symbol, self.offsets[entry] + pos, self.counts[symbol]
        return entry, pos, self.counts[entry]


def read_context_map(br, size):
    """Which distribution each context uses."""
    if br.bool():
        entry_bits = br.bits(2)
        mapping = [br.bits(entry_bits) for _ in range(size)]
    else:
        move_to_front = br.bool()
        stream = EntropyStream(br, 1)
        mapping = [stream.read(0) for _ in range(size)]
        stream.finish()
        if max(mapping) >= 256:
            raise Stop("invalid context map")
        if move_to_front:
            order = list(range(256))
            for i, index in enumerate(mapping):
                mapping[i] = order[index]
                if index:
                    order.insert(0, order.pop(index))
    if set(mapping) != set(range(max(mapping) + 1)):
        raise Stop("invalid context map")
    return mapping


class EntropyStream:
    """An entropy-coded sequence of integers, each read under a context.

    libjxl's DecodeHistograms and ANSSymbolReader: prefix codes or ANS,
    hybrid integers, and optionally LZ77 copies of earlier values.
    """

    def __init__(self, br, num_contexts, start=True):
        """`start` False reads the distributions only: the stream's values
        come after other data, and are not read here."""
        self.br = br
        self.lz77 = br.bool()
        if self.lz77:
            self.min_symbol = br.u32(val(224), val(512), val(4096),
                                     bits_offset(15, 8))
            self.min_length = br.u32(val(3), val(4), bits_offset(2, 5),
                                     bits_offset(8, 9))
            self.length_config = read_uint_config(br, 8)
            num_contexts += 1
        self.context_map = [0]
        if num_contexts > 1:
            self.context_map = read_context_map(br, num_contexts)
        self.distance_context = self.context_map[-1]
        clusters = max(self.context_map) + 1
        self.prefix = br.bool()
        log_alphabet_size = PREFIX_MAX_BITS if self.prefix else br.bits(2) + 5
        self.configs = [read_uint_config(br, log_alphabet_size)
                        for _ in range(clusters)]
        if self.prefix:
            sizes = [read_varlen(br, 4) + 1 for _ in range(clusters)]
            if max(sizes) > 1 << PREFIX_MAX_BITS:
                raise Stop("prefix alphabet too large")
            self.codes = [read_prefix_code(br, size) for size in sizes]
        else:
            self.tables = [AliasTable(read_ans_histogram(br),
                                      log_alphabet_size)
                           for _ in range(clusters)]
            if start:
                self.state = br.bits(32)
        self.history = []
        self.to_copy = 0
        self.copy_pos = 0

    def token(self, cluster):
        if self.prefix:
            return self.codes[cluster].read(self.br)
        symbol, offset, frequency = self.tables[cluster].lookup(
            self.state & (ANS_TABLE_SIZE - 1))
        self.state = frequency * (self.state >> ANS_TABLE_BITS) + offset
        if self.state < 1 << 16:
            self.state = (self.state << 16) | self.br.bits(16)
        return symbol

    def copy(self):
        value = 0
        if self.copy_pos < len(self.history):
            value = self.history[self.copy_pos]
        self.copy_pos += 1
        self.to_copy -= 1
        self.history.append(value)
        return value

    def read(self, context):
        cluster = self.context_map[context]
        if not self.lz77:
            return read_hybrid_uint(self.br, self.configs[cluster],
                                    self.token(cluster))
        if self.to_copy > 0:
            return self.copy()
        token = self.token(cluster)
        if token >= self.min_symbol:
            self.to_copy = self.min_length + read_hybrid_uint(
                self.br, self.length_config, token - self.min_symbol)
            cluster = self.distance_context
            distance = 1 + read_hybrid_uint(self.br, self.configs[cluster],
                                            self.token(cluster))
            distance = min(distance, len(self.history), LZ77_WINDOW)
            self.copy_pos = len(self.history) - distance
            return self.copy()
        value = read_hybrid_uint(self.br, self.configs[cluster], token)
        self.history.append(value)
        return value

    def finish(self):
        """An ANS stream must end in its start state; that is its check."""
        if not self.prefix and self.state != ANS_FINAL_STATE:
            raise Stop("entropy-coded data fails its end check")


def note_decoded(info, what):
    """Record a kind of entropy-coded data the reader decoded past."""
    if what not in info["entropy_decoded"]:
        info["entropy_decoded"].append(what)


def icc_context(index, previous, before_previous):
    """Context of an ICC stream byte, from the two bytes before it."""
    if index <= 128:
        return 0

    def is_text(b):
        return (97 <= b <= 122 or 65 <= b <= 90)

    def is_number(b):
        return 48 <= b <= 57 or b in (44, 46)

    b = previous
    if is_text(b):
        kind1 = 0
    elif is_number(b):
        kind1 = 1
    elif b < 2:
        kind1 = 2 + b
    elif b < 16:
        kind1 = 4
    elif b == 255:
        kind1 = 6
    elif b > 240:
        kind1 = 5
    else:
        kind1 = 7
    b = before_previous
    if is_text(b):
        kind2 = 0
    elif is_number(b):
        kind2 = 1
    elif b < 16:
        kind2 = 2
    elif b > 240:
        kind2 = 3
    else:
        kind2 = 4
    return 1 + kind1 + 8 * kind2


def skip_icc(br):
    """Decode the ICC profile stream; return its length before prediction."""
    size = br.u64()
    if size > 1 << 28:
        raise Stop("ICC profile stream too large")
    stream = EntropyStream(br, 41)
    previous = before_previous = 0
    for index in range(size):
        value = stream.read(icc_context(index, previous, before_previous))
        before_previous, previous = previous, value & 255
    stream.finish()
    return size


def read_toc_permutation(br, size):
    """The TOC's permutation: section `i` is stored at place `result[i]`."""
    stream = EntropyStream(br, 8)
    end = stream.read(min(size.bit_length(), 7))
    if end > size:
        raise Stop("invalid TOC permutation")
    lehmer = []
    last = 0
    for i in range(end):
        last = stream.read(min(last.bit_length(), 7))
        if last >= size - i:
            raise Stop("invalid TOC permutation")
        lehmer.append(last)
    stream.finish()
    remaining = list(range(size))
    return [remaining.pop(code) for code in lehmer] + remaining


def skip_patches(br, extra_channels):
    """Decode a patch dictionary; return the number of patches."""
    stream = EntropyStream(br, 10)
    total = 0
    for _ in range(stream.read(0)):
        stream.read(1)                  # reference frame
        stream.read(3)                  # position in it
        stream.read(3)
        stream.read(2)                  # size
        stream.read(2)
        count = stream.read(7) + 1
        total += count
        if total > 1 << 26:
            raise Stop("too many patches")
        for i in range(count):
            stream.read(4 if i == 0 else 6)     # x
            stream.read(4 if i == 0 else 6)     # y
            for _ in range(extra_channels + 1):
                mode = stream.read(5)
                if mode >= 8:
                    raise Stop("invalid patch blend mode")
                if mode >= 4 and extra_channels > 1:
                    stream.read(8)              # alpha channel
                if mode >= 3:
                    stream.read(9)              # clamp
    stream.finish()
    return total


def skip_splines(br):
    """Decode the splines; return how many there are."""
    stream = EntropyStream(br, 6)
    count = stream.read(2) + 1
    if count > 1 << 20:
        raise Stop("too many splines")
    for _ in range(2 * count):
        stream.read(1)                  # starting points
    stream.read(0)                      # quantisation adjustment
    for _ in range(count):
        points = stream.read(3)
        if points > 1 << 20:
            raise Stop("too many spline control points")
        for _ in range(2 * points):
            stream.read(4)
        for _ in range(4 * 32):
            stream.read(5)              # colour and thickness DCTs
    stream.finish()
    return count


# ---------------------------------------------------------------------------
# Headers.

def read_size(br):
    """SizeHeader: (width, height)."""
    small = br.bool()
    if small:
        height = (br.bits(5) + 1) * 8
    else:
        height = br.u32(bits_offset(9, 1), bits_offset(13, 1),
                        bits_offset(18, 1), bits_offset(30, 1))
    ratio = br.bits(3)
    if ratio:
        num, den = ASPECT_RATIOS[ratio - 1]
        width = height * num // den
    elif small:
        width = (br.bits(5) + 1) * 8
    else:
        width = br.u32(bits_offset(9, 1), bits_offset(13, 1),
                       bits_offset(18, 1), bits_offset(30, 1))
    return width, height


def read_preview_size(br):
    """PreviewHeader: (width, height)."""
    div8 = br.bool()
    if div8:
        height = 8 * br.u32(val(16), val(32), bits_offset(5, 1),
                            bits_offset(9, 33))
    else:
        height = br.u32(bits_offset(6, 1), bits_offset(8, 65),
                        bits_offset(10, 321), bits_offset(12, 1345))
    ratio = br.bits(3)
    if ratio:
        num, den = ASPECT_RATIOS[ratio - 1]
        width = height * num // den
    elif div8:
        width = 8 * br.u32(val(16), val(32), bits_offset(5, 1),
                           bits_offset(9, 33))
    else:
        width = br.u32(bits_offset(6, 1), bits_offset(8, 65),
                       bits_offset(10, 321), bits_offset(12, 1345))
    return width, height


def read_bit_depth(br):
    """BitDepth: (bits per sample, exponent bits or 0 for integers)."""
    if not br.bool():
        return br.u32(val(8), val(10), val(12), bits_offset(6, 1)), 0
    bits = br.u32(val(32), val(16), val(24), bits_offset(6, 1))
    return bits, br.bits(4) + 1


def read_extra_channel(br):
    """ExtraChannelInfo as a dict."""
    if br.bool():
        return {"type": "alpha", "bits": 8, "premultiplied": False}
    kind = br.enum()
    bits, exponent_bits = read_bit_depth(br)
    channel = {
        "type": EXTRA_CHANNEL_TYPES.get(kind, "reserved%d" % kind),
        "bits": bits,
    }
    if exponent_bits:
        channel["float"] = True
    channel["dim_shift"] = br.u32(val(0), val(3), val(4), bits_offset(3, 1))
    channel["name"] = br.name()
    if kind == 0:
        channel["premultiplied"] = br.bool()
    elif kind == 2:
        channel["spot_color"] = [br.f16() for _ in range(4)]
    elif kind == 5:
        channel["cfa_channel"] = br.u32(val(1), bits_offset(2),
                                        bits_offset(4, 3), bits_offset(8, 19))
    return channel


def read_custom_xy(br):
    for _ in range(2):
        br.u32(bits_offset(19), bits_offset(19, 524288),
               bits_offset(20, 1048576), bits_offset(21, 2097152))


def read_color_encoding(br, info):
    """ColorEncoding: sets `want_icc` and `color_space`."""
    info["want_icc"] = False
    info["color_space"] = "rgb"
    if br.bool():
        return
    info["want_icc"] = br.bool()
    space = br.enum()
    info["color_space"] = COLOR_SPACES.get(space, "invalid%d" % space)
    if info["want_icc"]:
        return
    if space != 2:
        if br.enum() == 2:              # custom white point
            read_custom_xy(br)
    if space not in (1, 2):
        if br.enum() == 2:              # custom primaries
            for _ in range(3):
                read_custom_xy(br)
    if space != 2:
        if br.bool():                   # gamma instead of a named curve
            br.bits(24)
        else:
            br.enum()
    br.enum()                           # rendering intent


def read_image_header(br, info):
    """SizeHeader, ImageMetadata and CustomTransformData."""
    info["width"], info["height"] = read_size(br)
    info.update(orientation=1, preview=None, animation=None,
                bits_per_sample=8, float_samples=False, extra_channels=[],
                xyb=True, want_icc=False, color_space="rgb")
    extra_fields = False
    all_default = br.bool()
    if not all_default:
        extra_fields = br.bool()
        if extra_fields:
            info["orientation"] = br.bits(3) + 1
            if br.bool():
                info["intrinsic_size"] = read_size(br)
            if br.bool():
                info["preview"] = read_preview_size(br)
            if br.bool():
                animation = {}
                animation["tps_numerator"] = br.u32(
                    val(100), val(1000), bits_offset(10, 1),
                    bits_offset(30, 1))
                animation["tps_denominator"] = br.u32(
                    val(1), val(1001), bits_offset(8, 1), bits_offset(10, 1))
                animation["loops"] = br.u32(val(0), bits_offset(3),
                                            bits_offset(16), bits_offset(32))
                animation["timecodes"] = br.bool()
                info["animation"] = animation
        bits, exponent_bits = read_bit_depth(br)
        info["bits_per_sample"] = bits
        info["float_samples"] = exponent_bits > 0
        br.bool()                       # modular_16_bit_buffer_sufficient
        count = br.u32(val(0), val(1), bits_offset(4, 2), bits_offset(12, 1))
        info["extra_channels"] = [read_extra_channel(br)
                                  for _ in range(count)]
        info["xyb"] = br.bool()
        read_color_encoding(br, info)
        if extra_fields and not br.bool():      # ToneMapping
            info["intensity_target"] = br.f16()
            br.f16()
            br.bool()
            br.f16()
        br.extensions()
    alpha = [c for c in info["extra_channels"] if c["type"] == "alpha"]
    info["alpha"] = bool(alpha)
    info["alpha_bits"] = alpha[0]["bits"] if alpha else 0
    info["alpha_premultiplied"] = bool(alpha and alpha[0]["premultiplied"])

    # CustomTransformData
    if not br.bool():
        if info["xyb"] and not br.bool():       # OpsinInverseMatrix
            for _ in range(16):
                br.f16()
        mask = br.bits(3)
        for bit, count in ((1, 15), (2, 55), (4, 210)):
            if mask & bit:
                for _ in range(count):
                    br.f16()
        info["custom_upsampling_weights"] = mask


def read_passes(br):
    """Passes as a dict."""
    passes = {"num_passes": br.u32(val(1), val(2), val(3), bits_offset(3, 4))}
    if passes["num_passes"] != 1:
        count = br.u32(val(0), val(1), val(2), bits_offset(1, 3))
        passes["shift"] = [br.bits(2)
                           for _ in range(passes["num_passes"] - 1)]
        passes["downsample"] = [br.u32(val(1), val(2), val(4), val(8))
                                for _ in range(count)]
        passes["last_pass"] = [br.u32(val(0), val(1), val(2), bits_offset(3))
                               for _ in range(count)]
    return passes


def read_blending(br, extra_channels, partial):
    """BlendingInfo: the blend mode."""
    mode = br.u32(val(0), val(1), val(2), bits_offset(2, 3))
    uses_alpha = extra_channels > 0 and mode in (2, 3)
    if uses_alpha:
        br.u32(val(0), val(1), val(2), bits_offset(3, 3))
    if uses_alpha or mode == 4:
        br.bool()
    if mode != 0 or partial:
        br.u32(val(0), val(1), val(2), val(3))
    return mode


def read_loop_filter(br, modular, frame):
    """LoopFilter: sets `gaborish` and `epf_iters`."""
    frame["gaborish"] = True
    frame["epf_iters"] = 2
    if br.bool():
        return
    frame["gaborish"] = br.bool()
    if frame["gaborish"] and br.bool():
        for _ in range(6):
            br.f16()
    frame["epf_iters"] = br.bits(2)
    if frame["epf_iters"]:
        if not modular and br.bool():
            for _ in range(8):
                br.f16()
        if br.bool():
            for _ in range(5):
                br.f16()
        if br.bool():
            for _ in range(3 if modular else 4):
                br.f16()
        if modular:
            br.f16()
    br.extensions()


def read_frame_header(br, info, width, height):
    """FrameHeader as a dict; `width` and `height` are the default size."""
    extra_channels = len(info["extra_channels"])
    frame = {
        "type": REGULAR, "encoding": "vardct", "flags": 0,
        "do_ycbcr": False, "subsampling": (0, 0, 0), "upsampling": 1,
        "extra_channel_upsampling": [1] * extra_channels,
        "group_size_shift": 1, "x_qm_scale": 3, "b_qm_scale": 2,
        "passes": {"num_passes": 1}, "lf_level": 0,
        "width": width, "height": height, "x0": 0, "y0": 0,
        "duration": 0, "is_last": True, "save_as_reference": 0,
        "name": "", "gaborish": True, "epf_iters": 2,
    }
    if br.bool():
        if not info["xyb"]:
            frame["x_qm_scale"] = frame["b_qm_scale"] = 2
        return frame

    kind = br.u32(val(0), val(1), val(2), val(3))
    frame["type"] = kind
    modular = br.bool()
    frame["encoding"] = "modular" if modular else "vardct"
    flags = br.u64()
    frame["flags"] = flags
    if not info["xyb"]:
        frame["do_ycbcr"] = br.bool()
    if frame["do_ycbcr"] and not flags & FLAG_USE_LF_FRAME:
        frame["subsampling"] = tuple(br.bits(2) for _ in range(3))
    if not flags & FLAG_USE_LF_FRAME:
        frame["upsampling"] = br.u32(val(1), val(2), val(4), val(8))
        frame["extra_channel_upsampling"] = [
            br.u32(val(1), val(2), val(4), val(8))
            << info["extra_channels"][i].get("dim_shift", 0)
            for i in range(extra_channels)]
    if modular:
        frame["group_size_shift"] = br.bits(2)
    if not modular and info["xyb"]:
        frame["x_qm_scale"] = br.bits(3)
        frame["b_qm_scale"] = br.bits(3)
    else:
        frame["x_qm_scale"] = frame["b_qm_scale"] = 2
    if kind != REFERENCE_ONLY:
        frame["passes"] = read_passes(br)
    if kind == LF_FRAME:
        frame["lf_level"] = br.u32(val(1), val(2), val(3), val(4))

    shown = kind in (REGULAR, SKIP_PROGRESSIVE)
    partial = False
    if kind != LF_FRAME and br.bool():
        enc = (bits_offset(8), bits_offset(11, 256), bits_offset(14, 2304),
               bits_offset(30, 18688))
        if shown:
            frame["x0"] = unpack_signed(br.u32(*enc))
            frame["y0"] = unpack_signed(br.u32(*enc))
        frame["width"] = br.u32(*enc)
        frame["height"] = br.u32(*enc)
        if frame["width"] == 0 or frame["height"] == 0:
            raise Stop("frame with zero width or height")
        if shown:
            partial = (frame["x0"] > 0 or frame["y0"] > 0
                       or frame["width"] + frame["x0"] < width
                       or frame["height"] + frame["y0"] < height)

    blend_mode = 0
    if shown:
        blend_mode = read_blending(br, extra_channels, partial)
        for _ in range(extra_channels):
            read_blending(br, extra_channels, partial)
        if info["animation"]:
            frame["duration"] = br.u32(val(0), val(1), bits_offset(8),
                                       bits_offset(32))
            if info["animation"]["timecodes"]:
                br.bits(32)
        frame["is_last"] = br.bool()
    else:
        frame["is_last"] = False
    if kind != LF_FRAME and not frame["is_last"]:
        frame["save_as_reference"] = br.u32(val(0), val(1), val(2), val(3))
    if kind != LF_FRAME:
        can_be_referenced = not frame["is_last"] and (
            frame["duration"] == 0 or frame["save_as_reference"] != 0)
        if (can_be_referenced and blend_mode == 0 and not partial
                and shown) or kind == REFERENCE_ONLY:
            frame["save_before_color_transform"] = br.bool()
    frame["name"] = br.name()
    read_loop_filter(br, modular, frame)
    br.extensions()
    return frame


def count_sections(frame):
    """Number of TOC entries, and the group counts they come from."""
    width, height = frame["width"], frame["height"]
    if frame["lf_level"]:
        width = ceil_div(width, 1 << (3 * frame["lf_level"]))
        height = ceil_div(height, 1 << (3 * frame["lf_level"]))
    width = ceil_div(width, frame["upsampling"])
    height = ceil_div(height, frame["upsampling"])
    max_hshift = max(SUBSAMPLING_HSHIFT[m] for m in frame["subsampling"])
    max_vshift = max(SUBSAMPLING_VSHIFT[m] for m in frame["subsampling"])
    blocks_x = ceil_div(width, 8 << max_hshift) << max_hshift
    blocks_y = ceil_div(height, 8 << max_vshift) << max_vshift
    group_dim = 128 << frame["group_size_shift"]
    groups = ceil_div(width, group_dim) * ceil_div(height, group_dim)
    lf_groups = ceil_div(blocks_x, group_dim) * ceil_div(blocks_y, group_dim)
    passes = frame["passes"]["num_passes"]
    frame["groups"] = groups
    frame["lf_groups"] = lf_groups
    if groups == 1 and passes == 1:
        return 1
    return 2 + lf_groups + groups * passes


# The contexts of a modular tree's entropy-coded stream (libjxl's
# MATreeContext). libjxl bounds a tree by the samples it codes; the reader
# allows a frame's trees together TREE_NODES_FREE nodes a section and one
# per sample, at most TREE_MAX_NODES, which no tree libjxl accepts exceeds.
(TREE_SPLIT_VALUE, TREE_PROPERTY, TREE_PREDICTOR, TREE_OFFSET,
 TREE_MULTIPLIER_LOG, TREE_MULTIPLIER_BITS, TREE_CONTEXTS) = range(7)
TREE_MAX_NODES = 1 << 22
TREE_NODES_FREE = 1024
# The properties a tree splits on to treat channels differently: the
# channel's index and the stream's.
TREE_CHANNEL_PROPERTIES = frozenset((0, 1))

MODULAR_TRANSFORMS = ("rct", "palette", "squeeze")
TRANSFORM_BEGIN = (bits_offset(3), bits_offset(6, 8), bits_offset(10, 72),
                   bits_offset(13, 1096))


def read_modular_tree(br, found, distributions=True):
    """Decode a modular tree; return the largest number a leaf multiplies
    its values by. With `distributions` its leaves' distributions are
    passed over too, to where the data after them starts.
    `found["nodes_left"]` is how many nodes the frame's trees may still
    have: without it a damaged tree could be read without end."""
    stream = EntropyStream(br, TREE_CONTEXTS)
    multiplier = 1
    waiting = 1
    leaves = 0
    while waiting:
        waiting -= 1
        found["nodes_left"] -= 1
        if found["nodes_left"] < 0:
            raise Stop("modular tree too large")
        split = stream.read(TREE_PROPERTY)
        if split > 256:
            raise Stop("invalid modular tree")
        if split:
            found["properties"].add(split - 1)
            stream.read(TREE_SPLIT_VALUE)
            waiting += 2
            continue
        found["predictors"].add(stream.read(TREE_PREDICTOR))
        stream.read(TREE_OFFSET)
        log = stream.read(TREE_MULTIPLIER_LOG)
        if log >= 31:
            raise Stop("invalid modular tree")
        low_bits = stream.read(TREE_MULTIPLIER_BITS)
        if low_bits >= (1 << (31 - log)) - 1:
            raise Stop("invalid modular tree")
        multiplier = max(multiplier, (low_bits + 1) << log)
        leaves += 1
    stream.finish()
    if distributions:
        # the values they code come after the stream's header
        EntropyStream(br, leaves, start=False)
    return multiplier


def read_modular_stream(br, frame):
    """Read the start of one modular stream: its header with the
    transforms, and its own tree when it does not use the frame's.

    Adds to `frame["modular"]`: `multiplier`, the largest number a leaf of
    any tree read multiplies its values by; `transforms`, the names of
    those met; `delta_palette`, whether a palette has entries that are
    differences from a predicted colour, or names a predictor for such.
    """
    found = frame["modular"]
    own_tree = not br.bool()
    if not br.bool():                   # weighted predictor parameters
        br.skip(7 * 5 + 4 * 4)
    for _ in range(br.u32(val(0), val(1), bits_offset(4, 2),
                          bits_offset(8, 18))):
        kind = br.bits(2)
        if kind >= len(MODULAR_TRANSFORMS):
            raise Stop("invalid modular transform")
        name = MODULAR_TRANSFORMS[kind]
        if name not in found["transforms"]:
            found["transforms"].append(name)
        if name != "squeeze":
            br.u32(*TRANSFORM_BEGIN)    # first channel
        if name == "rct":
            br.u32(val(6), bits_offset(2), bits_offset(4, 2),
                   bits_offset(6, 10))
        elif name == "palette":
            br.u32(val(1), val(3), val(4), bits_offset(13, 1))  # channels
            br.u32(bits_offset(8), bits_offset(10, 256),
                   bits_offset(12, 1280), bits_offset(16, 5376))  # colours
            deltas = br.u32(val(0), bits_offset(8, 1), bits_offset(10, 257),
                            bits_offset(16, 1281))
            # the predictor serves only entries that are differences,
            # the built-in ones included, which no count shows
            predictor = br.bits(4)
            if deltas or predictor:
                found["delta_palette"] = True
        else:
            for _ in range(br.u32(val(0), bits_offset(4, 1),
                                  bits_offset(6, 9), bits_offset(8, 41))):
                br.skip(2)              # horizontal, in place
                br.u32(*TRANSFORM_BEGIN)
                br.u32(val(1), val(2), val(3), bits_offset(4, 4))
    # a stream without channels ends with its header, but for padding;
    # nothing that is read follows a stream's own tree, so its leaves'
    # distributions, most of the work, are left alone
    if own_tree and br.end - br.pos >= 8:
        found["multiplier"] = max(found["multiplier"],
                                  read_modular_tree(br, found, False))
        found["own_trees"] += 1


def read_modular(sections, frame, info):
    """Read what a modular frame's trees and transforms show of loss, into
    `frame["modular"]` (read_modular_stream); `sections` are (reader,
    size) of the frame's sections that hold modular streams: first
    LfGlobal, its reader standing at GlobalModular.

    A multiplier over 1 means values were divided before coding, which is
    how libjxl's modular mode loses data on purpose; a palette of
    differences is its lossy palette. Its lossless modes write neither.
    At its fastest efforts libjxl divides the values and writes a tree
    that is the same for every picture, without multipliers; `properties`
    and `predictors`, what the trees split on and predict with, show such
    a tree.

    GlobalModular starts with the tree all groups share, when the frame
    has one, then the stream of the channels no larger than a group.
    Every other section of a modular frame is one stream, or empty.
    """
    samples = frame["width"] * frame["height"] * (
        3 + len(info["extra_channels"]))
    found = frame["modular"] = {
        "tree": False, "multiplier": 1, "transforms": [],
        "delta_palette": False, "own_trees": 0, "checked": False,
        "predictors": set(), "properties": set(),
        "nodes_left": min(TREE_MAX_NODES,
                          TREE_NODES_FREE * len(sections) + samples)}
    for index, (br, size) in enumerate(sections):
        if index == 0:
            found["tree"] = br.bool()
            if found["tree"]:
                found["multiplier"] = read_modular_tree(br, found)
        elif size == 0:
            continue
        read_modular_stream(br, frame)
    note_decoded(info, "modular_trees")
    found["checked"] = True


def read_lf_global(data, start, size, frame, info, entropy):
    """Read the start of a frame's LfGlobal, up to a VarDCT frame's
    quantiser; return the reader, which for a modular frame then stands at
    GlobalModular.

    LfGlobal holds, in this order: patches, splines, noise parameters, the
    LF channel dequantisation weights, then a VarDCT frame's quantiser
    (and more of it), then GlobalModular.
    """
    flags = frame["flags"]
    br = BitReader(data[:start + size], start)
    if flags & FLAG_PATCHES:
        if not entropy:
            raise Stop("patches before the quantiser")
        frame["patches"] = skip_patches(br, len(info["extra_channels"]))
        note_decoded(info, "patches")
    if flags & FLAG_SPLINES:
        if not entropy:
            raise Stop("splines before the quantiser")
        frame["splines"] = skip_splines(br)
        note_decoded(info, "splines")
    if flags & FLAG_NOISE:
        frame["noise"] = [br.bits(10) / 1024 for _ in range(8)]
    if not br.bool():
        frame["lf_dequant"] = [br.f16() / 128 for _ in range(3)]
    if frame["encoding"] != "vardct":
        return br
    frame["global_scale"] = br.u32(bits_offset(11, 1), bits_offset(11, 2049),
                                   bits_offset(12, 4097),
                                   bits_offset(16, 8193))
    frame["quant_dc"] = br.u32(val(16), bits_offset(5, 1), bits_offset(8, 1),
                               bits_offset(16, 1))
    frame["quantiser_end"] = br.byte_pos() + 1
    return br


def read_frame(data, pos, info, width, height, entropy, trees=False):
    """Read one frame's header and TOC; return (frame, end of the frame).

    For a VarDCT frame the quantiser is read too; for a modular frame that
    is shown, with `trees`, its trees and transforms, which takes the
    entropy decoder. A reason one of these or the frame's end cannot be
    had is left in `frame["stopped"]`; the end is then None when the TOC
    could not be read.
    """
    br = BitReader(data, pos)
    frame = read_frame_header(br, info, width, height)
    entries = count_sections(frame)
    frame["toc_entries"] = entries
    if entries > 65536:
        raise Stop("too many TOC entries")
    frame["toc_permuted"] = br.bool()
    places = list(range(entries))   # of each section among those stored
    if frame["toc_permuted"]:
        if not entropy:
            frame["stopped"] = "permuted TOC"
            return frame, None
        places = read_toc_permutation(br, entries)
        note_decoded(info, "toc_permutation")
    br.to_byte_boundary()
    sizes = [br.u32(*TOC_SIZE) for _ in range(entries)]
    br.to_byte_boundary()
    start = br.byte_pos()
    end = start + sum(sizes)
    frame["sections_start"] = start
    frame["sections_size"] = sum(sizes)
    trees = trees and frame["type"] in (REGULAR, SKIP_PROGRESSIVE)
    if (frame["encoding"] == "vardct" or trees) and end <= len(data):
        offsets = [start]
        for size in sizes:
            offsets.append(offsets[-1] + size)
        try:
            lf_global = read_lf_global(data, offsets[places[0]],
                                       sizes[places[0]], frame, info, entropy)
            if frame["encoding"] != "vardct":
                # HfGlobal, after the LF groups, holds no modular stream
                sections = [(lf_global, sizes[places[0]])] + [
                    (BitReader(data, offsets[place],
                               offsets[place] + sizes[place]), sizes[place])
                    for index, place in enumerate(places)
                    if index and index != 1 + frame["lf_groups"]]
                read_modular(sections, frame, info)
        except Stop as stop:
            frame["stopped"] = str(stop)
    return frame, end


def flag_names(flags):
    names = [name for bit, name in FLAG_NAMES if flags & bit]
    rest = flags & ~sum(bit for bit, _ in FLAG_NAMES)
    if rest:
        names.append("0x%x" % rest)
    return names


def read_codestream(data, info, entropy):
    """Parse a codestream into `info`."""
    if data[:2] != CODESTREAM_SIGNATURE:
        raise Stop("no codestream signature")
    info["codestream_size"] = len(data)
    br = BitReader(data, 2)
    read_image_header(br, info)
    if info["want_icc"]:
        if not entropy:
            raise Stop("ICC profile stream before the first frame")
        info["icc_stream_size"] = skip_icc(br)
        note_decoded(info, "icc")
    br.to_byte_boundary()
    pos = br.byte_pos()
    info["frames_start"] = pos

    if info["preview"]:
        frame, pos = read_frame(data, pos, info, *info["preview"], entropy)
        if pos is None:
            raise Stop("preview frame: " + frame["stopped"])

    skipped = []
    count = 0
    shown = None
    while True:
        # only the frame that is described needs its trees read, and a
        # modular frame's trees are entropy-coded from their first bit
        frame, end = read_frame(data, pos, info, info["width"],
                                info["height"], entropy,
                                entropy and shown is None)
        count += 1
        if shown is None:
            if frame["type"] in (REGULAR, SKIP_PROGRESSIVE):
                shown = frame
                publish_frame(frame, info, skipped)
            else:
                skipped.append(FRAME_TYPES[frame["type"]])
        if end is None:
            if frame is not shown:
                raise Stop("%s frame: %s" % (FRAME_TYPES[frame["type"]],
                                             frame["stopped"]))
            raise Stop(frame["stopped"])
        if end > len(data):
            info["frames_read"] = count
            raise Stop("a frame's sections run past the end of the "
                       "codestream by %d bytes" % (end - len(data)))
        pos = end
        if frame["is_last"]:
            break
    info["frames_read"] = count
    info["toc_ok"] = pos == len(data)
    if not info["toc_ok"]:
        info["trailing_bytes"] = len(data) - pos
    if shown is not None and shown.get("stopped"):
        raise Stop(shown["stopped"])


def publish_frame(frame, info, skipped):
    """Copy the described frame's facts into the result."""
    info["frames_before"] = list(skipped)
    info["frame_type"] = FRAME_TYPES[frame["type"]]
    info["encoding"] = frame["encoding"]
    info["flags"] = frame["flags"]
    info["flag_names"] = flag_names(frame["flags"])
    info["do_ycbcr"] = frame["do_ycbcr"]
    info["subsampling"] = frame["subsampling"]
    info["upsampling"] = frame["upsampling"]
    info["extra_channel_upsampling"] = frame["extra_channel_upsampling"]
    info["passes"] = frame["passes"]["num_passes"]
    info["frame_size"] = (frame["width"], frame["height"])
    info["groups"] = frame["groups"]
    info["toc_entries"] = frame["toc_entries"]
    info["toc_permuted"] = frame["toc_permuted"]
    info["gaborish"] = frame["gaborish"]
    info["epf_iters"] = frame["epf_iters"]
    if frame["encoding"] == "vardct":
        info["x_qm_scale"] = frame["x_qm_scale"]
        info["b_qm_scale"] = frame["b_qm_scale"]
    else:
        info["group_size_shift"] = frame["group_size_shift"]
    for key in ("patches", "splines", "noise", "lf_dequant", "global_scale",
                "quant_dc", "quantiser_end", "modular"):
        if key in frame:
            info[key] = frame[key]


# ---------------------------------------------------------------------------
# From the quantiser back to the distance the encoder was asked for.
# ---------------------------------------------------------------------------

# libjxl sets the LF quantiser from the distance alone (InitialQuantDC in
# enc_adaptive_quantization.cc): numerator / effective distance, where the
# effective distance is knee * (distance / knee) ** power, kept between
# half the distance and the distance. Three sets of (numerator, knee,
# power) are known, named after the libjxl version whose files first
# showed each ("0.10" is in the sources from 0.9 on).
LF_CURVES = {
    "0.7": (1.12, 2.9, 0.57),
    "0.8": (1.1, 1.5, 0.66),
    "0.10": (1.095924047623553, 0.3, 0.83),
}
LF_QUANT_MAX = 50.0

# Which curve an encoder used is not stored. What else libjxl writes for a
# distance narrows it down; by generation, from the sources of 0.6.1,
# 0.7.0, 0.8.2, 0.9.2, 0.10.2, 0.11.2, 0.12.0 and 0.13.0 (quantizer.cc,
# enc_frame.cc) and checked on files of each:
#
#   cap        global_scale is at most cap * the LF quantiser, so quant_dc
#              is 65536 / cap or more, and exactly that where the cap holds
#              (always below effort 5, often above);
#   first, steps, more
#              x_qm_scale is `first` plus one for each step the distance is
#              past; with `more` the picture's content can raise it;
#   low_x_qm   x_qm_scale 3 below distance 0.299 whatever the steps say;
#   lf_frame   from LF_FRAME_DISTANCE on, a full-size picture's LF is coded
#              in a frame of its own unasked: True at every effort, "slow"
#              from effort 4 up.
GENERATIONS = (
    {"name": "0.6", "curve": "0.7", "cap": 4096.0, "first": 1,
     "steps": (0.65, 1.25, 9.0), "more": False, "low_x_qm": False,
     "lf_frame": True},
    {"name": "0.7", "curve": "0.7", "cap": 4096.0 * 1.6, "first": 2,
     "steps": (1.25, 9.0), "more": False, "low_x_qm": True,
     "lf_frame": "slow"},
    {"name": "0.8", "curve": "0.8", "cap": 4096.0 * 1.6, "first": 2,
     "steps": (1.25, 9.0), "more": False, "low_x_qm": True,
     "lf_frame": False},
    {"name": "0.9", "curve": "0.10", "cap": 4096.0 * 1.6, "first": 2,
     "steps": (1.25, 7.0, 15.0, 24.0), "more": True, "low_x_qm": False,
     "lf_frame": False},
    {"name": "0.11", "curve": "0.10", "cap": 4096.0 * 1.6, "first": 3,
     "steps": (2.5, 5.5, 9.5), "more": True, "low_x_qm": False,
     "lf_frame": False},
)
LOW_X_QM_DISTANCE = 0.299
LF_FRAME_DISTANCE = 4.5

# Every libjxl since 0.6 picks the number of edge-preserving filter passes
# from the distance: one more at each of these, unless the caller sets the
# passes or asks for faster decoding. For a picture stored at half size it
# is the distance of the half-size picture, as the quantiser's is.
EPF_STEPS = (0.7, 1.5, 4.0)

# Where libjxl does not search for the best quantisation, global_scale is
# int(numerator / distance), unless the cap holds: 65536 * 0.39 / 5 at
# efforts 5 to 7 from libjxl 0.10 on, 65536 * 0.79 / 5 below effort 5 from
# 0.7 on.
GLOBAL_SCALE_NUMERATOR = 65536 * 0.39 / 5
GLOBAL_SCALE_NUMERATOR_FAST = 65536 * 0.79 / 5
GLOBAL_SCALE_MAX = 32768

# The settings people ask for are round: a distance that is a multiple of
# ROUND_STEPS' step for its size, or the distance of a whole quality. The
# roundest are a multiple of ROUNDEST_STEP, a quality that is a multiple
# of ROUNDEST_QUALITY, and any quality from ROUNDEST_FROM_QUALITY up.
ROUND_STEPS = ((1.0, 0.05), (5.0, 0.1), (10.0, 0.5), (1e9, 1.0))
ROUNDEST_STEP = 0.5
ROUNDEST_QUALITY = 5
ROUNDEST_FROM_QUALITY = 90
ROUND_SLACK = 1e-5


def lf_quant(distance, curve):
    """The encoder's LF quantiser for a distance."""
    numerator, knee, power = LF_CURVES[curve]
    effective = max(0.5 * distance,
                    min(distance, knee * (distance / knee) ** power))
    return min(numerator / effective, LF_QUANT_MAX)


def distance_of_lf_quant(quant, curve):
    """Inverse of lf_quant; at LF_QUANT_MAX it gives the largest distance."""
    numerator, knee, power = LF_CURVES[curve]
    effective = numerator / quant
    if effective <= knee:
        return effective
    return min(knee * (effective / knee) ** (1 / power), 2 * effective)


def stored_quant_dc(quant, global_scale):
    """The quant_dc integer the encoder stores for an LF quantiser."""
    return min(int(quant * 65536 / global_scale + 0.5), 65536)


def distance_of_quality(quality):
    """cjxl's distance for a --quality (JxlEncoderDistanceFromQuality)."""
    if quality >= 100:
        return 0.0
    if quality >= 30:
        return 0.1 + (100 - quality) * 0.09
    return 53 / 3000 * quality * quality - 23 / 20 * quality + 25


def distance_of_low_quality_before_0_9(quality):
    """cjxl's distance for a --quality below 30 before libjxl 0.9."""
    return 6.4 + 2.5 ** ((30 - quality) / 5) / 6.25


def round_settings(low, high):
    """The round settings between two distances, as {distance: rank}, rank
    0 for the roundest. Empty when there is none, or when the distances
    are far enough apart to hold two multiples of their step."""
    found = {}

    def add(distance, roundest):
        key = round(distance, 6)
        found[key] = min(found.get(key, 1), 0 if roundest else 1)

    step = next(step for limit, step in ROUND_STEPS if low < limit)
    multiple = math.ceil(low / step - 1e-9) * step
    if multiple <= high:
        if multiple + step <= high:
            return {}
        halves = multiple / ROUNDEST_STEP
        add(multiple, abs(halves - round(halves)) < 1e-6)
    for formula, first, last in (
            (distance_of_quality, 1, 99),
            (distance_of_low_quality_before_0_9, 1, 29)):
        for quality in range(first, last + 1):
            distance = formula(quality)
            if low <= distance <= high:
                add(distance, quality % ROUNDEST_QUALITY == 0
                    or quality >= ROUNDEST_FROM_QUALITY)
    return found


def round_setting(low, high):
    """The roundest setting between two distances; None when there is none
    or two are as round."""
    found = round_settings(low, high)
    if not found:
        return None
    best = min(found.values())
    roundest = [distance for distance, rank in found.items() if rank == best]
    return roundest[0] if len(roundest) == 1 else None


def round_rank(distance):
    """0 for the roundest settings, 1 for the others."""
    return min(round_settings(distance * (1 - ROUND_SLACK),
                              distance * (1 + ROUND_SLACK)).values(),
               default=1)


def x_qm_ranges(generation, x_qm_scale):
    """The distances (low, high) for which a generation stores this
    x_qm_scale, as a list of ranges; empty when it never does."""
    steps = (0.0,) + generation["steps"] + (float("inf"),)
    index = x_qm_scale - generation["first"]
    if generation["more"]:
        return [(0.0, steps[min(index, len(steps) - 2) + 1])] \
            if index >= 0 else []
    ranges = []
    if 0 <= index < len(steps) - 1:
        low, high = steps[index], steps[index + 1]
        if generation["low_x_qm"]:
            low = max(low, LOW_X_QM_DISTANCE)
        if low < high:
            ranges.append((low, high))
    if generation["low_x_qm"] and x_qm_scale == 3:
        ranges.append((0.0, LOW_X_QM_DISTANCE))
    return ranges


def epf_range(epf_iters):
    """The distances for which libjxl picks this many filter passes."""
    steps = (0.0,) + EPF_STEPS + (float("inf"),)
    return steps[epf_iters], steps[epf_iters + 1]


def generation_fit(generation, global_scale, quant_dc, x_qm_scale,
                   epf_iters, lf_frame):
    """How a generation could have written these values: None, or
    (low, distance, high, setting, share), the distances its curve gives
    for the LF quantisers that round to quant_dc, cut down to those the
    generation writes this x_qm_scale and these filter passes for; `share`
    is how much of them is left after the cut, 1 for all.

    `setting` is None unless quant_dc is the generation's smallest, as it
    is where the cap holds: then global_scale = int(cap * LF quantiser)
    gives the distance closely, and `setting` is the round setting it
    fits, or 0 when it fits none.

    `epf_iters` None leaves the filter passes out; `lf_frame` None says
    the frame cannot show whether the generation would have made one.
    """
    cap = generation["cap"]
    curve = generation["curve"]
    least = int(65536 / cap + 0.5)
    if quant_dc < least:
        return None
    # quant_dc = int(quant * 65536 / global_scale + 0.5), and the cap
    # keeps quant * cap >= global_scale
    quant_low = max(global_scale * (quant_dc - 0.5) / 65536,
                    global_scale / cap)
    quant_high = global_scale * (quant_dc + 0.5) / 65536
    if quant_low >= quant_high:
        return None
    low = distance_of_lf_quant(quant_high, curve)
    high = distance_of_lf_quant(quant_low, curve)
    centre = distance_of_lf_quant(global_scale * quant_dc / 65536, curve)
    capped = None
    if quant_dc == least:
        capped = (distance_of_lf_quant((global_scale + 1) / cap, curve),
                  distance_of_lf_quant(global_scale / cap, curve))
    best = None
    for range_low, range_high in x_qm_ranges(generation, x_qm_scale):
        if epf_iters is not None:
            epf_low, epf_high = epf_range(epf_iters)
            range_low, range_high = (max(range_low, epf_low),
                                     min(range_high, epf_high))
        fit_low, fit_high = max(low, range_low), min(high, range_high)
        if fit_low > fit_high:
            continue
        # without the frame the file is this generation's only below
        # effort 4, where the cap holds or global_scale tells the distance
        if generation["lf_frame"] and lf_frame is False \
                and fit_low >= LF_FRAME_DISTANCE \
                and not (capped and generation["lf_frame"] == "slow"):
            continue
        setting = None
        if capped:
            setting = round_setting(
                max(capped[0] * (1 - ROUND_SLACK), fit_low),
                min(capped[1] * (1 + ROUND_SLACK), fit_high)) or 0
        share = math.log(fit_high / fit_low) / math.log(high / low)
        fit = (fit_low, min(max(centre, fit_low), fit_high), fit_high,
               setting, share)
        if best is None or (setting and not best[3]) \
                or (bool(setting) == bool(best[3]) and share > best[4]):
            best = fit
    return best


def global_scale_distance(global_scale, quant_dc, numerator, generation,
                          x_qm_scale, epf_iters):
    """The distance, if global_scale is int(numerator / distance), below
    the generation's cap, and quant_dc, x_qm_scale and the filter passes
    are what the generation stores for that distance; else None."""
    if global_scale >= GLOBAL_SCALE_MAX:
        return None
    curve = generation["curve"]
    low = numerator / (global_scale + 1)
    high = numerator / global_scale
    if global_scale > generation["cap"] * lf_quant(low, curve):
        return None
    if not (stored_quant_dc(lf_quant(high, curve), global_scale) <= quant_dc
            <= stored_quant_dc(lf_quant(low, curve), global_scale)):
        return None
    if not any(a <= high and low <= b
               for a, b in x_qm_ranges(generation, x_qm_scale)):
        return None
    if epf_iters is not None:
        epf_low, epf_high = epf_range(epf_iters)
        if high < epf_low or low >= epf_high:
            return None
    return numerator / (global_scale + 0.5)


def distance_candidates(global_scale, quant_dc, x_qm_scale, lf_frame=False,
                        epf_iters=None):
    """The distance the encoder was asked for, under each reading the
    stored values fit, as {reading: (low, distance, high, weight)}; empty
    when none fits, which no libjxl file is known to do.

    * {"global_scale": ...} when global_scale tells it: it is
      int(numerator / distance) for the numerator of efforts 5 to 7, or
      for that of the efforts below where that gives a round setting and
      no capped reading gives another;
    * "global_scale" and curves of the generations before 0.9, when the
      first form holds for a distance that is not a round setting and
      those generations fit too: their search for the best quantisation
      leaves such a global_scale by chance, and the two cannot be told
      apart;
    * {"cap <curve>": ...} when the cap holds and, of the readings that
      pin the distance down, one alone gives a round setting, or one
      rounder than the others': that one;
    * else one entry per LF curve that a generation of GENERATIONS could
      have used: the LF quantiser a file stores is global_scale *
      quant_dc / 65536, and a curve read backwards turns it into a
      distance. `weight` adds up the generations' shares: one that fits
      only at the edge of what quant_dc's rounding allows counts little.

    `epf_iters` is the frame's number of filter passes; where no reading
    fits them (the caller of the encoder set them) they are left out.
    `lf_frame` says whether the LF is coded in a frame of its own, None
    for a picture stored smaller, which never has one.
    """
    by_name = {g["name"]: g for g in GENERATIONS}
    with_and_without = (epf_iters, None) if epf_iters is not None else (None,)
    for passes in with_and_without:
        for name in ("0.9", "0.11"):
            distance = global_scale_distance(
                global_scale, quant_dc, GLOBAL_SCALE_NUMERATOR,
                by_name[name], x_qm_scale, passes)
            if distance is None:
                continue
            fits = {"global_scale": (distance, distance, distance, 1)}
            if round_setting(GLOBAL_SCALE_NUMERATOR / (global_scale + 1),
                             GLOBAL_SCALE_NUMERATOR / global_scale):
                return fits
            for generation in GENERATIONS:
                if generation["curve"] == by_name[name]["curve"]:
                    continue
                fit = generation_fit(generation, global_scale, quant_dc,
                                     x_qm_scale, passes, lf_frame)
                if fit is not None:
                    fits.setdefault(generation["curve"], fit[:3] + fit[4:])
            return fits
    for passes in with_and_without:
        fast = fast_name = None
        for name in ("0.7", "0.8", "0.9", "0.11"):
            fast = global_scale_distance(
                global_scale, quant_dc, GLOBAL_SCALE_NUMERATOR_FAST,
                by_name[name], x_qm_scale, passes)
            if fast is not None:
                fast_name = name
                break
        fits = {}
        for generation in GENERATIONS:
            fit = generation_fit(generation, global_scale, quant_dc,
                                 x_qm_scale, passes, lf_frame)
            if fit is None:
                continue
            curve = generation["curve"]
            if curve in fits:
                old = fits[curve]
                weight = old[4] + fit[4]
                fit = (min(old[0], fit[0]),
                       math.exp((old[4] * math.log(old[1])
                                 + fit[4] * math.log(fit[1])) / weight),
                       max(old[2], fit[2]), old[3] or fit[3], weight)
            fits[curve] = fit
        if fits or fast is not None:
            break
    if not fits and fast is None:
        return {}
    # libjxl 0.6 and 0.7 code the LF in a frame of its own from
    # LF_FRAME_DISTANCE on; later ones only when asked to
    if lf_frame and "0.7" in fits and fits["0.7"][2] >= LF_FRAME_DISTANCE:
        fits = {"0.7": fits["0.7"]}
        if fast_name != "0.7":
            fast = None
    exact = (fast, fast, fast, 1)
    settings = {curve: fit[3] for curve, fit in fits.items() if fit[3]}
    fast_setting = None
    if fast is not None:
        fast_setting = round_setting(
            GLOBAL_SCALE_NUMERATOR_FAST / (global_scale + 1),
            GLOBAL_SCALE_NUMERATOR_FAST / global_scale)
    if fast_setting and not settings:
        return {"global_scale": exact}
    if not fast_setting and settings:
        best = min(round_rank(setting) for setting in settings.values())
        roundest = sorted((curve, setting)
                          for curve, setting in settings.items()
                          if round_rank(setting) == best)
        if len({setting for _, setting in roundest}) == 1:
            curve, setting = roundest[0]
            return {"cap " + curve: (setting, setting, setting, 1)}
    # a search for the best quantisation can leave any global_scale, that
    # of the fast efforts for another distance included: without a round
    # setting it tells nothing unless no curve fits
    if not fits:
        return {"global_scale": exact}
    return {curve: fit[:3] + fit[4:] for curve, fit in fits.items()}


def estimate_distance(global_scale, quant_dc, x_qm_scale, lf_frame=False,
                      epf_iters=None):
    """One figure from distance_candidates: (distance, basis, low, high),
    or None when no reading fits.

    Where several curves fit, the distance is the geometric mean of
    their candidates, each counted by its weight; `low` and `high` are
    the ends of what the candidates allow; `basis` is "global_scale",
    "cap" and the curve, or "lf" and the curves that fit. Where
    global_scale's form holds beside curves, the distance is the form's
    and `basis` is "global_scale or lf" and those curves.
    """
    fits = distance_candidates(global_scale, quant_dc, x_qm_scale, lf_frame,
                               epf_iters)
    if not fits:
        return None
    low = min(fit[0] for fit in fits.values())
    high = max(fit[2] for fit in fits.values())
    if len(fits) == 1:
        name, fit = next(iter(fits.items()))
        basis = name if name == "global_scale" or name.startswith("cap ") \
            else "lf " + name
        return fit[1], basis, low, high
    if "global_scale" in fits:
        curves = [name for name in fits if name != "global_scale"]
        return fits["global_scale"][1], \
            "global_scale or lf " + "|".join(curves), low, high
    weight = sum(fit[3] for fit in fits.values())
    distance = math.exp(sum(fit[3] * math.log(fit[1])
                            for fit in fits.values()) / weight)
    return distance, "lf " + "|".join(fits), low, high


def quality_of_distance(distance):
    """cjxl's --quality for a distance (JxlEncoderDistanceFromQuality,
    backwards)."""
    if distance <= 0:
        return 100.0
    if distance <= 6.4:
        return min(100 - (distance - 0.1) / 0.09, 100.0)
    a, b, c = 53 / 3000, -23 / 20, 25 - distance
    if b * b < 4 * a * c:
        return 0.0
    return max((-b - (b * b - 4 * a * c) ** 0.5) / (2 * a), 0.0)


# libjxl's lossy modular mode stores XYB as integers, X in units of
# 1 / scale, Y and B in units of 16 / scale; the units are written as the
# frame's LF weights. With its default squeeze it then divides every
# squeezed channel by a number that grows with the distance, the largest
# int(numerator * distance ** power); the trees carry these numbers from
# the effort on that learns a tree. By generation, from enc_modular.cc of
# 0.7.0, 0.11.2 and 0.12.0 and checked on files of 0.7 to 0.13.
#
# Such a frame does not look like a VarDCT frame of the same distance.
# `knee` and `slope` give the VarDCT distance that measures the same
# (jxl_check.py score, against JPEGs of the same pictures): the distance
# itself up to the knee, and `slope` times what is past it.
MODULAR_GENERATIONS = (
    {"name": "0.7", "scale": 32768.0, "numerator": 614.4, "power": 1.0,
     "knee": 1.5, "slope": 0.62},
    {"name": "0.11", "scale": 65536.0, "numerator": 1228.8, "power": 1.0,
     "knee": 1.5, "slope": 0.62},
    {"name": "0.12", "scale": 65536.0, "numerator": 2048.0, "power": 1.2,
     "knee": 0.0, "slope": 1.07},
)
MODULAR_UNITS = (1.0, 16.0, 16.0)
# Without squeeze it quantises by the units instead: each is
# 1 + slope * distance times as large.
MODULAR_UNIT_SLOPES = (23.0, 14.0, 14.0)
# An LF weight is stored as a half-precision float, of 11 significant
# bits, and libjxl does not round to the nearest.
HALF_FLOAT_SLACK = 2.0 ** -10
# libjxl takes no larger distance; a reading past it is not libjxl's.
DISTANCE_MAX = 25.0


def modular_distance_candidates(multiplier, squeeze, weights):
    """The distances libjxl's lossy modular mode may have been given, as
    {reading: (low, high, generation)}: "squeeze" and the generation,
    from the largest number its trees multiply by, or "units" and the
    scale, from the LF weights of a frame without squeeze, which has no
    generation. Empty when the weights are not libjxl's, or the trees
    carry no such number."""
    found = {}
    if not weights:
        return found
    for generation in MODULAR_GENERATIONS:
        units = [weight * generation["scale"] / unit
                 for weight, unit in zip(weights, MODULAR_UNITS)]
        if all(abs(unit - 1) <= HALF_FLOAT_SLACK for unit in units):
            if squeeze and multiplier > 1:
                power = 1 / generation["power"]
                numerator = generation["numerator"]
                low = (multiplier / numerator) ** power
                if low <= DISTANCE_MAX:
                    found["squeeze " + generation["name"]] = (
                        low, ((multiplier + 1) / numerator) ** power,
                        generation)
        elif not squeeze and multiplier == 1:
            low = max((unit * (1 - HALF_FLOAT_SLACK) - 1) / slope
                      for unit, slope in zip(units, MODULAR_UNIT_SLOPES))
            high = min((unit * (1 + HALF_FLOAT_SLACK) - 1) / slope
                       for unit, slope in zip(units, MODULAR_UNIT_SLOPES))
            if 0 < low <= high and low <= DISTANCE_MAX:
                found["units %d" % generation["scale"]] = (low, high, None)
    return found


def modular_as_vardct(distance, generation):
    """The VarDCT distance that measures the same as a squeezed modular
    frame of this distance; None for a frame without squeeze, which was
    not measured at enough distances."""
    if generation is None:
        return None
    knee = generation["knee"]
    return min(distance, knee) + generation["slope"] * max(distance - knee, 0)


def estimate_modular_distance(multiplier, squeeze, weights):
    """One figure from modular_distance_candidates: (distance, basis, low,
    high, exact, the same as a VarDCT distance or None), or None when
    there is no reading.

    A reading is exact when a round setting lies in its range. Of two
    readings the one with a round setting is taken; where that does not
    decide, the distances are the middle of both and `basis` names both.
    """
    fits = modular_distance_candidates(multiplier, squeeze, weights)
    if not fits:
        return None
    rounds = {name: round_setting(low, high)
              for name, (low, high, _) in fits.items()}
    chosen = [name for name in fits if rounds[name] is not None]
    if len(fits) > 1 and len(chosen) != 1:
        low = min(fit[0] for fit in fits.values())
        high = max(fit[1] for fit in fits.values())
        worth = [modular_as_vardct((fit[0] * fit[1]) ** 0.5, fit[2])
                 for fit in fits.values()]
        return ((low * high) ** 0.5, " or ".join(fits), low, high, False,
                None if None in worth else (min(worth) * max(worth)) ** 0.5)
    name = chosen[0] if chosen else next(iter(fits))
    low, high, generation = fits[name]
    exact = rounds[name] is not None
    distance = rounds[name] if exact else (low * high) ** 0.5
    return (distance, name, low, high, exact,
            modular_as_vardct(distance, generation))


# A recompressed JPEG keeps its coefficients as the JPEG quantised them:
# global_scale 65536 and quant_dc 1, and the LF dequantisation weights are
# the DC steps of the JPEG's quantisation tables over 8 * 255, in the
# order Cb, Y, Cr.
JPEG_LF_STEP = 8 * 255
JPEG_LUMA_DC, JPEG_CHROMA_DC = 16, 17


def libjpeg_dc_step(base, quality):
    """First entry of libjpeg's quantisation table for a quality."""
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    return max(1, min(255, (base * scale + 50) // 100))


def jpeg_qualities(luma_step, chroma_step):
    """The libjpeg qualities whose tables start with these DC steps, as
    (lowest, highest), or None when no quality gives them. A grey JPEG has
    no chroma table: `chroma_step` is then None."""
    fits = [q for q in range(1, 101)
            if libjpeg_dc_step(JPEG_LUMA_DC, q) == luma_step
            and chroma_step in (None, libjpeg_dc_step(JPEG_CHROMA_DC, q))]
    return (fits[0], fits[-1]) if fits else None


def add_verdict(info):
    """Add what the headers mean: `storage`, for a lossy frame the
    distance where one can be read, for a recompressed JPEG its DC steps
    and quality.

    `storage` is "jpeg" (a JPEG's own coefficients, recompressed without
    further loss), "lossy" (XYB, VarDCT, a frame or one of its extra
    channels stored smaller than the picture, or a modular frame whose
    trees divide values or whose palette holds differences: read_modular),
    "lossless" (modular, not XYB, and no tree or palette of the frame
    says otherwise; values changed before coding would not show, nor
    does libjxl's lossy mode without squeeze at its fastest efforts) or
    "unknown" (not XYB, and the frame header was not reached, its trees
    could not all be read, or it is squeezed under a tree that shows
    neither: add_verdict's fast_squeeze). Without the entropy decoder a
    modular frame's trees are not read, and it counts as lossless unread.

    A squeezed lossy modular frame also gets `vardct_distance`, the
    VarDCT distance that measures the same (modular_as_vardct).
    """
    encoding = info.get("encoding")
    scale, quant_dc = info.get("global_scale"), info.get("quant_dc")
    jpeg = info["jbrd"] or (encoding == "vardct" and info.get("xyb") is False
                            and scale == 65536 and quant_dc == 1)
    if jpeg:
        info["storage"] = "jpeg"
        weights = info.get("lf_dequant")
        if weights and scale == 65536 and quant_dc == 1:
            steps = [int(w * JPEG_LF_STEP + 0.5) for w in weights]
            info["jpeg_dc_steps"] = (steps[1], steps[0], steps[2])
            info["jpeg_quality"] = jpeg_qualities(
                steps[1],
                None if info.get("color_space") == "gray" else steps[0])
    elif info.get("xyb") or encoding == "vardct":
        info["storage"] = "lossy"
        modular = info.get("modular")
        if encoding == "modular" and modular and modular["checked"]:
            estimate = estimate_modular_distance(
                modular["multiplier"], "squeeze" in modular["transforms"],
                info.get("lf_dequant"))
            if estimate:
                distance, basis, low, high, exact, as_vardct = estimate
                info["distance"] = distance
                info["distance_basis"] = basis
                info["distance_exact"] = exact
                info["distance_range"] = (low, high)
                info["quality"] = quality_of_distance(distance)
                if as_vardct is not None:
                    info["vardct_distance"] = as_vardct
        if encoding == "vardct" and scale is not None:
            estimate = None
            if not info["xyb"]:
                # the same quantiser leaves far more error without XYB, so
                # its distance says nothing of the quality
                info["no_distance"] = "not XYB"
            elif FLAG_SKIP_ADAPTIVE_LF_SMOOTHING & info["flags"]:
                # libjxl sets this flag only on a recompressed JPEG
                info["no_distance"] = "not libjxl"
            else:
                estimate = estimate_distance(
                    scale, quant_dc, info["x_qm_scale"],
                    None if info["upsampling"] > 1
                    else FLAG_USE_LF_FRAME & info["flags"] != 0,
                    info["epf_iters"])
                if estimate is None:
                    info["no_distance"] = "not libjxl"
            if estimate:
                distance, basis, low, high = estimate
                info["distance"] = distance
                info["distance_basis"] = basis
                info["distance_exact"] = basis == "global_scale" \
                    or basis.startswith("cap ")
                info["distance_range"] = (low, high)
                info["quality"] = quality_of_distance(distance)
    elif encoding == "modular":
        modular = info.get("modular")
        reduced = max([info.get("upsampling", 1)]
                      + info.get("extra_channel_upsampling", [])) > 1
        if reduced or (modular and (modular["multiplier"] > 1
                                    or modular["delta_palette"])):
            # stored smaller than the picture, or with values divided
            info["storage"] = "lossy"
        elif modular and modular["checked"]:
            # squeezed channels under a tree that tells no channels
            # apart: libjxl's lossy mode at its fastest efforts, or its
            # lossless progressive mode at the same efforts
            fast_squeeze = "squeeze" in modular["transforms"] and not (
                modular["properties"] & TREE_CHANNEL_PROPERTIES)
            info["storage"] = "unknown" if fast_squeeze else "lossless"
        elif not info["entropy"]:
            info["storage"] = "lossless"
        else:
            info["storage"] = "unknown"
    else:
        info["storage"] = "unknown"


def label(info):
    """A short text for the picture's storage and strength."""
    storage = info.get("storage", "unknown")
    if storage == "jpeg":
        quality = info.get("jpeg_quality")
        if quality:
            return "JPEG q%d-%d" % quality if quality[0] != quality[1] \
                else "JPEG q%d" % quality[0]
        return "JPEG"
    if storage == "lossy":
        if "distance" not in info:
            if info.get("encoding") == "modular":
                return "lossy (modular)"
            return "lossy (%s)" % info["no_distance"] \
                if "no_distance" in info else "lossy"
        distance = info["distance"]
        text = "lossy %sd%s (%s)" % (
            "" if info["distance_exact"] else "~",
            "%.2f" % distance if distance < 1 else "%.1f" % distance,
            "q%.0f" % info["quality"] if info["quality"] < 99.5 else "q>99")
        if info.get("upsampling", 1) > 1:
            text += " 1/%d size" % info["upsampling"]
        if info.get("encoding") == "modular":
            text += " modular"
        return text
    return {"lossless": "lossless", "unknown": "?"}[storage]


def read(source, entropy=False):
    """Describe a JPEG XL file given as a path or as bytes.

    Returns a dict and never raises for a file it cannot follow: the dict
    then holds what was read and a `stopped` reason. `toc_ok` is True when
    every frame's section sizes, added up, end exactly at the end of the
    codestream; it is None when that could not be checked.

    With `entropy`, an ICC profile stream, a TOC permutation, patches and
    splines are decoded instead of stopping the reader, and the trees of
    the described frame are read when it is modular; `entropy_decoded`
    lists those met.
    """
    info = {"container": False, "jbrd": False, "toc_ok": None,
            "stopped": None, "entropy": entropy, "entropy_decoded": []}
    try:
        if isinstance(source, (bytes, bytearray, memoryview)):
            data = bytes(source)
        else:
            with open(source, "rb") as handle:
                data = handle.read()
        info["file_size"] = len(data)
        if data.startswith(CONTAINER_SIGNATURE):
            info["container"] = True
            data = read_boxes(data, info)
            if not data:
                raise Stop(info["stopped"] or "no codestream box")
        elif data[:2] == CODESTREAM_SIGNATURE:
            info["codestream_offset"] = 0
        else:
            raise Stop("not a JPEG XL file")
        read_codestream(data, info, entropy)
    except Stop as stop:
        info["stopped"] = str(stop)
    except Exception as error:      # a malformed file must not raise
        info["stopped"] = "error: %s: %s" % (type(error).__name__, error)
    try:
        add_verdict(info)
        info["label"] = label(info)
    except Exception as error:
        info["stopped"] = "error: %s: %s" % (type(error).__name__, error)
    return info


COLUMNS = (
    "form", "storage", "jbrd", "encoding", "xyb", "width", "height",
    "bits_per_sample", "alpha", "animation", "want_icc", "frames_before",
    "flag_names", "upsampling", "global_scale", "quant_dc", "x_qm_scale",
    "distance", "distance_range", "distance_basis", "distance_exact",
    "vardct_distance", "quality",
    "jpeg_dc_steps", "jpeg_quality", "toc_ok", "entropy_decoded", "stopped",
    "label",
)


def format_value(value):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return "%.3f" % value
    if isinstance(value, dict):
        return "1"
    if isinstance(value, (list, tuple)):
        return ",".join(format_value(v) for v in value) or "-"
    return str(value)


def main(arguments):
    """Print one tab-separated line per file, after a header line.

    The entropy decoder is on; `--headers-only` before the paths turns it
    off, and `stopped` then names what lay in the way.
    """
    out = sys.stdout
    if hasattr(out, "reconfigure"):
        out.reconfigure(encoding="utf-8")
    entropy = "--headers-only" not in arguments
    paths = [a for a in arguments if a != "--headers-only"]
    out.write("\t".join(("file",) + COLUMNS) + "\n")
    for path in paths:
        info = read(path, entropy)
        if info["container"]:
            info["form"] = "container"
        elif "codestream_offset" in info:
            info["form"] = "codestream"
        out.write("\t".join(
            [path] + [format_value(info.get(c)) for c in COLUMNS]) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
