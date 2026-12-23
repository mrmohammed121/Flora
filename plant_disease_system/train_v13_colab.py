"""
train_v13_colab.py - FloraScan AI Phase N v1.3 incremental training (Colab T4)

Warm-starts from the frozen v1.2 Mango checkpoint and extends:
  - species head 38 -> 41 (adds Coconut, Guava, Papaya)
  - disease head 98 -> 127 (adds Mango Gall Midge / Cutting Weevil pests + Neem/Guava/Banana/Papaya/Coconut classes)
All v1.2 rows/classes/indices are preserved; the v1.2 checkpoint is never modified.
"""
import collections
import copy
import json
import math
import os
import time
import zipfile

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageOps
from sklearn.metrics import precision_recall_fscore_support
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import models, transforms

SMOKE = os.getenv("V13_SMOKE", "0") == "1"
WORK_DIR = os.getenv("V13_WORK_DIR", "/content/florascan_v13_work")
DATA_DIR = os.getenv("V13_DATA_DIR", "/content/florascan_v13_inc")
INC_ZIP = os.getenv("V13_ZIP", "/content/florascan_v13_incremental_dataset.zip")
BASE_CKPT = os.getenv("V13_BASE_CKPT", "/content/alt_backbone_efficientnet_b0_v12_mango.pth")
os.makedirs(WORK_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
assert device.type == "cuda", "Enable a free T4 GPU runtime"
print("Active GPU:", torch.cuda.get_device_name(0), "| SMOKE:", SMOKE, flush=True)

# Extract dataset once
manifest_marker = os.path.join(DATA_DIR, "incremental_v13_splits.jsonl")
if not os.path.isfile(manifest_marker):
    print("Extracting:", INC_ZIP, flush=True)
    with zipfile.ZipFile(INC_ZIP, "r") as zf:
        zf.extractall(DATA_DIR)
print("Data dir ready:", DATA_DIR, flush=True)

INC_MANIFEST = manifest_marker
INC_MAPPING = os.path.join(DATA_DIR, "leafvision_class_mapping_v13.json")
mapping = json.load(open(INC_MAPPING, "r", encoding="utf-8"))
species_names = mapping["species_names"]
disease_names = mapping["disease_names"]
health_labels = mapping.get("health_labels", ["background", "diseased", "healthy"])
sp_to_i = {s: i for i, s in enumerate(species_names)}
dis_to_i = {d: i for i, d in enumerate(disease_names)}
h_to_i = {h: i for i, h in enumerate(health_labels)}

splits = {"train": [], "validation": [], "test": []}
seen_sha = {}
missing = leaks = 0
for line in open(INC_MANIFEST, "r", encoding="utf-8"):
    if not line.strip():
        continue
    r = json.loads(line)
    p = os.path.join(DATA_DIR, r.get("rel_path", ""))
    if not os.path.isfile(p):
        missing += 1
        continue
    sha = r.get("sha256")
    if sha in seen_sha and seen_sha[sha] != r["split"]:
        leaks += 1
        continue
    seen_sha[sha] = r["split"]
    r["resolved_path"] = p
    if r["species"] not in sp_to_i:
        continue
    splits[r["split"]].append(r)

assert missing == 0 and leaks == 0, f"Integrity failure: missing={missing}, leaks={leaks}"
print("Verified splits:", {k: len(v) for k, v in splits.items()}, "| species:", len(species_names), "| diseases:", len(disease_names), flush=True)


class MultiHeadAgronomyNet(nn.Module):
    def __init__(self, n_sp, n_dis, n_h=3, dropout=0.25):
        super().__init__()
        self.arch = "efficientnet_b0"
        net = models.efficientnet_b0(weights=None)
        self.embed_dim = net.classifier[1].in_features
        net.classifier = nn.Identity()
        self.backbone = net
        self.proj = nn.Sequential(nn.Linear(self.embed_dim, 512), nn.LayerNorm(512), nn.GELU(), nn.Dropout(p=dropout))
        self.species_head = nn.Linear(512, n_sp)
        self.disease_head = nn.Linear(512, n_dis)
        self.health_head = nn.Linear(512, n_h)

    def forward(self, x):
        emb = self.proj(self.backbone(x))
        return self.species_head(emb), self.disease_head(emb), self.health_head(emb), emb


base_ckpt = torch.load(BASE_CKPT, map_location="cpu", weights_only=True)
old_sp_names = list(base_ckpt["species_names"])
old_dis_names = list(base_ckpt["disease_names"])
assert old_sp_names == species_names[: len(old_sp_names)], "Existing species order must stay identical"
assert old_dis_names == disease_names[: len(old_dis_names)], "Existing disease indices must stay identical"
old_sp_n, old_dis_n = len(old_sp_names), len(old_dis_names)
print(f"Base v1.2: {old_sp_n} species / {old_dis_n} diseases -> v1.3: {len(species_names)} / {len(disease_names)}", flush=True)

model = MultiHeadAgronomyNet(len(species_names), len(disease_names), len(health_labels)).to(device)
model_sd = model.state_dict()
for k, v in base_ckpt["model_state_dict"].items():
    if k.startswith("species_head.") and k.endswith("weight"):
        model_sd[k][:old_sp_n].copy_(v)
    elif k.startswith("species_head.") and k.endswith("bias"):
        model_sd[k][:old_sp_n].copy_(v)
    elif k.startswith("disease_head.") and k.endswith("weight"):
        model_sd[k][:old_dis_n].copy_(v)
    elif k.startswith("disease_head.") and k.endswith("bias"):
        model_sd[k][:old_dis_n].copy_(v)
    else:
        model_sd[k].copy_(v)
model.load_state_dict(model_sd)
print("Warm-started from v1.2; old heads preserved, new rows initialized.", flush=True)

IMAGENET_MEAN, IMAGENET_STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
train_tf = transforms.Compose([
    transforms.RandomResizedCrop(224, scale=(0.65, 1.0), interpolation=transforms.InterpolationMode.BICUBIC),
    transforms.RandomHorizontalFlip(0.5),
    transforms.RandomVerticalFlip(0.25),
    transforms.RandomRotation(20),
    transforms.ColorJitter(0.14, 0.14, 0.12),
    transforms.ToTensor(),
    transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
])
eval_tf = transforms.Compose([
    transforms.Resize(256, interpolation=transforms.InterpolationMode.BICUBIC),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
])


class IncDS(Dataset):
    def __init__(self, rows, tf):
        self.rows, self.tf = rows, tf

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, idx):
        r = self.rows[idx]
        with Image.open(r["resolved_path"]) as im:
            x = self.tf(ImageOps.exif_transpose(im).convert("RGB"))
        d_key = f"{r['species']} | {r['disease']}"
        dis_y = dis_to_i[d_key] if (r.get("has_disease_label") and d_key in dis_to_i) else -100
        return x, sp_to_i[r["species"]], dis_y, h_to_i.get(r.get("health_status"), -100)


