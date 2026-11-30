// Checks adJpegQuality against cases.tsv (made by make_cases.py).
#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include "adJpegQuality.h"

int main(int argc, char ** argv)
{
	std::string dir = argv[1];
	std::ifstream cases(dir + "/cases.tsv");
	std::string line;
	int failed = 0, total = 0;
	while (std::getline(cases, line))
	{
		std::istringstream s(line);
		std::string file; int quality, standard;
		s >> file >> quality >> standard;
		std::ifstream in(dir + "/" + file, std::ios::binary);
		std::vector<unsigned char> data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
		ad::TJpegQuality q = ad::GetJpegQuality(data.data(), data.size());
		bool ok = q.quality == quality && (q.standard ? 1 : 0) == standard;
		printf("%-16s expected q%d %s, got q%d %s  %s\n", file.c_str(), quality, standard ? "std" : "own",
			q.quality, q.standard ? "std" : "own", ok ? "ok" : "FAIL");
		failed += !ok; total++;
	}
	printf("%d of %d failed\n", failed, total);
	return failed ? 1 : 0;
}
