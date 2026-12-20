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

From what was read, `storage` says lossless, lossy or a recompressed
JPEG; for a lossy VarDCT frame `distance` is the distance the encoder was
asked for, worked back from the quantiser, and for a recompressed JPEG
`jpeg_quality` is the range of libjpeg qualities its DC steps fit.

As a program: `jxl_header.py [--headers-only] FILE...` prints one
tab-separated line per file, with the entropy decoder on unless
`--headers-only` is given.
"""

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
    """Reads bit fields, least significant bit first, from a bytes object."""

    def __init__(self, data, byte_pos=0):
        self.data = data
        self.pos = byte_pos * 8

    def bits(self, count):
        if count == 0:
            return 0
        end = self.pos + count
        if end > len(self.data) * 8:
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
        if self.pos > len(self.data) * 8:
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
        if self.pos + total > len(self.data) * 8:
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

    def __init__(self, br, num_contexts):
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


def read_lf_global(data, start, size, frame, info, entropy):
    """Read the quantiser from the start of a VarDCT frame's LfGlobal.

    LfGlobal holds, in this order: patches, splines, noise parameters, the
    LF channel dequantisation weights, then the quantiser.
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
    frame["global_scale"] = br.u32(bits_offset(11, 1), bits_offset(11, 2049),
                                   bits_offset(12, 4097),
                                   bits_offset(16, 8193))
    frame["quant_dc"] = br.u32(val(16), bits_offset(5, 1), bits_offset(8, 1),
                               bits_offset(16, 1))
    frame["quantiser_end"] = br.byte_pos() + 1


def read_frame(data, pos, info, width, height, entropy):
    """Read one frame's header and TOC; return (frame, end of the frame).

    For a VarDCT frame the quantiser is read too. A reason the quantiser
    or the frame's end cannot be had is left in `frame["stopped"]`; the end
    is then None when the TOC could not be read.
    """
    br = BitReader(data, pos)
    frame = read_frame_header(br, info, width, height)
    entries = count_sections(frame)
    frame["toc_entries"] = entries
    if entries > 65536:
        raise Stop("too many TOC entries")
    frame["toc_permuted"] = br.bool()
    first = 0                   # place of LfGlobal among the stored sections
    if frame["toc_permuted"]:
        if not entropy:
            frame["stopped"] = "permuted TOC"
            return frame, None
        first = read_toc_permutation(br, entries)[0]
        note_decoded(info, "toc_permutation")
    br.to_byte_boundary()
    sizes = [br.u32(*TOC_SIZE) for _ in range(entries)]
    br.to_byte_boundary()
    start = br.byte_pos()
    end = start + sum(sizes)
    frame["sections_start"] = start
    frame["sections_size"] = sum(sizes)
    if frame["encoding"] == "vardct" and end <= len(data):
        try:
            read_lf_global(data, start + sum(sizes[:first]), sizes[first],
                           frame, info, entropy)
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
        frame, end = read_frame(data, pos, info, info["width"],
                                info["height"], entropy)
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
                "quant_dc", "quantiser_end"):
        if key in frame:
            info[key] = frame[key]


# ---------------------------------------------------------------------------
# From the quantiser back to the distance the encoder was asked for.
# ---------------------------------------------------------------------------

# libjxl sets the LF quantiser from the distance alone (InitialQuantDC in
# enc_adaptive_quantization.cc): numerator / effective distance, where the
# effective distance is knee * (distance / knee) ** power, kept between
# half the distance and the distance. Three sets of (numerator, knee,
# power) are known, named after the first libjxl version seen using each.
LF_CURVES = {
    "0.7": (1.12, 2.9, 0.57),
    "0.8": (1.1, 1.5, 0.66),
    "0.10": (1.095924047623553, 0.3, 0.83),
}
LF_QUANT_MAX = 50.0

# With the "0.10" curve the encoder also sets global_scale from the distance
# alone, int(numerator / distance), unless it searches for the best
# quantisation (effort 8 and up). The numerator is 65536 * 0.39 / 5 at
# efforts 5 to 7 and 65536 * 0.79 / 5 below, and global_scale is capped at
# 6553.6 * the LF quantiser.
GLOBAL_SCALE_NUMERATOR = 65536 * 0.39 / 5
GLOBAL_SCALE_NUMERATOR_FAST = 65536 * 0.79 / 5
GLOBAL_SCALE_CAP = 4096 * 1.6
GLOBAL_SCALE_MAX = 32768

# quant_dc is a rounded integer of at least 10, which leaves the LF
# quantiser known to 5 % and, through the "0.10" curve, the distance to 6 %.
LF_DISTANCE_SLACK = 1.06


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


def global_scale_distance(global_scale, quant_dc, numerator):
    """The distance, if global_scale is int(numerator / distance) and
    quant_dc is what the "0.10" curve stores for that distance; else None."""
    if global_scale >= GLOBAL_SCALE_MAX:
        return None
    low = numerator / (global_scale + 1)
    high = numerator / global_scale
    if global_scale > GLOBAL_SCALE_CAP * lf_quant(low, "0.10"):
        return None
    if (stored_quant_dc(lf_quant(high, "0.10"), global_scale) <= quant_dc
            <= stored_quant_dc(lf_quant(low, "0.10"), global_scale)):
        return numerator / (global_scale + 0.5)
    return None


