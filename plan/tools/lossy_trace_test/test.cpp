// Checks the core's adLossyTrace against cases.tsv (make_cases.py): per
// case the first read patch's 68 statistics and the whole picture's two
// scores, for a lossy history and for having been blown up, beside the
// Python detectors'. A case fails when two scores differ by more than
// SCORE_TOLERANCE, when they fall on different sides of one of the limits
// (the trace's two, the one for a picture not blown up), or when the core scores a picture the Python
// detector cannot (or the reverse). Per statistic, the largest difference
// over all cases is printed at the end: where the port's arithmetic left
// the original's; and how long the core's scoring took.
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include "adLossyTrace.h"

namespace ad
{
	void GetLossyStatistics(const unsigned char * data, size_t stride, size_t pixelSize, bool blueFirst, float * out);
}

static const double SCORE_TOLERANCE = 0.05;
static const size_t PATCH = 224, STATISTICS = 68;

template <class T> static std::vector<T> Read(const std::string & path)
{
	std::ifstream in(path, std::ios::binary);
	std::vector<char> bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
	std::vector<T> out(bytes.size() / sizeof(T));
	if (!out.empty())
		memcpy(out.data(), bytes.data(), out.size() * sizeof(T));
	return out;
}

static int Level(double score)
{
	return score > ad::LOSSY_TRACE_SCORE_SURE ? 2 : score > ad::LOSSY_TRACE_SCORE_MIN ? 1 : 0;
}

int main(int argc, char ** argv)
{
	if (argc < 2)
		return 2;
	const bool quiet = argc > 2 && std::string(argv[2]) == "--quiet";
	std::string dir = argv[1];
	std::ifstream cases(dir + "/cases.tsv");
	std::string line;
	int failed = 0, total = 0, levels[3] = { 0, 0, 0 }, moved = 0, original = 0, movedUpscale = 0;
	double worstScore = 0, worstUpscale = 0, seconds = 0, megapixels = 0;
	size_t read = 0;
	std::vector<double> worst(STATISTICS, 0.0);
	while (std::getline(cases, line))
	{
		std::istringstream s(line);
		std::string name; size_t w, h, patches, left, top; double python, pythonUpscale;
		s >> name >> w >> h >> patches >> python >> left >> top >> pythonUpscale;
		std::vector<unsigned char> data = Read<unsigned char>(dir + "/" + name + ".rgb");
		total++;
		if (data.size() != w * h * 3)
		{
			printf("%s: size %zu, expected %zu\n", name.c_str(), data.size(), w * h * 3);
			failed++;
			continue;
		}
		double score = 0;
		const std::chrono::steady_clock::time_point begin = std::chrono::steady_clock::now();
		const bool scored = ad::GetLossyScore(data.data(), w, h, w * 3, 3, false, score);
		seconds += std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
		megapixels += w * h / 1e6;
		read += patches;
		double upscale = 0;
		if (scored != (patches > 0) || ad::GetUpscaleScore(data.data(), w, h, w * 3, 3, false, upscale) != scored)
		{
			printf("%-22s %s by the core, %zu patches in Python FAIL\n", name.c_str(), scored ? "scored" : "not scored", patches);
			failed++;
			continue;
		}
		if (!scored)
		{
			const int trace = ad::GetLossyTrace(data.data(), w, h, w * 3, 3, false);
			if (!quiet || trace)
				printf("%-22s %zux%zu: no patch, trace %d %s\n", name.c_str(), w, h, trace, trace ? "FAIL" : "ok");
			failed += trace != 0;
			continue;
		}
		std::vector<float> want = Read<float>(dir + "/" + name + ".statistics");
		float got[STATISTICS];
		ad::GetLossyStatistics(data.data() + (top * w + left) * 3, w * 3, 3, false, got);
		double off = 0; size_t at = 0;
		for (size_t i = 0; i < STATISTICS && i < want.size(); ++i)
		{
			const double d = fabs(double(got[i]) - want[i]);
			if (d > worst[i])
				worst[i] = d;
			if (d > off)
				off = d, at = i;
		}
		const double diff = fabs(score - python);
		if (diff > worstScore)
			worstScore = diff;
		const double diffUpscale = fabs(upscale - pythonUpscale);
		if (diffUpscale > worstUpscale)
			worstUpscale = diffUpscale;
		const bool isOriginal = upscale <= ad::UPSCALE_SCORE_ORIGINAL, sameSide = isOriginal == (pythonUpscale <= ad::UPSCALE_SCORE_ORIGINAL);
		original += isOriginal;
		movedUpscale += !sameSide;
		const bool ok = want.size() == STATISTICS && diff <= SCORE_TOLERANCE && Level(score) == Level(python) &&
			diffUpscale <= SCORE_TOLERANCE && sameSide;
		moved += Level(score) != Level(python);
		levels[Level(score)]++;
		const int trace = ad::GetLossyTrace(data.data(), w, h, w * 3, 3, false);
		const bool traceOk = (trace > 0) == (Level(score) > 0) && (trace == 0 || abs(trace - int(floor(score * 100 + 0.5))) == 0);
		if (!quiet || !ok || !traceOk)
			printf("%-22s core %8.4f  python %8.4f  upscale %8.4f  python %8.4f  trace %4d  statistic %2zu off by %.2g %s\n", name.c_str(), score, python, upscale, pythonUpscale,
				trace, at, off, ok && traceOk ? "ok" : "FAIL");
		failed += !(ok && traceOk);
	}
	printf("largest difference per statistic:");
	for (size_t i = 0; i < STATISTICS; ++i)
		printf("%s%zu:%.1e", i % 8 ? "  " : "\n  ", i, worst[i]);
	printf("\nlargest score difference %.4f; no trace %d, a guess %d, sure %d; on another side of a limit than Python %d\n",
		worstScore, levels[0], levels[1], levels[2], moved);
	printf("as an upscale: largest score difference %.4f; not blown up %d; on another side of the limit than Python %d\n",
		worstUpscale, original, movedUpscale);
	printf("the core's scoring: %.1f s for %d pictures (%.0f megapixels, %zu patches read)\n", seconds, total, megapixels, read);
	printf("%d of %d failed\n", failed, total);
	return failed ? 1 : 0;
}
