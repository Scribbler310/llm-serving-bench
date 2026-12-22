# llama-server (llama.cpp b13468, HIP/ROCm 10.0, gfx1201 only) for an RX 9070 XT reached
# through WSL2's /dev/dxg bridge. Same llama.cpp release and ROCm version as the native
# Windows benchmarks, so container and native numbers compare like for like.
#
# Build (repo root):  docker build -f deploy/llama-server/Dockerfile -t llama-server-rocm:b13468 .
# Run:                see GUIDE step 3.1 (needs --device /dev/dxg and libdxcore.so from the host)

ARG ROCM_IMAGE=rocm/dev-ubuntu-24.04:10.0.0-full

FROM ${ROCM_IMAGE} AS build
RUN apt-get update \
 && apt-get install -y --no-install-recommends cmake ninja-build \
 && rm -rf /var/lib/apt/lists/*
COPY vendor/llama.cpp-b13468-src.tar.gz /tmp/src.tgz
RUN mkdir /src && tar -xzf /tmp/src.tgz -C /src --strip-components=1
WORKDIR /src
RUN HIPCXX="$(hipconfig -l)/clang" HIP_PATH="$(hipconfig -R)" \
    cmake -S . -B build -G Ninja \
      -DGGML_HIP=ON -DAMDGPU_TARGETS=gfx1201 -DCMAKE_BUILD_TYPE=Release \
      -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
 && cmake --build build --target llama-server llama-bench -j 16

# Collect only what llama-server loads: the ROCm libraries it links against (found with ldd),
# the gfx1201 kernels of rocBLAS and hipBLASLt, and the ROCDXG bridge. The dev image is 29 GB
# unpacked; the result has to be copied into a kind node, so it is kept small.
FROM build AS collect
COPY vendor/rocdxg/rocdxg-roct_1.2.2_amd64.deb /tmp/
RUN dpkg -i /tmp/rocdxg-roct_1.2.2_amd64.deb \
 && mkdir -p /rt/opt/llama /rt/opt/rocm/lib/rocblas/library /rt/opt/rocm/lib/hipblaslt/library \
 && cp -a /src/build/bin/. /rt/opt/llama/ \
 && cd /src/build/bin \
 && for f in $(LD_LIBRARY_PATH=.:/opt/rocm/lib ldd llama-server libggml-hip.so | awk '/=> \/opt\/rocm/ {print $3}' | sort -u); do cp -L "$f" /rt/opt/rocm/lib/; done \
 && cp -rL /opt/rocm/lib/rocblas/library/*gfx1201* /rt/opt/rocm/lib/rocblas/library/ \
 && cp -rL /opt/rocm/lib/hipblaslt/library/*gfx1201* /rt/opt/rocm/lib/hipblaslt/library/ \
 && cp -L /opt/rocm/lib/librocdxg.so.1.2.2 /rt/opt/rocm/lib/ \
 && ln -s librocdxg.so.1.2.2 /rt/opt/rocm/lib/librocdxg.so \
 && ln -s librocdxg.so.1.2.2 /rt/opt/rocm/lib/librocdxg.so.1

FROM ubuntu:24.04 AS runtime
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=collect /rt/ /
ENV LD_LIBRARY_PATH=/opt/llama:/opt/rocm/lib
EXPOSE 8080
ENTRYPOINT ["/opt/llama/llama-server"]
