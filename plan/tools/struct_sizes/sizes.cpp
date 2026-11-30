// The sizes of the core's exported structs that the C# side reads in
// arrays or as wholes (struct_sizes.ps1), one "name size" line each.
#include <cstdio>
#include "AntiDupl.h"

int main()
{
	printf("adImageInfoW %zu\n", sizeof(adImageInfoW));
	printf("adResultW %zu\n", sizeof(adResultW));
	printf("adImageExifW %zu\n", sizeof(adExifInfoW));
	printf("adDefectOptions %zu\n", sizeof(adDefectOptions));
	printf("adCompareOptions %zu\n", sizeof(adCompareOptions));
	printf("adAdvancedOptions %zu\n", sizeof(adAdvancedOptions));
	return 0;
}