def distance_candidates(global_scale, quant_dc, x_qm_scale, lf_frame=False):
    """The distance the encoder was asked for, under each reading the
    stored values fit: {"global_scale": distance} when global_scale tells
    it, else {curve: distance} for one or more of LF_CURVES.

    The LF quantiser a file stores is global_scale * quant_dc / 65536; a
    curve read backwards turns it into a distance. Which curve the encoder
    used is not stored. What tells them apart, as seen in files of cjxl
    0.7.0, 0.8.2, 0.10.2 to 0.10.4, 0.11.2 and 0.12.0:

    * "0.7" always stores quant_dc 16, and codes the LF in a frame of its
      own (`lf_frame`) at distance 5;
    * "0.7" and "0.8" store x_qm_scale 2 at distance 1 and 3 at distance
      2.5 and 5;
    * "0.10" from libjxl 0.11 on stores x_qm_scale 3 or more, and 4 or
      more past distance 2.5.
    """
    distance = global_scale_distance(global_scale, quant_dc,
                                     GLOBAL_SCALE_NUMERATOR)
    if distance is None and x_qm_scale >= 4:
        distance = global_scale_distance(global_scale, quant_dc,
                                         GLOBAL_SCALE_NUMERATOR_FAST)
    if distance is not None:
        return {"global_scale": distance}
    stored = global_scale * quant_dc / 65536
    by_curve = {curve: distance_of_lf_quant(stored, curve)
                for curve in LF_CURVES}

    def old_fits(d):
        return (x_qm_scale == 2 and d < 2.5) or (x_qm_scale == 3 and d > 1)

    fits = {}
    if quant_dc == 16 and old_fits(by_curve["0.7"]):
        fits["0.7"] = by_curve["0.7"]
        if lf_frame:
            return fits
    if old_fits(by_curve["0.8"]):
        fits["0.8"] = by_curve["0.8"]
    if x_qm_scale >= 4 or (x_qm_scale == 3 and by_curve["0.10"]
                           <= 2.5 * LF_DISTANCE_SLACK):
        fits["0.10"] = by_curve["0.10"]
    return fits or {"0.10": by_curve["0.10"]}


def estimate_distance(global_scale, quant_dc, x_qm_scale, lf_frame=False):
    """One figure from distance_candidates: (distance, basis, low, high).

    Where several curves fit, the distance is the geometric mean of the
    smallest and the largest candidate, which are `low` and `high`; `basis`
    is "global_scale" or "lf" and the curves that fit.
    """
    fits = distance_candidates(global_scale, quant_dc, x_qm_scale, lf_frame)
    low, high = min(fits.values()), max(fits.values())
    if "global_scale" in fits:
        return low, "global_scale", low, high
    return (low * high) ** 0.5, "lf " + "|".join(fits), low, high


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
    """Add what the headers mean: `storage`, and for a lossy VarDCT frame
    the distance, for a recompressed JPEG its DC steps and quality.

    `storage` is "jpeg" (a JPEG's own coefficients, recompressed without
    further loss), "lossy", "lossless" (modular and not XYB: nothing in
    the headers says lossy, which a lossy palette or values quantised
    before coding would not show) or "unknown" (not XYB, and the frame
    header was not reached).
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
        if encoding == "vardct" and scale is not None:
            if info["xyb"]:
                distance, basis, low, high = estimate_distance(
                    scale, quant_dc, info["x_qm_scale"],
                    FLAG_USE_LF_FRAME & info["flags"] != 0)
            else:
                distance = low = high = distance_of_lf_quant(
                    scale * quant_dc / 65536, "0.10")
                basis = "lf 0.10"
            info["distance"] = distance
            info["distance_basis"] = basis
            info["distance_range"] = (low, high)
            info["quality"] = quality_of_distance(distance)
    elif encoding == "modular":
        info["storage"] = "lossless"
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
            return "lossy (modular)" if info.get("encoding") == "modular" \
                else "lossy"
        distance = info["distance"]
        text = "lossy %sd%s (%s)" % (
            "" if info["distance_basis"] == "global_scale" else "~",
            "%.2f" % distance if distance < 1 else "%.1f" % distance,
            "q%.0f" % info["quality"] if info["quality"] < 99.5 else "q>99")
        if info.get("upsampling", 1) > 1:
            text += " 1/%d size" % info["upsampling"]
        return text
    return {"lossless": "lossless", "unknown": "?"}[storage]


def read(source, entropy=False):
    """Describe a JPEG XL file given as a path or as bytes.

    Returns a dict and never raises for a file it cannot follow: the dict
    then holds what was read and a `stopped` reason. `toc_ok` is True when
    every frame's section sizes, added up, end exactly at the end of the
    codestream; it is None when that could not be checked.

    With `entropy`, an ICC profile stream, a TOC permutation, patches and
    splines are decoded instead of stopping the reader; `entropy_decoded`
    lists those met.
    """
    info = {"container": False, "jbrd": False, "toc_ok": None,
            "stopped": None, "entropy_decoded": []}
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
    "distance", "distance_range", "distance_basis", "quality",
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
