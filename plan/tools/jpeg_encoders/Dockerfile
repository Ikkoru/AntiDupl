# JPEG encoders that are not libjpeg-turbo's cjpeg, built from their
# sources, beside the release's packaged cjpeg and guetzli.
FROM alpine:edge
RUN apk add --no-cache build-base cmake ninja nasm git libpng-dev zlib-dev netpbm libjpeg-turbo-utils guetzli linux-headers
RUN git clone --depth 1 --branch v4.1.5 https://github.com/mozilla/mozjpeg /b/mozjpeg \
 && cmake -G Ninja -S /b/mozjpeg -B /b/mozjpeg/o -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/mozjpeg -DENABLE_SHARED=0 -DPNG_SUPPORTED=0 -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
 && cmake --build /b/mozjpeg/o && cmake --install /b/mozjpeg/o
RUN git clone --depth 1 --recurse-submodules --shallow-submodules https://github.com/google/jpegli /b/jpegli \
 && cmake -G Ninja -S /b/jpegli -B /b/jpegli/o -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DJPEGXL_ENABLE_BENCHMARK=OFF -DJPEGXL_ENABLE_DOXYGEN=OFF -DJPEGXL_ENABLE_MANPAGES=OFF -DJPEGXL_ENABLE_JNI=OFF -DJPEGXL_ENABLE_SJPEG=OFF -DJPEGXL_ENABLE_OPENEXR=OFF -DJPEGXL_STATIC=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
 && cmake --build /b/jpegli/o --target cjpegli && install -D /b/jpegli/o/tools/cjpegli /opt/jpegli/cjpegli \
 && git -C /b/jpegli rev-parse --short HEAD > /opt/jpegli/version
