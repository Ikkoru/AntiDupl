vcpkg_from_github(
    OUT_SOURCE_PATH SOURCE_PATH
    REPO 0x09/resdet
    REF "${VERSION}"
    SHA512 9683bc7736852bda5a34651047478f4baa610cb6e23f4cb6e583c6c49393a87500af8f16682350fb76724c605d73d2061e2f98e1d6fdbc1d0209a0920706ebce
    HEAD_REF master
)

file(COPY "${CMAKE_CURRENT_LIST_DIR}/CMakeLists.txt" DESTINATION "${SOURCE_PATH}")

# resdet.h marks its functions dllexport or dllimport on Windows; a static
# library must be neither, or every caller looks for __imp_ symbols.
if(VCPKG_LIBRARY_LINKAGE STREQUAL "static")
    vcpkg_replace_string("${SOURCE_PATH}/include/resdet.h" "__declspec(dllexport)" "")
    vcpkg_replace_string("${SOURCE_PATH}/include/resdet.h" "__declspec(dllimport)" "")
endif()

# "typedef const struct RDMethod {...} RDMethod;" is valid C, but C++ takes
# the typedef for a second RDMethod with other qualifiers (C2373). Only the
# tag is renamed; the type keeps its name.
vcpkg_replace_string("${SOURCE_PATH}/include/resdet.h" "typedef const struct RDMethod {" "typedef const struct RDMethodTag {")

vcpkg_cmake_configure(SOURCE_PATH "${SOURCE_PATH}")
vcpkg_cmake_install()
vcpkg_copy_pdbs()

file(REMOVE_RECURSE "${CURRENT_PACKAGES_DIR}/debug/include")

vcpkg_install_copyright(FILE_LIST
    "${SOURCE_PATH}/COPYING"
    "${SOURCE_PATH}/COPYING.LGPL.txt"
    "${SOURCE_PATH}/lib/kissfft/COPYING")
