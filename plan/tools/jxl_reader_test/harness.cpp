// Test harness for adJxlQuality.cpp: dumps what the reader found for each
// file of a list, times it, and runs a mutation fuzz over the files.
//
//   harness dump LIST OUT.tsv
//   harness time LIST [OUT.tsv]
//   harness fuzz LIST COUNT SEED [EMIT_DIR EMIT_EVERY]
//   harness one FILE
//
// LIST: one path a line, UTF-8.
#define NOMINMAX
#include <windows.h>
#include <malloc.h>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <map>
#include <new>

#include "adJxlQuality.cpp"

// --- allocation tracking ----------------------------------------------------
static size_t g_current = 0, g_peak = 0;
void * operator new(size_t size)
{
    void * p = malloc(size ? size : 1);
    if (!p)
        throw std::bad_alloc();
    g_current += _msize(p);
    if (g_current > g_peak)
        g_peak = g_current;
    return p;
}
void operator delete(void * p) noexcept
{
    if (p)
    {
        g_current -= _msize(p);
        free(p);
    }
}
void operator delete(void * p, size_t) noexcept { operator delete(p); }
void * operator new[](size_t size) { return operator new(size); }
void operator delete[](void * p) noexcept { operator delete(p); }
void operator delete[](void * p, size_t) noexcept { operator delete(p); }

// --- files ------------------------------------------------------------------
static std::wstring Wide(const std::string & utf8)
{
    int n = MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), -1, NULL, 0);
    std::wstring w(n, 0);
    MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), -1, &w[0], n);
    w.resize(n - 1);
    return w;
}

static bool ReadFileBytes(const std::string & path, std::vector<unsigned char> & bytes)
{
    FILE * f = _wfopen(Wide(path).c_str(), L"rb");
    if (!f)
        return false;
    _fseeki64(f, 0, SEEK_END);
    long long size = _ftelli64(f);
    _fseeki64(f, 0, SEEK_SET);
    bytes.resize(size_t(size));
    size_t got = size ? fread(bytes.data(), 1, size_t(size), f) : 0;
    fclose(f);
    return got == size_t(size);
}

static std::vector<std::string> ReadList(const char * path)
{
    std::vector<std::string> lines;
    std::vector<unsigned char> bytes;
    if (!ReadFileBytes(path, bytes))
    {
        fprintf(stderr, "cannot read %s\n", path);
        exit(2);
    }
    std::string line;
    for (unsigned char c : bytes)
    {
        if (c == '\n')
        {
            if (!line.empty())
                lines.push_back(line);
            line.clear();
        }
        else if (c != '\r')
            line += char(c);
    }
    if (!line.empty())
        lines.push_back(line);
    return lines;
}

static double Now()
{
    LARGE_INTEGER t, f;
    QueryPerformanceCounter(&t);
    QueryPerformanceFrequency(&f);
    return double(t.QuadPart) / double(f.QuadPart);
}

// --- dump -------------------------------------------------------------------
static const char * const COLUMNS =
    "storage\tcontainer\tjbrd\theader\twidth\theight\txyb\twant_icc\tcolor_space\textra_channels\tpreview\tanimation\ticc_size\t"
    "frame\ttype\tmodular\tflags\tdo_ycbcr\tsubsampling\tupsampling\tgroup_size_shift\tx_qm_scale\tpasses\tframe_size\t"
    "toc_entries\ttoc_permuted\tpatches\tsplines\tlf_dequant\tglobal_scale\tquant_dc\tframes_read\ttoc_ok\tdecoded\tstopped\t"
    "distance\texact\tlow\thigh\tjpeg_quality\tjpeg_steps\tchroma\tfollowed\t"
    "epf_iters\tec_upsampling\ttrees\tshared_tree\tmultiplier\ttransforms\tdelta_palette\town_trees\tchannel_properties\t"
    "trees_checked\tbasis\tvardct_distance\tno_distance";

static void Num(std::string & out, bool has, unsigned long long value)
{
    char buffer[32];
    if (has)
        sprintf_s(buffer, "%llu\t", value);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
}

