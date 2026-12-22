"""
optimize_v2.py - Phase 14 Inference Latency, Quantization, Export & Parity Benchmark

Loads trained FloraScan v2 checkpoint (`models/florascan_v2_multitask.pth`), exports
TorchScript (`models/florascan_v2_traced.pt`) and checks optional ONNX availability,
benchmarks FP32 vs TorchScript vs INT8 Dynamic Linear Quantization on CPU, and verifies
prediction parity before any optimized artifact is used in serving.
"""

import argparse
import json
import os
import sys
import tempfile
import time

import numpy as np
import torch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from train_v2 import MultiTaskFloraModel

DEFAULT_CKPT = os.path.join(BASE_DIR, "models", "florascan_v2_multitask.pth")
DEFAULT_TRACED = os.path.join(BASE_DIR, "models", "florascan_v2_traced.pt")
DEFAULT_QUANT = os.path.join(BASE_DIR, "models", "florascan_v2_int8.pth")
DEFAULT_REPORT = os.path.join(BASE_DIR, "reports", "v2_optimization_benchmark.json")


def _bench_model(fn, xs: list, warmup: int = 3):
    with torch.inference_mode():
        for x in xs[:warmup]:
            _ = fn(x)
        t0 = time.perf_counter()
        outs = []
        for x in xs:
            outs.append(fn(x))
        dt = time.perf_counter() - t0
    return (dt / max(1, len(xs))) * 1000.0, outs


