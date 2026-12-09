# libresdet without its image readers: AntiDupl decodes the pictures and
# passes their luma in. resdet itself builds with a Makefile; this is the
# part of it that builds the library with the bundled KISS FFT (BSD), not
# FFTW, which is GPL.
cmake_minimum_required(VERSION 3.20)
project(resdet C)

add_library(resdet
    lib/analysis.c
    lib/methods.c
    lib/util.c
    lib/transform/kiss_fft.c
    lib/kissfft/kiss_fft.c
    lib/kissfft/kiss_fftr.c)
target_include_directories(resdet PRIVATE include lib lib/kissfft)
target_compile_definitions(resdet PRIVATE RESDET_EXPORT)
if(MSVC)
    # restrict and compound literals.
    target_compile_options(resdet PRIVATE /std:c11)
endif()

install(TARGETS resdet ARCHIVE DESTINATION lib LIBRARY DESTINATION lib RUNTIME DESTINATION bin)
install(FILES include/resdet.h DESTINATION include)