static void Real(std::string & out, double value, char end)
{
    char buffer[40];
    sprintf_s(buffer, "%.17g%c", value, end);
    out += buffer;
}

static std::string Dump(const unsigned char * data, size_t size, const char ** stoppedOut = NULL)
{
    using namespace ad;
    TInfo info;
    Read(data, size, info);
    TJxlQuality q = Verdict(info);
    q.followed = info.stopped == NULL;
    TJxlQuality p = GetJxlQuality(data, size);
    if (p.storage != q.storage || p.modular != q.modular || p.distance != q.distance || p.exact != q.exact ||
        p.distanceLow != q.distanceLow || p.distanceHigh != q.distanceHigh || p.upsampling != q.upsampling ||
        p.jpegQualityLow != q.jpegQualityLow || p.jpegQualityHigh != q.jpegQualityHigh || p.jpegLumaStep != q.jpegLumaStep ||
        p.jpegChromaStep != q.jpegChromaStep || p.chroma != q.chroma || p.followed != q.followed ||
        p.vardctDistance != q.vardctDistance || p.noDistance != q.noDistance)
    {
        fprintf(stderr, "GetJxlQuality differs from Read + Verdict\n");
        exit(3);
    }
    if (stoppedOut)
        *stoppedOut = info.stopped;
    static const char * const STORAGE[] = { "unknown", "lossless", "lossy", "jpeg" };
    std::string out = STORAGE[q.storage];
    out += '\t';
    const TFrame & f = info.frame;
    char buffer[128];
    Num(out, true, info.container);
    Num(out, true, info.jbrd);
    Num(out, true, info.hasImageHeader);
    Num(out, info.hasImageHeader, info.width);
    Num(out, info.hasImageHeader, info.height);
    Num(out, info.hasImageHeader, info.xyb);
    Num(out, info.hasImageHeader, info.wantIcc);
    Num(out, info.hasImageHeader, (unsigned long long)info.colorSpace);
    Num(out, info.hasImageHeader, info.extraChannels);
    if (info.hasPreview)
        sprintf_s(buffer, "%llu,%llu\t", info.previewWidth, info.previewHeight);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
    Num(out, info.hasImageHeader, info.animation);
    Num(out, (info.decoded & DECODED_ICC) != 0, info.iccSize);
    Num(out, true, info.hasFrame);
    Num(out, info.hasFrame, (unsigned long long)f.type);
    Num(out, info.hasFrame, f.modular);
    Num(out, info.hasFrame, f.flags);
    Num(out, info.hasFrame, f.doYcbcr);
    if (info.hasFrame)
        sprintf_s(buffer, "%d,%d,%d\t", f.subsampling[0], f.subsampling[1], f.subsampling[2]);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
    Num(out, info.hasFrame, (unsigned long long)f.upsampling);
    Num(out, info.hasFrame && f.modular, (unsigned long long)f.groupSizeShift);
    Num(out, info.hasFrame && !f.modular, (unsigned long long)f.xQmScale);
    Num(out, info.hasFrame, (unsigned long long)f.passes);
    if (info.hasFrame)
        sprintf_s(buffer, "%llu,%llu\t", f.width, f.height);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
    Num(out, info.hasFrame, f.tocEntries);
    Num(out, info.hasFrame, f.tocPermuted);
    Num(out, info.hasFrame && f.hasPatches, f.patches);
    Num(out, info.hasFrame && f.hasSplines, f.splines);
    if (info.hasFrame && f.hasLfDequant)
    {
        Real(out, f.lfDequant[0], ',');
        Real(out, f.lfDequant[1], ',');
        Real(out, f.lfDequant[2], '\t');
    }
    else
        out += "-\t";
    Num(out, info.hasFrame && f.hasGlobalScale, f.globalScale);
    Num(out, info.hasFrame && f.hasQuantDc, f.quantDc);
    Num(out, info.framesRead != 0, info.framesRead);
    Num(out, info.tocOk >= 0, (unsigned long long)info.tocOk);
    Num(out, true, (unsigned long long)info.decoded);
    out += info.stopped ? info.stopped : "-";
    out += '\t';
    if (q.distance != 0)
    {
        Real(out, q.distance, '\t');
        Num(out, true, q.exact);
        Real(out, q.distanceLow, '\t');
        Real(out, q.distanceHigh, '\t');
    }
    else
        out += "-\t-\t-\t-\t";
    if (q.jpegQualityLow)
        sprintf_s(buffer, "%d,%d\t", q.jpegQualityLow, q.jpegQualityHigh);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
    bool steps = q.storage == TJxlQuality::Jpeg && info.hasFrame && f.hasLfDequant && f.hasGlobalScale && f.hasQuantDc &&
        f.globalScale == 65536 && f.quantDc == 1 && std::isfinite(f.lfDequant[0]) && std::isfinite(f.lfDequant[1]) && std::isfinite(f.lfDequant[2]);
    if (steps)
        sprintf_s(buffer, "%d,%d\t", q.jpegLumaStep, q.jpegChromaStep);
    else
        sprintf_s(buffer, "-\t");
    out += buffer;
    sprintf_s(buffer, "%d\t%d\t", q.chroma, int(q.followed));
    out += buffer;
    const TTrees & t = f.trees;
    const bool trees = info.hasFrame && t.begun;
    Num(out, info.hasFrame, (unsigned long long)f.epfIters);
    Num(out, info.hasFrame, (unsigned long long)f.extraUpsampling);
    Num(out, info.hasFrame, t.begun);
    Num(out, trees, t.shared);
    Num(out, trees, t.multiplier);
    Num(out, trees, (unsigned long long)t.transforms);
    Num(out, trees, t.deltaPalette);
    Num(out, trees, t.ownTrees);
    Num(out, trees, (unsigned long long)t.channelProperties);
    Num(out, trees, t.checked);
    out += info.basis[0] ? info.basis : "-";
    out += '\t';
    if (q.vardctDistance != 0)
        Real(out, q.vardctDistance, '\t');
    else
        out += "-\t";
    static const char * const NO_DISTANCE[] = { "-", "not XYB", "not libjxl" };
    out += NO_DISTANCE[q.noDistance];
    return out;
}

