"""benchmark_phase6_memory.py - Measures Flask backend memory, CPU latency, and concurrency."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_JSON = os.path.join(BASE_DIR, "reports", "phase6_memory_benchmark.json")
PORT = int(os.environ.get("BENCH_PORT", "5099"))
SAMPLE = os.path.join(BASE_DIR, "prepared_species_pilot", "test", "Mango", "087aebbe4345_inat_209419829_0.jpg")


class PMC(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def proc_mem(pid: int) -> dict:
    h = ctypes.windll.kernel32.OpenProcess(0x0400 | 0x0010, False, pid)
    if not h:
        return {}
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
    ctypes.windll.kernel32.CloseHandle(h)
    return {
        "working_set_mb": round(pmc.WorkingSetSize / 1e6, 1),
        "peak_working_set_mb": round(pmc.PeakWorkingSetSize / 1e6, 1),
        "pagefile_mb": round(pmc.PagefileUsage / 1e6, 1),
        "peak_pagefile_mb": round(pmc.PeakPagefileUsage / 1e6, 1),
    }


def wait_ready(base: str, timeout: float = 120.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = requests.get(base + "/health?quick=1", timeout=5)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("Server did not become ready in time")


def post_predict(base: str, timeout: float = 120.0):
    with open(SAMPLE, "rb") as f:
        data = f.read()
    t0 = time.perf_counter()
    r = requests.post(base + "/predict", files={"file": ("sample.jpg", data, "image/jpeg")}, timeout=timeout)
    return r.status_code, (time.perf_counter() - t0) * 1000.0, r.json() if r.headers.get("content-type", "").startswith("application/json") else {}


def run_benchmark(label: str, extra_env: dict) -> dict:
    env = os.environ.copy()
    env.update({
        "PORT": str(PORT),
        "FLORASCAN_PREWARM": "0",
        "GEMINI_API_KEY": "",
        "FLORASCAN_ENABLE_ALT_BACKBONE": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    env.update(extra_env)
    log_path = os.path.join(BASE_DIR, "reports", f"phase6_server_{label}.log")
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=BASE_DIR, env=env, stdout=log_f, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{PORT}"
    try:
        wait_ready(base)
        # Trigger lazy model load (FLORASCAN_PREWARM=0 keeps startup light)
        first_code, first_ms, _ = post_predict(base)
        health = requests.get(base + "/health", timeout=60).json()
        mem_after_load = proc_mem(proc.pid)
        statuses = []
        lat = []
        for i in range(12):
            code, ms, body = post_predict(base)
            statuses.append(code)
            if i >= 2:
                lat.append(ms)
        mem_after_seq = proc_mem(proc.pid)

        conc_lat = []
        conc_codes = []
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(post_predict, base) for _ in range(12)]
            for fut in futs:
                code, ms, _ = fut.result()
                conc_codes.append(code)
                conc_lat.append(ms)
        mem_after_conc = proc_mem(proc.pid)
        lat_sorted = sorted(lat)
        conc_sorted = sorted(conc_lat)
        return {
            "label": label,
            "env": extra_env,
            "health_model_version": health.get("model_version"),
            "active_models": health.get("active_models"),
            "supported_species_count": health.get("supported_species_count"),
            "supported_disease_classes_count": health.get("supported_disease_classes_count"),
            "mem_after_load": mem_after_load,
            "mem_after_sequential": mem_after_seq,
            "mem_after_concurrent": mem_after_conc,
            "sequential_statuses": statuses,
            "sequential_latency_ms": {
                "mean": round(sum(lat) / max(1, len(lat)), 1),
                "median": round(lat_sorted[len(lat_sorted) // 2], 1) if lat_sorted else None,
                "p95": round(lat_sorted[min(len(lat_sorted) - 1, int(len(lat_sorted) * 0.95))], 1) if lat_sorted else None,
            },
            "concurrent_4x3_statuses": conc_codes,
            "concurrent_4x3_latency_ms": {
                "mean": round(sum(conc_lat) / max(1, len(conc_lat)), 1),
                "median": round(conc_sorted[len(conc_sorted) // 2], 1) if conc_sorted else None,
                "max": round(max(conc_lat), 1) if conc_lat else None,
            },
            "server_log": log_path,
        }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        log_f.close()


def main():
    modes = [
        ("threaded_optimized", {}),
        ("single_thread_optimized", {"FLASK_THREADED": "0"}),
    ]
    results = {}
    for label, env in modes:
        print("Running benchmark:", label, flush=True)
        results[label] = run_benchmark(label, env)
        print(json.dumps({k: results[label][k] for k in ("label", "health_model_version", "active_models", "mem_after_load", "mem_after_sequential", "mem_after_concurrent", "sequential_latency_ms", "concurrent_4x3_latency_ms")}, indent=2), flush=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print("Saved:", OUT_JSON, flush=True)


if __name__ == "__main__":
    main()
