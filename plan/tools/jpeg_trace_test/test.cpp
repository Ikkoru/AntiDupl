// Checks the core's adJpegTrace against cases.tsv (make_cases.py): the
// trace must be 0 where no earlier JPEG save happened (a JPEG file's own
// save does not count; it is passed its own table), within 3 of the
// earliest quality otherwise (q90 may read as none, as the study's
// jpeg_history also misses some). jpeg_history's reading is printed beside.
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include "adJpegTrace.h"
#include "adCompression.h"

static std::vector<unsigned char> Read(const std::string & path)
{
	std::ifstream in(path, std::ios::binary);
	return std::vector<unsigned char>((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
}

int main(int argc, char ** argv)
{
	if (argc < 2)
		return 2;
	std::string dir = argv[1];
	std::ifstream cases(dir + "/cases.tsv");
	std::string line;
	int failed = 0, total = 0;
	while (std::getline(cases, line))
	{
		std::istringstream s(line);
		std::string name; size_t w, h; int went, jpeg; double python;
		s >> name >> w >> h >> went >> python >> jpeg;
		std::vector<unsigned char> data = Read(dir + "/" + name + ".gray");
		if (data.size() != w * h)
		{
			printf("%s: size %zu, expected %zu\n", name.c_str(), data.size(), w * h);
			failed++, total++;
			continue;
		}
		ad::TCompression own;
		if (jpeg)
		{
			std::vector<unsigned char> file = Read(dir + "/" + name);
			own = ad::GetCompression(AD_IMAGE_JPEG, file.data(), file.size());
		}
		int q = ad::GetJpegTrace(data.data(), w, h, w, jpeg ? own.table : 0);
		bool ok = went == 0 ? q == 0 : (std::abs(q - went) <= 3 || (went >= 90 && q == 0));
		printf("%-24s earlier q%-3d  core q%-3d  jpeg_history q%-5.1f %s\n", name.c_str(), went, q, python, ok ? "ok" : "FAIL");
		failed += !ok; total++;
	}
	printf("%d of %d failed\n", failed, total);
	return failed ? 1 : 0;
}
