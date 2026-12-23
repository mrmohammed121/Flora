"""Builds a 256px-cached v1.3 dataset archive for faster/reliable Colab upload."""
import hashlib
import io
import json
import os
import zipfile
from PIL import Image, ImageOps

BASE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(BASE, "reports", "incremental_v13_splits.jsonl")
MAPPING = os.path.join(BASE, "leafvision_class_mapping_v13.json")
CACHE = os.path.join(BASE, ".cache_256px")
OUT_ZIP = os.path.join(BASE, "florascan_v13_cached256_dataset.zip")
OUT_MANIFEST = os.path.join(BASE, "reports", "incremental_v13_splits_cached256.jsonl")


def resolve_path(r):
    p = r.get("path")
    if p and os.path.isfile(p):
        return p
    rp = r.get("rel_path")
    if rp:
        cand = os.path.join(BASE, "raw_datasets", "_phaseN_staged", rp)
        if os.path.isfile(cand):
            return cand
    return ""


def main():
    rows = [json.loads(l) for l in open(MANIFEST, encoding="utf-8") if l.strip()]
    os.makedirs(CACHE, exist_ok=True)
    out_rows = []
    written = set()
    missing = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for i, r in enumerate(rows):
            sha = r.get("sha256") or hashlib.sha256(f"{r.get('path')}-{i}".encode()).hexdigest()
            cache_p = os.path.join(CACHE, f"{sha}.jpg")
            if not os.path.isfile(cache_p):
                src = resolve_path(r)
                if not src:
                    missing += 1
                    continue
                try:
                    with Image.open(src) as im:
                        rgb = ImageOps.exif_transpose(im).convert("RGB")
                    rgb.thumbnail((256, 256), Image.LANCZOS)
                    rgb.save(cache_p, format="JPEG", quality=88)
                except Exception as exc:
                    print("skip", src, exc, flush=True)
                    missing += 1
                    continue
            arc = f"images/{sha}.jpg"
            if arc not in written:
                zf.write(cache_p, arcname=arc)
                written.add(arc)
            nr = dict(r)
            nr["rel_path"] = arc
            nr["sha256"] = sha
            out_rows.append(nr)
            if (i + 1) % 2000 == 0:
                print(f"cached {i+1}/{len(rows)} zip_mb={os.path.getsize(OUT_ZIP)/1e6:.1f}", flush=True)
        zf.write(MAPPING, arcname="leafvision_class_mapping_v13.json")
        manifest_text = "\n".join(json.dumps(r, ensure_ascii=False) for r in out_rows) + "\n"
        zf.writestr("incremental_v13_splits.jsonl", manifest_text)
    with open(OUT_MANIFEST, "w", encoding="utf-8") as f:
        f.write(manifest_text)
    print(json.dumps({"rows": len(out_rows), "missing": missing, "unique_images": len(written), "zip_mb": round(os.path.getsize(OUT_ZIP)/1e6, 1)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