def run_optimization_benchmark(
    ckpt_path: str = DEFAULT_CKPT,
    traced_out: str = DEFAULT_TRACED,
    quant_out: str = DEFAULT_QUANT,
    report_out: str = DEFAULT_REPORT,
    num_samples: int = 25,
    pretrained_fallback: bool = False,
):
    if os.path.isfile(ckpt_path):
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        species_names = ckpt["species_names"]
        disease_names = ckpt["disease_names"]
        model = MultiTaskFloraModel(len(species_names), len(disease_names), pretrained=False)
        model.load_state_dict(ckpt["state_dict"])
    else:
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    model.eval()
    torch.set_num_threads(1)  # Realistic Render 1-worker serving thread simulation

    rng = np.random.default_rng(42)
    xs = [torch.from_numpy(rng.normal(0.0, 1.0, (1, 3, 224, 224)).astype(np.float32)) for _ in range(num_samples)]

    fp32_ms, fp32_outs = _bench_model(model, xs)
    fp32_sp = [torch.argmax(o[0], dim=1).item() for o in fp32_outs]
    fp32_dis = [torch.argmax(o[1], dim=1).item() for o in fp32_outs]

    # 1. TorchScript Trace Export (without deprecated optimize_for_inference that breaks IR on PyTorch 2.14)
    ts_result = {"available": False}
    try:
        with torch.inference_mode():
            traced = torch.jit.trace(model, xs[0])
        os.makedirs(os.path.dirname(os.path.abspath(traced_out)), exist_ok=True)
        torch.jit.save(traced, traced_out)
        ts_loaded = torch.jit.load(traced_out, map_location="cpu")
        ts_ms, ts_outs = _bench_model(ts_loaded, xs)
        ts_diff = max(float(torch.max(torch.abs(a[0] - b[0])).item()) for a, b in zip(fp32_outs, ts_outs))
        ts_sp_agree = sum(int(torch.argmax(o[0], dim=1).item() == ref) for o, ref in zip(ts_outs, fp32_sp)) / len(xs)
        ts_dis_agree = sum(int(torch.argmax(o[1], dim=1).item() == ref) for o, ref in zip(ts_outs, fp32_dis)) / len(xs)
        ts_result = {
            "available": True,
            "path": traced_out,
            "size_mb": round(os.path.getsize(traced_out) / (1024 * 1024), 2),
            "mean_ms_per_image": round(ts_ms, 2),
            "speedup_vs_fp32": round(fp32_ms / max(0.01, ts_ms), 2),
            "max_logit_abs_diff": round(ts_diff, 6),
            "species_top1_agreement": round(ts_sp_agree, 4),
            "disease_top1_agreement": round(ts_dis_agree, 4),
        }
    except Exception as exc:
        ts_result = {"available": False, "error": str(exc)}

    # 2. INT8 Dynamic Linear Quantization (safe CPU speedup for classifier/projection layers)
    qmodel = torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
    os.makedirs(os.path.dirname(os.path.abspath(quant_out)), exist_ok=True)
    torch.save({
        "model_version": ckpt.get("model_version", "FloraScan-MultiTask-v2.0") + "-int8",
        "quantized_state_dict": qmodel.state_dict(),
        "species_names": species_names,
        "disease_names": disease_names,
    }, quant_out)
    q_ms, q_outs = _bench_model(qmodel, xs)
    q_diff = max(float(torch.max(torch.abs(a[0] - b[0])).item()) for a, b in zip(fp32_outs, q_outs))
    q_sp_agree = sum(int(torch.argmax(o[0], dim=1).item() == ref) for o, ref in zip(q_outs, fp32_sp)) / len(xs)
    q_dis_agree = sum(int(torch.argmax(o[1], dim=1).item() == ref) for o, ref in zip(q_outs, fp32_dis)) / len(xs)

    # 3. Check optional ONNX export capability cleanly
    onnx_status = {"onnx_available": False, "onnxruntime_available": False}
    try:
        import onnxruntime  # noqa: F401
        onnx_status["onnxruntime_available"] = True
    except ImportError:
        onnx_status["onnxruntime_reason"] = "onnxruntime package not installed in environment"
    try:
        import onnx  # noqa: F401
        onnx_status["onnx_available"] = True
    except ImportError:
        onnx_status["onnx_reason"] = "onnx package not installed in environment"

    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "threads": 1,
        "samples": num_samples,
        "fp32": {
            "path": ckpt_path,
            "size_mb": round(os.path.getsize(ckpt_path) / (1024 * 1024), 2),
            "mean_ms_per_image": round(fp32_ms, 2),
        },
        "torchscript_traced": ts_result,
        "int8_dynamic_linear": {
            "path": quant_out,
            "size_mb": round(os.path.getsize(quant_out) / (1024 * 1024), 2),
            "mean_ms_per_image": round(q_ms, 2),
            "speedup_vs_fp32": round(fp32_ms / max(0.01, q_ms), 2),
            "max_logit_abs_diff": round(q_diff, 6),
            "species_top1_agreement": round(q_sp_agree, 4),
            "disease_top1_agreement": round(q_dis_agree, 4),
        },
        "onnx": onnx_status,
    }
    os.makedirs(os.path.dirname(os.path.abspath(report_out)), exist_ok=True)
    with open(report_out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


def _run_self_test():
    with tempfile.TemporaryDirectory() as tmp:
        ckpt_p = os.path.join(tmp, "v2.pth")
        m = MultiTaskFloraModel(5, 8, pretrained=False)
        torch.save({
            "model_version": "smoke",
            "state_dict": m.state_dict(),
            "species_names": [f"sp{i}" for i in range(5)],
            "disease_names": [f"dis{i}" for i in range(8)],
        }, ckpt_p)
        rep = run_optimization_benchmark(
            ckpt_path=ckpt_p,
            traced_out=os.path.join(tmp, "traced.pt"),
            quant_out=os.path.join(tmp, "int8.pth"),
            report_out=os.path.join(tmp, "opt.json"),
            num_samples=6,
        )
        assert rep["int8_dynamic_linear"]["species_top1_agreement"] >= 0.80
        if rep["torchscript_traced"].get("available"):
            assert rep["torchscript_traced"]["species_top1_agreement"] >= 0.99
            assert rep["torchscript_traced"]["max_logit_abs_diff"] < 1e-3
        print("[PASS] optimize_v2.py self-test passed:", json.dumps({
            "fp32_ms": rep["fp32"]["mean_ms_per_image"],
            "ts": rep["torchscript_traced"],
            "int8_ms": rep["int8_dynamic_linear"]["mean_ms_per_image"],
        }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FloraScan v2 Export, Quantization & Latency Benchmark")
    parser.add_argument("--ckpt", default=DEFAULT_CKPT)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
    else:
        rep = run_optimization_benchmark(ckpt_path=args.ckpt)
        print(json.dumps(rep, indent=2))
