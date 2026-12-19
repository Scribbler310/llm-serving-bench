# Backend comparison: llama.cpp Vulkan vs ROCm (2026-12-18)

Model: Qwen3-4B-Instruct-2507. llama.cpp build b13468 (commit 87a9305f0), official Windows zips.
Flags (identical for both): `-ngl 99 -fa 1 -p 512 -n 128 -r 5`, device `Vulkan0` or `ROCm0` (RX 9070 XT).
Driver: Adrenalin 26.11.2. ROCm libraries: AMD wheels 10.0.0 (`rocm[libraries]` + `rocm-sdk-device-gfx1201`).
Raw output: the JSON files in this folder. Values are mean +/- standard deviation over 5 runs.

| Quant | File GB | Backend | Prompt pp512 (tok/s) | Generation tg128 (tok/s) |
|---|---|---|---|---|
| BF16 | 8.05 | Vulkan | 7,085 +/- 70 | **73.6** +/- 0.0 |
| BF16 | 8.05 | ROCm | **10,086** +/- 234 | 66.7 +/- 0.1 |
| Q4_K_M | 2.50 | Vulkan | **8,150** +/- 156 | **197.6** +/- 0.2 |
| Q4_K_M | 2.50 | ROCm | 7,561 +/- 80 | 167.8 +/- 0.3 |

- **Generation:** Vulkan is 10% faster at BF16 and 18% faster at Q4_K_M.
- **Prompt processing:** ROCm is 42% faster at BF16 (it uses AMD's tuned hipBLASLt/rocBLAS matrix kernels). Vulkan is 8% faster at Q4_K_M.
- **Sanity check against memory bandwidth:** generating one token reads every weight once. The RX 9070 XT's rated bandwidth is about 644 GB/s. BF16 on Vulkan reads 8.05 GB x 73.6 tok/s = about 592 GB/s (92% of peak). Q4_K_M reads 2.50 GB x 197.6 = about 494 GB/s (77%). Generation here is bandwidth-bound, as expected.
