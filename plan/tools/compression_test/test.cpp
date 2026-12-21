// Checks the core's adCompression against cases.tsv (make_cases.py): a
// file, the core's image type, and the class, quality and standard flag
// expected, tab-separated, and after them the kind (adCodecKind) and the
// chroma layout where the line gives them. The files lie in the cases' folder, or under a
// second folder given (real files that stay where they are). Prints every
// case, or with a second folder only the failing ones.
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
	const bool elsewhere = argc > 2;
	std::string files = elsewhere ? argv[2] : dir;
	std::ifstream cases(dir + "/cases.tsv");
	std::string line;
	int failed = 0, total = 0;
	while (std::getline(cases, line))
	{
		// A file's name may hold spaces: the tab ends it.
		const size_t tab = line.find('\t');
		if (tab == std::string::npos)
			continue;
		std::string file = line.substr(0, tab);
		std::istringstream s(line.substr(tab + 1));
		int type, cls, quality, standard, kind = -1, chroma = -1;
		s >> type >> cls >> quality >> standard;
		const bool withKind = bool(s >> kind), withChroma = bool(s >> chroma);
		std::ifstream in(files + "/" + file, std::ios::binary);
		std::vector<unsigned char> data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
		ad::TCompression c = ad::GetCompression((adImageType)type, data.data(), data.size());
		bool ok = c.type == cls && c.quality == quality && (c.standard ? 1 : 0) == standard &&
			(!withKind || c.kind == kind) && (!withChroma || c.chroma == chroma);
		if (!ok || !elsewhere)
			printf("%-18s expected class %d q%d %s kind %d chroma %d, got class %d q%d %s kind %d chroma %d  %s\n",
				file.c_str(), cls, quality, standard ? "std" : "own", kind, chroma,
				c.type, c.quality, c.standard ? "std" : "own", c.kind, c.chroma, ok ? "ok" : "FAIL");
		failed += !ok; total++;
	}
	printf("%d of %d failed\n", failed, total);
	return failed ? 1 : 0;
}