sp_cnt = collections.Counter(r["species"] for r in splits["train"])
dis_cnt = collections.Counter(f"{r['species']} | {r['disease']}" for r in splits["train"] if r.get("has_disease_label"))
h_cnt = collections.Counter(r.get("health_status") for r in splits["train"] if r.get("health_status") in h_to_i)

sw = [1.0 / math.sqrt(max(1, sp_cnt[r["species"]])) for r in splits["train"]]
tr_loader = DataLoader(IncDS(splits["train"], train_tf), batch_size=64, sampler=WeightedRandomSampler(sw, len(sw), True), num_workers=2, pin_memory=True)
va_loader = DataLoader(IncDS(splits["validation"], eval_tf), batch_size=64, shuffle=False, num_workers=2, pin_memory=True)
te_loader = DataLoader(IncDS(splits["test"], eval_tf), batch_size=64, shuffle=False, num_workers=2, pin_memory=True)


def sqrt_w(cnt, names):
    w = np.array([1.0 / math.sqrt(max(1, cnt.get(n, 1))) for n in names], dtype=np.float32)
    return torch.tensor(np.clip(w / np.mean(w), 0.35, 4.5), dtype=torch.float32, device=device)


ce_sp = nn.CrossEntropyLoss(weight=sqrt_w(sp_cnt, species_names), label_smoothing=0.05)
ce_dis = nn.CrossEntropyLoss(weight=sqrt_w(dis_cnt, disease_names), ignore_index=-100, label_smoothing=0.05)
ce_h = nn.CrossEntropyLoss(weight=sqrt_w(h_cnt, health_labels), ignore_index=-100)

