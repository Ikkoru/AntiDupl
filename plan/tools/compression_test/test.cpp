// Checks the core's adCompression against cases.tsv (make_cases.py).
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include "adCompression.h"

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
		std::string file; int type, cls, quality, standard;
		s >> file >> type >> cls >> quality >> standard;
		std::ifstream in(dir + "/" + file, std::ios::binary);
		std::vector<unsigned char> data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
		ad::TCompression c = ad::GetCompression((adImageType)type, data.data(), data.size());
		bool ok = c.type == cls && c.quality == quality && (c.standard ? 1 : 0) == standard;
		printf("%-18s expected class %d q%d %s, got class %d q%d %s  %s\n", file.c_str(), cls, quality,
			standard ? "std" : "own", c.type, c.quality, c.standard ? "std" : "own", ok ? "ok" : "FAIL");
		failed += !ok; total++;
	}
	printf("%d of %d failed\n", failed, total);
	return failed ? 1 : 0;
}