// --- fuzz -------------------------------------------------------------------
struct TRandom
{
    uint64_t state;
    explicit TRandom(uint64_t seed) : state(seed) {}
    uint64_t Next()
    {
        uint64_t z = (state += 0x9E3779B97F4A7C15ull);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    size_t Below(size_t n) { return n ? size_t(Next() % n) : 0; }
    // A position in [0, n), mostly near the start.
    size_t Early(size_t n)
    {
        static const size_t SPANS[] = { 16, 64, 256, 1024, 4096, 65536 };
        size_t pick = Below(8);
        size_t span = pick < 6 ? SPANS[pick] : n;
        return Below(std::min(span, n));
    }
};

typedef std::vector<unsigned char> TBytes;

static void PutBox(TBytes & out, const char * kind, const unsigned char * payload, size_t size, int form, TRandom & r)
{
    // form 0: 32-bit size; 1: 64-bit size; 2: size 0 (to the end); 3: a wrong size
    uint64_t total = size + 8;
    unsigned char h[16];
    if (form == 1)
    {
        total += 8;
        h[0] = h[1] = h[2] = 0; h[3] = 1;
        memcpy(h + 4, kind, 4);
        for (int i = 0; i < 8; ++i)
            h[8 + i] = (unsigned char)(total >> (56 - 8 * i));
        out.insert(out.end(), h, h + 16);
    }
    else
    {
        uint64_t stored = form == 2 ? 0 : form == 3 ? r.Next() >> (r.Below(40) + 24) : total;
        for (int i = 0; i < 4; ++i)
            h[i] = (unsigned char)(stored >> (24 - 8 * i));
        memcpy(h + 4, kind, 4);
        out.insert(out.end(), h, h + 8);
    }
    out.insert(out.end(), payload, payload + size);
}

// The boxes of a container file as (kind, payload) pairs; false for a bare
// codestream or a container the walk cannot follow.
struct TBox
{
    char kind[4];
    size_t from, to;
};

static bool Boxes(const TBytes & file, std::vector<TBox> & boxes)
{
    if (file.size() < 12 || memcmp(file.data(), "\0\0\0\x0cJXL ", 8) != 0)
        return false;
    size_t pos = 0;
    while (pos + 8 <= file.size())
    {
        uint64_t length = uint64_t(file[pos]) << 24 | uint64_t(file[pos + 1]) << 16 | uint64_t(file[pos + 2]) << 8 | file[pos + 3];
        size_t header = 8;
        if (length == 1)
        {
            if (pos + 16 > file.size())
                break;
            length = 0;
            for (int i = 8; i < 16; ++i)
                length = length << 8 | file[pos + i];
            header = 16;
        }
        if (length != 0 && length < header)
            break;
        size_t end = length == 0 || length > file.size() - pos ? file.size() : pos + size_t(length);
        TBox box;
        memcpy(box.kind, &file[pos + 4], 4);
        box.from = pos + header;
        box.to = end;
        boxes.push_back(box);
        pos = end;
    }
    return !boxes.empty();
}

static const char * const KINDS[] = { "truncate", "bitflip", "bytes", "insert", "delete", "fill", "boxes", "wrap", "mixed" };
const int KIND_COUNT = 9;

// entropySeeds: the seeds that hold entropy-coded data the reader decodes;
// a third of the inputs come from them, and half of those keep the whole
// file, so that the decoder is reached with its data damaged.
static int Mutate(const std::vector<TBytes> & seeds, const std::vector<size_t> & entropySeeds, TRandom & r, TBytes & out, size_t & seedIndex)
{
    bool entropy = !entropySeeds.empty() && r.Below(3) == 0;
    seedIndex = entropy ? entropySeeds[r.Below(entropySeeds.size())] : r.Below(seeds.size());
    const TBytes & seed = seeds[seedIndex];
    out = seed;
    // Big files mostly as their start alone: the headers are there, and the
    // run stays fast.
    if (out.size() > 65536 && r.Below(entropy ? 2 : 8) != 0)
        out.resize(4096 + r.Below(61440));
    int kind = int(r.Below(KIND_COUNT));
    int rounds = kind == 8 ? 2 + int(r.Below(3)) : 1;
    for (int round = 0; round < rounds; ++round)
    {
        int k = kind == 8 ? int(r.Below(8)) : kind;
        if (out.empty())
            break;
        switch (k)
        {
        case 0:
            out.resize(r.Below(2) ? r.Early(out.size()) : r.Below(out.size()));
            break;
        case 1:
            for (size_t n = 1 + r.Below(8); n; --n)
                out[r.Early(out.size())] ^= (unsigned char)(1u << r.Below(8));
            break;
        case 2:
            for (size_t n = 1 + r.Below(4); n; --n)
                out[r.Early(out.size())] = (unsigned char)r.Next();
            break;
        case 3:
        {
            size_t at = r.Early(out.size());
            unsigned char extra[8];
            size_t n = 1 + r.Below(8);
            for (size_t i = 0; i < n; ++i)
                extra[i] = (unsigned char)r.Next();
            out.insert(out.begin() + at, extra, extra + n);
            break;
        }
        case 4:
        {
            size_t at = r.Early(out.size());
            size_t n = std::min(out.size() - at, 1 + r.Below(8));
            out.erase(out.begin() + at, out.begin() + at + n);
            break;
        }
        case 5:
        {
            size_t at = r.Early(out.size());
            size_t n = std::min(out.size() - at, 1 + r.Below(16));
            memset(&out[at], r.Below(2) ? 0xFF : 0x00, n);
            break;
        }
        case 6:
        {
            // Rebuild the container: drop, repeat, reorder and resize its
            // boxes, renumber jxlp parts, add a box of another file.
            std::vector<TBox> boxes;
            TBytes source = out;
            if (!Boxes(source, boxes))
            {
                out[r.Early(out.size())] ^= 0x10;
                break;
            }
            out.clear();
            size_t count = boxes.size();
            for (size_t i = 0; i < count; ++i)
            {
                TBox box = boxes[r.Below(4) == 0 ? r.Below(count) : i];
                if (r.Below(12) == 0)
                    continue;
                TBytes payload(source.begin() + box.from, source.begin() + box.to);
                if (memcmp(box.kind, "jxlp", 4) == 0 && payload.size() >= 4 && r.Below(3) == 0)
                    payload[r.Below(4)] = (unsigned char)r.Next();
                if (r.Below(10) == 0 && !payload.empty())
                    payload.resize(r.Below(payload.size()));
                int form = r.Below(6) == 0 ? 1 + int(r.Below(3)) : 0;
                PutBox(out, box.kind, payload.data(), payload.size(), form, r);
                if (r.Below(10) == 0)
                {
                    const TBytes & other = seeds[r.Below(seeds.size())];
                    std::vector<TBox> otherBoxes;
                    if (Boxes(other, otherBoxes))
                    {
                        const TBox & b = otherBoxes[r.Below(otherBoxes.size())];
                        size_t to = std::min(b.to, b.from + 65536);
                        PutBox(out, b.kind, other.data() + b.from, to - b.from, 0, r);
                    }
                }
            }
            break;
        }
        case 7:
        {
            // A codestream (bare, or a container's joined) cut into jxlp
            // parts, in or out of order.
            TBytes stream;
            std::vector<TBox> boxes;
            if (Boxes(out, boxes))
            {
                for (const TBox & b : boxes)
                    if (memcmp(b.kind, "jxlc", 4) == 0)
                        stream.insert(stream.end(), out.begin() + b.from, out.begin() + b.to);
                    else if (memcmp(b.kind, "jxlp", 4) == 0 && b.to - b.from >= 4)
                        stream.insert(stream.end(), out.begin() + b.from + 4, out.begin() + b.to);
            }
            else
                stream = out;
            if (stream.empty())
                break;
            size_t parts = 1 + r.Below(5);
            std::vector<size_t> cuts;
            for (size_t i = 1; i < parts; ++i)
                cuts.push_back(r.Early(stream.size()));
            cuts.push_back(0);
            cuts.push_back(stream.size());
            std::sort(cuts.begin(), cuts.end());
            std::vector<size_t> order(cuts.size() - 1);
            for (size_t i = 0; i < order.size(); ++i)
                order[i] = i;
            if (r.Below(2))
                for (size_t i = order.size(); i > 1; --i)
                    std::swap(order[i - 1], order[r.Below(i)]);
            out.clear();
            static const unsigned char SIGNATURE[4] = { 0x0D, 0x0A, 0x87, 0x0A };
            PutBox(out, "JXL ", SIGNATURE, 4, 0, r);
            static const unsigned char FTYP[12] = { 'j', 'x', 'l', ' ', 0, 0, 0, 0, 'j', 'x', 'l', ' ' };
            PutBox(out, "ftyp", FTYP, 12, 0, r);
            if (r.Below(4) == 0)
                PutBox(out, "jbrd", FTYP, r.Below(12), 0, r);
            for (size_t i = 0; i < order.size(); ++i)
            {
                size_t part = order[i];
                TBytes payload(4);
                uint32_t index = uint32_t(part) | (part + 1 == order.size() ? 0x80000000u : 0);
                if (r.Below(16) == 0)
                    index = uint32_t(r.Next());
                for (int b = 0; b < 4; ++b)
                    payload[b] = (unsigned char)(index >> (24 - 8 * b));
                payload.insert(payload.end(), stream.begin() + cuts[part], stream.begin() + cuts[part + 1]);
                PutBox(out, "jxlp", payload.data(), payload.size(), r.Below(8) == 0 ? 1 + int(r.Below(2)) : 0, r);
            }
            break;
        }
        }
    }
    return kind;
}

int main(int argc, char ** argv)
{
    if (argc < 3)
    {
        fprintf(stderr, "usage: harness dump|time|fuzz|one ...\n");
        return 2;
    }
    std::string mode = argv[1];
    if (mode == "one")
    {
        TBytes bytes;
        if (!ReadFileBytes(argv[2], bytes))
            return 2;
        printf("%s\n%s\n", COLUMNS, Dump(bytes.data(), bytes.size()).c_str());
        return 0;
    }
    std::vector<std::string> paths = ReadList(argv[2]);
    if (mode == "dump" && argc >= 4)
    {
        FILE * out = fopen(argv[3], "wb");
        fprintf(out, "file\t%s\n", COLUMNS);
        size_t unread = 0;
        for (const std::string & path : paths)
        {
            TBytes bytes;
            if (!ReadFileBytes(path, bytes))
            {
                ++unread;
                continue;
            }
            // An exact-size block of its own, so that a read past the end
            // is one past an allocation.
            unsigned char * exact = (unsigned char *)malloc(bytes.size() ? bytes.size() : 1);
            memcpy(exact, bytes.data(), bytes.size());
            fprintf(out, "%s\t%s\n", path.c_str(), Dump(exact, bytes.size()).c_str());
            free(exact);
        }
        fclose(out);
        printf("dumped %zu files, %zu unreadable\n", paths.size() - unread, unread);
        return 0;
    }
    std::vector<TBytes> seeds;
    unsigned long long seedBytes = 0;
    for (const std::string & path : paths)
    {
        TBytes bytes;
        if (ReadFileBytes(path, bytes))
        {
            seedBytes += bytes.size();
            seeds.push_back(std::move(bytes));
        }
    }
    if (mode == "time")
    {
        double worst = 0, start = Now();
        size_t worstIndex = 0, worstPeak = 0;
        // Each file's fastest pass: what the reader needs, without what
        // the machine was doing besides.
        std::vector<double> best(seeds.size(), 1e9);
        for (int round = 0; round < 3; ++round)
            for (size_t i = 0; i < seeds.size(); ++i)
            {
                size_t before = g_current;
                g_peak = g_current;
                double t = Now();
                ad::GetJxlQuality(seeds[i].data(), seeds[i].size());
                t = Now() - t;
                worstPeak = std::max(worstPeak, g_peak - before);
                best[i] = std::min(best[i], t);
                if (t > worst)
                {
                    worst = t;
                    worstIndex = i;
                }
            }
        double total = (Now() - start) / 3;
        printf("%zu files, %llu bytes: %.3f ms in all per pass (%.2f us a file), slowest %.3f ms (%s), most memory %zu bytes\n",
            seeds.size(), seedBytes, total * 1000, total * 1e6 / seeds.size(), worst * 1000, paths[worstIndex].c_str(), worstPeak);
        size_t over = 0;
        for (double t : best)
            over += t > 0.05;
        printf("files over 50 ms in their fastest pass: %zu\n", over);
        if (argc >= 4)
        {
            // paths and seeds match only where every file could be read
            FILE * out = fopen(argv[3], "wb");
            fprintf(out, "file\tbytes\tms\n");
            for (size_t i = 0; i < seeds.size() && seeds.size() == paths.size(); ++i)
                fprintf(out, "%s\t%zu\t%.4f\n", paths[i].c_str(), seeds[i].size(), best[i] * 1000);
            fclose(out);
        }
        return 0;
    }
    if (mode == "fuzz" && argc >= 5)
    {
        unsigned long long count = _strtoui64(argv[3], NULL, 10), seed = _strtoui64(argv[4], NULL, 10);
        const char * emitDir = argc >= 7 ? argv[5] : NULL;
        unsigned long long emitEvery = argc >= 7 ? _strtoui64(argv[6], NULL, 10) : 0;
        FILE * emitTsv = NULL;
        if (emitDir)
        {
            emitTsv = fopen((std::string(emitDir) + "\\cpp.tsv").c_str(), "wb");
            fprintf(emitTsv, "file\t%s\n", COLUMNS);
        }
        std::map<std::string, unsigned long long> stops, kinds;
        unsigned long long storages[4] = {}, followed = 0, overSecond = 0, bigInputs = 0;
        std::vector<size_t> entropySeeds;
        for (size_t i = 0; i < seeds.size(); ++i)
        {
            ad::TInfo info;
            ad::Read(seeds[i].data(), seeds[i].size(), info);
            if (info.decoded)
                entropySeeds.push_back(i);
        }
        printf("%zu of the seeds hold entropy-coded data the reader decodes\n", entropySeeds.size());
        double worst = 0, totalTime = 0;
        unsigned long long specials[3] = {};
        unsigned long long worstInput = 0, peakInput = 0, ratioInput = 0;
        size_t worstPeak = 0, worstPeakSize = 0, ratioPeak = 0, ratioSize = 1;
        double start = Now();
        for (unsigned long long i = 0; i < count; ++i)
        {
            TRandom r(seed * 0x100000001B3ull + i);
            TBytes input;
            size_t seedIndex;
            int kind = Mutate(seeds, entropySeeds, r, input, seedIndex);
            ++kinds[KINDS[kind]];
            unsigned char * exact = (unsigned char *)malloc(input.size() ? input.size() : 1);
            memcpy(exact, input.data(), input.size());
            size_t before = g_current;
            g_peak = g_current;
            double t = Now();
            ad::TJxlQuality q = ad::GetJxlQuality(exact, input.size());
            t = Now() - t;
            size_t peak = g_peak - before;
            totalTime += t;
            ++storages[q.storage];
            followed += q.followed;
            if (input.size() > 65536)
                ++bigInputs;
            if (t > worst)
            {
                worst = t;
                worstInput = i;
            }
            if (t > 1.0)
                ++overSecond;
            if (peak > worstPeak)
            {
                worstPeak = peak;
                worstPeakSize = input.size();
                peakInput = i;
            }
            if (double(peak) / double(input.size() + 1) > double(ratioPeak) / double(ratioSize + 1))
            {
                ratioPeak = peak;
                ratioSize = input.size();
                ratioInput = i;
            }
            const char * stopped = NULL;
            bool emit = emitEvery && i % emitEvery == 0;
            std::string line = Dump(exact, input.size(), &stopped);
            ++stops[stopped ? stopped : "(followed)"];
            // Also kept, up to 60 of each: inputs the allowance stopped (w),
            // ones that ended in "error" (e), and slow ones (t).
            char special = 0;
            if (emitDir && stopped && strstr(stopped, "more entropy-coded work") && specials[0]++ < 60)
                special = 'w';
            else if (emitDir && stopped && strcmp(stopped, "error") == 0 && specials[1]++ < 60)
                special = 'e';
            else if (emitDir && t > 0.05 && specials[2]++ < 60)
                special = 't';
            if (emit || special)
            {
                char name[64];
                sprintf_s(name, special ? "%c%09llu.jxl" : "%09llu.jxl", special ? special : i, special ? i : 0);
                if (!special)
                    sprintf_s(name, "%09llu.jxl", i);
                FILE * f = fopen((std::string(emitDir) + "\\" + name).c_str(), "wb");
                fwrite(exact, 1, input.size(), f);
                fclose(f);
                fprintf(emitTsv, "%s\t%s\n", name, line.c_str());
            }
            free(exact);
        }
        if (emitTsv)
            fclose(emitTsv);
        printf("%llu inputs from %zu seeds in %.1f s (%.1f s inside the reader), seed %llu\n", count, seeds.size(), Now() - start, totalTime, seed);
        printf("inputs over 64 KB: %llu\n", bigInputs);
        printf("slowest: %.3f ms (input %llu); over 1 s: %llu\n", worst * 1000, worstInput, overSecond);
        printf("most memory: %zu bytes for an input of %zu (input %llu)\n", worstPeak, worstPeakSize, peakInput);
        printf("most memory against the input's size: %zu bytes for %zu (input %llu)\n", ratioPeak, ratioSize, ratioInput);
        printf("storage: unknown %llu, lossless %llu, lossy %llu, jpeg %llu; followed %llu\n", storages[0], storages[1], storages[2], storages[3], followed);
        printf("mutations:");
        for (auto & k : kinds)
            printf(" %s %llu", k.first.c_str(), k.second);
        printf("\nstops:\n");
        for (auto & s : stops)
            printf("  %8llu  %s\n", s.second, s.first.c_str());
        return 0;
    }
    fprintf(stderr, "bad arguments\n");
    return 2;
}