opt = torch.optim.AdamW([
    {"params": model.backbone.parameters(), "lr": 5e-5},
    {"params": list(model.proj.parameters()) + list(model.species_head.parameters()) + list(model.health_head.parameters()), "lr": 2e-4},
    {"params": model.disease_head.parameters(), "lr": 3e-4},
], weight_decay=2e-4)
TOTAL_EPOCHS, PATIENCE = 16, 5
sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=TOTAL_EPOCHS, eta_min=1e-6)
scaler = torch.amp.GradScaler("cuda")

resume_p = os.path.join(WORK_DIR, "resume_v13.pth")
best_p = os.path.join(WORK_DIR, "best_v13_raw.pth")
start_ep, best_vl, no_imp, history = 1, float("inf"), 0, []
if os.path.isfile(resume_p) and not SMOKE:
    st = torch.load(resume_p, map_location=device, weights_only=False)
    model.load_state_dict(st["model"])
    opt.load_state_dict(st["opt"])
    sched.load_state_dict(st["sched"])
    start_ep, best_vl, no_imp, history = st["ep"] + 1, st["best_vl"], st["no_imp"], st["history"]
    print(f"Resumed from epoch {st['ep']}", flush=True)

if SMOKE:
    print("SMOKE: running 2 train batches + 1 validation batch", flush=True)
    model.train()
    for bi, (bx, bsp, bdis, bh) in enumerate(tr_loader):
        bx, bsp, bdis, bh = bx.to(device), bsp.to(device), bdis.to(device), bh.to(device)
        opt.zero_grad()
        with torch.amp.autocast("cuda"):
            sl, dl, hl, _ = model(bx)
            loss = ce_sp(sl, bsp) + 0.9 * ce_dis(dl, bdis) + 0.35 * ce_h(hl, bh)
        scaler.scale(loss).backward()
        scaler.step(opt)
        scaler.update()
        print("smoke batch", bi, "loss", round(float(loss.item()), 4), flush=True)
        if bi >= 1:
            break
    model.eval()
    with torch.inference_mode():
        bx, bsp, bdis, bh = next(iter(va_loader))
        with torch.amp.autocast("cuda"):
            sl, dl, hl, _ = model(bx.to(device), )
        print("smoke val species acc:", float((sl.argmax(1).cpu() == bsp).float().mean()), flush=True)
    print("SMOKE OK", flush=True)
    raise SystemExit(0)

