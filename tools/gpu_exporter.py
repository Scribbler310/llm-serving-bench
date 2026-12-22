"""Prometheus exporter for the GPU, from Windows performance counters.

Why this exists: under WSL2 the GPU is reached through /dev/dxg, so rocm-smi and AMD's device
metrics exporter (which need /dev/kfd) cannot see it. Windows still accounts for every GPU
workload, including the ones coming from WSL2 and Docker Desktop, in its PDH counters.
ROCm/HIP work shows on the `Compute 0` engine, not `3D` (GUIDE 4.1).

Exports, per adapter (label `luid`):
  gpu_engine_utilization_percent{engtype}  sum over processes, capped at 100 (3D, Compute_*, Copy, ...)
  gpu_dedicated_memory_bytes               dedicated (VRAM) usage
  gpu_shared_memory_bytes                  shared (system RAM) usage

Usage (repo root, Windows):  .venv-exporter/Scripts/python.exe tools/gpu_exporter.py [--port 9835]
Binds to 127.0.0.1 only; pods reach it as host.docker.internal:9835 (Docker Desktop forwards it).
"""

from __future__ import annotations

import argparse
import re
import time
from collections import defaultdict

import win32pdh
from prometheus_client import REGISTRY, start_http_server
from prometheus_client.core import GaugeMetricFamily

ENGINE = r"\GPU Engine(*)\Utilization Percentage"
DEDICATED = r"\GPU Adapter Memory(*)\Dedicated Usage"
SHARED = r"\GPU Adapter Memory(*)\Shared Usage"

ENGINE_RE = re.compile(r"luid_(0x[0-9a-f]+_0x[0-9a-f]+)_phys_\d+_eng_\d+_engtype_(.+)$", re.I)
ADAPTER_RE = re.compile(r"luid_(0x[0-9a-f]+_0x[0-9a-f]+)_phys_\d+$", re.I)


class GpuCollector:
    """Reads the counters on every scrape. PDH rates need two samples, so a query is kept open."""

    def __init__(self) -> None:
        self.query = win32pdh.OpenQuery()
        self.counters = {name: win32pdh.AddEnglishCounter(self.query, path) for name, path in
                         (("engine", ENGINE), ("dedicated", DEDICATED), ("shared", SHARED))}
        win32pdh.CollectQueryData(self.query)
        time.sleep(1)

    def _array(self, name: str) -> dict[str, float]:
        try:
            return win32pdh.GetFormattedCounterArray(self.counters[name], win32pdh.PDH_FMT_DOUBLE)
        except win32pdh.error:
            return {}  # instances come and go with processes; an empty sample is fine

    def collect(self):
        win32pdh.CollectQueryData(self.query)
        util = GaugeMetricFamily("gpu_engine_utilization_percent", "GPU engine utilization, summed over processes",
                                 labels=["luid", "engtype"])
        sums: dict[tuple[str, str], float] = defaultdict(float)
        for inst, v in self._array("engine").items():
            m = ENGINE_RE.search(inst)
            if m:
                sums[(m.group(1).lower(), m.group(2))] += v
        for (luid, eng), v in sums.items():
            util.add_metric([luid, eng], min(v, 100.0))
        yield util
        for name, metric, help_ in (("dedicated", "gpu_dedicated_memory_bytes", "Dedicated GPU memory in use"),
                                    ("shared", "gpu_shared_memory_bytes", "Shared GPU memory in use")):
            g = GaugeMetricFamily(metric, help_, labels=["luid"])
            for inst, v in self._array(name).items():
                m = ADAPTER_RE.search(inst)
                if m:
                    g.add_metric([m.group(1).lower()], v)
            yield g


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=9835)
    a = ap.parse_args()
    REGISTRY.register(GpuCollector())
    start_http_server(a.port, addr="127.0.0.1")
    print(f"GPU exporter on http://127.0.0.1:{a.port}/metrics")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