for ep in range(start_ep, TOTAL_EPOCHS + 1):
    t0 = time.time()
    model.train()
    tl = nt = 0.0
    for bx, bsp, bdis, bh in tr_loader:
        bx, bsp, bdis, bh = bx.to(device, non_blocking=True), bsp.to(device), bdis.to(device), bh.to(device)
        opt.zero_grad()
        with torch.amp.autocast("cuda"):
            sl, dl, hl, _ = model(bx)
            loss = ce_sp(sl, bsp) + 0.9 * ce_dis(dl, bdis) + 0.35 * ce_h(hl, bh)
        scaler.scale(loss).backward()
        scaler.step(opt)
        scaler.update()
        tl += loss.item() * bx.size(0)
        nt += bx.size(0)
    sched.step()
    model.eval()
    vl = nv = 0.0
    vsp_ok = vdis_ok = vdis_n = 0
    with torch.inference_mode():
        for bx, bsp, bdis, bh in va_loader:
            bx, bsp, bdis, bh = bx.to(device, non_blocking=True), bsp.to(device), bdis.to(device), bh.to(device)
            with torch.amp.autocast("cuda"):
                sl, dl, hl, _ = model(bx)
                loss = ce_sp(sl, bsp) + 0.9 * ce_dis(dl, bdis) + 0.35 * ce_h(hl, bh)
            vl += loss.item() * bx.size(0)
            nv += bx.size(0)
            vsp_ok += (sl.argmax(1) == bsp).sum().item()
            dm = bdis != -100
            if dm.any():
                vdis_ok += (dl.argmax(1)[dm] == bdis[dm]).sum().item()
                vdis_n += int(dm.sum().item())
    tl /= max(1, nt)
    vl /= max(1, nv)
    vac = vsp_ok / max(1, nv)
    dac = vdis_ok / max(1, vdis_n)
    history.append({"epoch": ep, "tr_loss": round(tl, 4), "va_loss": round(vl, 4), "va_sp_acc": round(vac, 4), "va_dis_acc": round(dac, 4)})
    print(f"Epoch {ep:02d}/{TOTAL_EPOCHS} | tr_loss={tl:.4f} | va_loss={vl:.4f} | va_sp_acc={vac*100:.2f}% | va_dis_acc={dac*100:.2f}% | {time.time()-t0:.0f}s", flush=True)
    if vl < best_vl - 1e-4:
        best_vl, no_imp = vl, 0
        torch.save({"model_state": {k: v.cpu() for k, v in model.state_dict().items()}, "va_loss": vl, "ep": ep}, best_p)
    else:
        no_imp += 1
    torch.save({"ep": ep, "model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "best_vl": best_vl, "no_imp": no_imp, "history": history}, resume_p)
    if ep >= 6 and no_imp >= PATIENCE:
        print(f"Early stopping at epoch {ep}", flush=True)
        break

best_raw = torch.load(best_p, map_location=device, weights_only=True)
model.load_state_dict({k: v.to(device) for k, v in best_raw["model_state"].items()})
print("Best epoch:", best_raw["ep"], "va_loss:", round(float(best_raw["va_loss"]), 4), flush=True)


@torch.no_grad()
def run_eval(net, loader):
    net.eval()
    sl_a, dl_a, hl_a, sy_a, dy_a, hy_a, emb_a = [], [], [], [], [], [], []
    for bx, bsp, bdis, bh in loader:
        sl, dl, hl, emb = net(bx.to(device, non_blocking=True))
        sl_a.append(sl.cpu())
        dl_a.append(dl.cpu())
        hl_a.append(hl.cpu())
        sy_a.append(bsp)
        dy_a.append(bdis)
        hy_a.append(bh)
        emb_a.append(emb.cpu())
    return torch.cat(sl_a), torch.cat(dl_a), torch.cat(hl_a), torch.cat(sy_a), torch.cat(dy_a), torch.cat(hy_a), torch.cat(emb_a)


va_sl, va_dl, _, va_sy, va_dy, _, va_emb = run_eval(model, va_loader)
te_sl, te_dl, te_hl, te_sy, te_dy, te_hy, _ = run_eval(model, te_loader)
tr_eval = DataLoader(IncDS(splits["train"], eval_tf), batch_size=64, shuffle=False, num_workers=2)
_, _, _, tr_sy, _, _, tr_emb = run_eval(model, tr_eval)


def fit_temp(logits, y):
    logits = logits.detach().clone()
    y = y.detach().clone()
    t = torch.nn.Parameter(torch.ones(1))
    opt_t = torch.optim.LBFGS([t], lr=0.05, max_iter=35)

    def cl():
        opt_t.zero_grad()
        l = nn.CrossEntropyLoss()(logits / torch.clamp(t, 0.2, 5.0), y)
        l.backward()
        return l

    opt_t.step(cl)
    return float(torch.clamp(t.detach(), 0.2, 5.0).item())


T_sp = fit_temp(va_sl, va_sy)
T_dis = fit_temp(va_dl[va_dy != -100], va_dy[va_dy != -100])

tr_n = F.normalize(tr_emb, dim=1)
centroids = torch.zeros((len(species_names), tr_n.shape[1]))
for ci in range(len(species_names)):
    m = tr_sy == ci
    if m.any():
        centroids[ci] = F.normalize(tr_n[m].mean(0, keepdim=True), dim=1)[0]
bg_id = sp_to_i.get("Background", -1)
va_cos = torch.matmul(F.normalize(va_emb[va_sy != bg_id], dim=1), centroids.t()).max(1).values.numpy()
ood_thr = round(float(np.percentile(va_cos, 5)), 4)

te_sp_acc = float((te_sl.argmax(1) == te_sy).float().mean())
dm_all = te_dy != -100
te_dis_acc = float((te_dl.argmax(1)[dm_all] == te_dy[dm_all]).float().mean()) if dm_all.any() else 0.0

new_dis_start = old_dis_n
new_mask = te_dy >= new_dis_start
new_labels = list(range(new_dis_start, len(disease_names)))
per_class = {}
if new_mask.any():
    mp, mr, mf1, msup = precision_recall_fscore_support(te_dy[new_mask].numpy(), te_dl[new_mask].argmax(1).numpy(), labels=new_labels, zero_division=0)
    for idx, p, r, f, s in zip(new_labels, mp, mr, mf1, msup):
        per_class[disease_names[idx]] = {"precision": round(float(p), 4), "recall": round(float(r), 4), "f1": round(float(f), 4), "n": int(s)}

new_sp_labels = list(range(old_sp_n, len(species_names)))
sp_per_new = {}
for idx in new_sp_labels:
    m = te_sy == idx
    sp_per_new[species_names[idx]] = {"acc": round(float((te_sl.argmax(1)[m] == idx).float().mean()), 4) if m.any() else None, "n": int(m.sum())}

mango_h_idx = dis_to_i.get("Mango | Healthy", -1)
mango_diseased_m = (te_sy == sp_to_i["Mango"]) & dm_all & (te_dy != mango_h_idx)
false_healthy = float((te_dl.argmax(1)[mango_diseased_m] == mango_h_idx).float().mean()) if mango_diseased_m.any() and mango_h_idx >= 0 else 0.0

out_ckpt = os.path.join(WORK_DIR, "alt_backbone_efficientnet_b0_v13_expanded.pth")
torch.save({
    "model_state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
    "centroids": centroids.cpu(),
    "arch": "efficientnet_b0",
    "model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.3-Expanded",
    "weights_source": "torchvision_BSD_3_Clause_efficientnet_b0_IMAGENET1K_V1_GPU_INCREMENTAL_V13",
    "license": "BSD-3-Clause",
    "preset": "imagenet",
    "species_names": species_names,
    "disease_names": disease_names,
    "health_labels": health_labels,
    "species_temperature": T_sp,
    "disease_temperature": T_dis,
    "ood_cosine_threshold": ood_thr,
    "base_checkpoint_sha256": os.getenv("V13_BASE_SHA", ""),
    "dataset": "incremental_v13_splits.jsonl",
    "epochs_trained": best_raw["ep"],
}, out_ckpt)

metrics = {
    "model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.3-Expanded",
    "epochs_trained": int(best_raw["ep"]),
    "best_va_loss": round(float(best_raw["va_loss"]), 4),
    "history": history,
    "split_counts": {k: len(v) for k, v in splits.items()},
    "num_species": len(species_names),
    "num_diseases": len(disease_names),
    "base_disease_count": old_dis_n,
    "test_species_acc": round(te_sp_acc, 4),
    "test_disease_acc": round(te_dis_acc, 4),
    "mango_false_healthy_rate": round(false_healthy, 4),
    "new_species_test": sp_per_new,
    "new_disease_test": per_class,
    "species_temperature": T_sp,
    "disease_temperature": T_dis,
    "ood_cosine_threshold": ood_thr,
    "checkpoint": out_ckpt,
}
with open(os.path.join(WORK_DIR, "v13_metrics.json"), "w", encoding="utf-8") as f:
    json.dump(metrics, f, indent=2)
print("V13_TRAINING_COMPLETE", json.dumps({k: metrics[k] for k in ("epochs_trained", "test_species_acc", "test_disease_acc", "new_species_test", "species_temperature", "disease_temperature", "ood_cosine_threshold")}), flush=True)
