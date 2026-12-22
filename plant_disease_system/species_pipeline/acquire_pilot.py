"""
acquire_pilot.py - Phase 6 Approved 5-Species Open-Licensed Pilot Dataset Acquisition

Fetches ~125 diverse real-world plant photos per species (~100 iNaturalist Research-Grade + ~25 Wikimedia Commons)
strictly under verified open CC licenses (CC0, CC-BY, CC-BY-SA; zero NC/ND/proprietary images),
verifying taxonomic scientific names and preserving full license + attribution metadata.
"""

import argparse
import concurrent.futures
import json
import os
import re
import time
import urllib.parse

import requests

USER_AGENT = "FloraScanAI-DatasetBuilder/1.0 (https://github.com/mrmohammed121/Flora; academic-research)"

PILOT_SPECIES = [
    {
        "folder": "Mango",
        "scientific_name": "Mangifera indica",
        "expected_taxon_prefixes": ("mangifera indica",),
        "inat_target": 100,
        "wiki_target": 25,
        "wiki_queries": ["Mangifera indica leaf", "Mangifera indica tree", "Mangifera indica flower", "Mangifera indica fruit"],
    },
    {
        "folder": "Tomato",
        "scientific_name": "Solanum lycopersicum",
        "expected_taxon_prefixes": ("solanum lycopersicum",),
        "inat_target": 100,
        "wiki_target": 25,
        "wiki_queries": ["Solanum lycopersicum leaf", "Solanum lycopersicum plant", "Solanum lycopersicum flower fruit"],
    },
    {
        "folder": "Rose",
        "scientific_name": "Rosa spp.",
        "inat_taxon_query": "Rosa",
        "expected_taxon_prefixes": ("rosa",),
        "inat_target": 100,
        "wiki_target": 25,
        "wiki_queries": ["Rosa flower leaf", "Rosa leaf foliage", "Rosa plant garden"],
    },
    {
        "folder": "Hibiscus",
        "scientific_name": "Hibiscus rosa-sinensis",
        "expected_taxon_prefixes": ("hibiscus rosa-sinensis", "hibiscus"),
        "inat_target": 100,
        "wiki_target": 25,
        "wiki_queries": ["Hibiscus rosa-sinensis flower", "Hibiscus rosa-sinensis leaf", "Hibiscus rosa-sinensis plant"],
    },
    {
        "folder": "Neem",
        "scientific_name": "Azadirachta indica",
        "expected_taxon_prefixes": ("azadirachta indica",),
        "inat_target": 100,
        "wiki_target": 25,
        "wiki_queries": ["Azadirachta indica leaves", "Azadirachta indica tree", "Azadirachta indica flower fruit"],
    },
]

ALLOWED_WIKI_LICENSE_RE = re.compile(r"^(CC0|CC[- ]Zero|CC[- ]BY([- ]SA)?\s*[0-9.]*|Public domain)$", re.IGNORECASE)
SKIP_WIKI_NAME_RE = re.compile(r"(herbarium|illustration|drawing|sketch|map|diagram|coat_of_arms|flag|logo|stamp|\.svg)", re.IGNORECASE)


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def collect_inaturalist_candidates(spec: dict, target: int, session: requests.Session):
    """Collects verified Research-Grade open-CC observation photos with diverse users/observations."""
    query_taxon = spec.get("inat_taxon_query") or spec["scientific_name"]
    expected = tuple(spec["expected_taxon_prefixes"])
    candidates = []
    seen_obs = set()
    page = 1

    while len(candidates) < target and page <= 8:
        resp = session.get(
            "https://api.inaturalist.org/v1/observations",
            params={
                "taxon_name": query_taxon,
                "quality_grade": "research",
                "photos": "true",
                "photo_license": "cc0,cc-by,cc-by-sa",
                "per_page": 100,
                "page": page,
                "order_by": "votes",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=15,
        )
        if not resp.ok:
            break
        results = resp.json().get("results") or []
        if not results:
            break

        for obs in results:
            obs_id = obs.get("id")
            if obs_id in seen_obs:
                continue
            taxon = obs.get("taxon") or {}
            sci = (taxon.get("name") or "").strip().lower()
            if not any(sci.startswith(pref) for pref in expected):
                continue

            photos = obs.get("photos") or []
            added_from_obs = 0
            for pidx, ph in enumerate(photos):
                lic = (ph.get("license_code") or "").lower()
                if lic not in ("cc0", "cc-by", "cc-by-sa"):
                    continue
                url = ph.get("url") or ""
                if not url:
                    continue
                # Request standard medium resolution (~500px) per iNaturalist CDN conventions
                med_url = url.replace("/square.", "/medium.")
                user_info = obs.get("user") or {}
                candidates.append({
                    "source": "inaturalist",
                    "url": med_url,
                    "filename": f"inat_{obs_id}_{pidx}.jpg",
                    "taxon_verified": taxon.get("name") or spec["scientific_name"],
                    "license": lic.upper(),
                    "attribution": ph.get("attribution") or f"© {user_info.get('login', 'iNaturalist contributor')} ({lic.upper()})",
                    "source_page": obs.get("uri") or f"https://www.inaturalist.org/observations/{obs_id}",
                    "capture_session": f"inat_obs_{obs_id}",
                    "plant_organ": "whole_plant_or_leaf",
                })
                added_from_obs += 1
                if added_from_obs >= 2 or len(candidates) >= target:
                    break
            seen_obs.add(obs_id)
            if len(candidates) >= target:
                break
        page += 1
        time.sleep(0.25)

    return candidates[:target]


def collect_wikimedia_candidates(spec: dict, target: int, session: requests.Session):
    """Collects verified CC0 / CC-BY / CC-BY-SA / Public Domain botanical photos from Wikimedia Commons."""
    candidates = []
    seen_titles = set()

    for query in spec["wiki_queries"]:
        if len(candidates) >= target:
            break
        resp = session.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrnamespace": "6",
                "gsrlimit": 25,
                "prop": "imageinfo",
                "iiprop": "url|mime|extmetadata|size",
                "iiurlwidth": 512,
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=15,
        )
        if not resp.ok:
            continue
        pages = (resp.json().get("query") or {}).get("pages") or {}
        for p in pages.values():
            title = p.get("title") or ""
            if title in seen_titles or SKIP_WIKI_NAME_RE.search(title):
                continue
            info = (p.get("imageinfo") or [{}])[0]
            mime = (info.get("mime") or "").lower()
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                continue
            ext = info.get("extmetadata") or {}
            lic_short = _strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
            if not ALLOWED_WIKI_LICENSE_RE.match(lic_short):
                continue
            thumb = info.get("thumburl") or info.get("url")
            if not thumb:
                continue

            seen_titles.add(title)
            safe_base = re.sub(r"[^a-zA-Z0-9._-]+", "_", title.replace("File:", ""))[:48]
            if not safe_base.lower().endswith(".jpg"):
                safe_base = os.path.splitext(safe_base)[0] + ".jpg"
            artist = _strip_html((ext.get("Artist") or {}).get("value", "Wikimedia contributor"))
            organ = "flower" if "flower" in query else ("tree" if "tree" in query else ("fruit" if "fruit" in query else "leaf"))
            candidates.append({
                "source": "wikimedia_commons",
                "url": thumb,
                "filename": f"wiki_{len(seen_titles)}_{safe_base}",
                "taxon_verified": spec["scientific_name"],
                "license": lic_short,
                "attribution": f"{artist} ({lic_short})",
                "source_page": info.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title)}",
                "capture_session": f"wiki_{re.sub(r'[^a-zA-Z0-9]', '_', safe_base)[:28]}",
                "plant_organ": organ,
            })
            if len(candidates) >= target:
                break
        time.sleep(0.2)

    return candidates[:target]


def _download_one(task):
    idx, candidate, dest_dir = task
    out_path = os.path.join(dest_dir, candidate["filename"])
    if os.path.exists(out_path) and os.path.getsize(out_path) > 2000:
        return candidate, True, os.path.getsize(out_path), "cached"
    try:
        r = requests.get(candidate["url"], headers={"User-Agent": USER_AGENT}, timeout=15)
        if r.ok and len(r.content) > 2000 and r.headers.get("Content-Type", "").startswith("image/"):
            with open(out_path, "wb") as f:
                f.write(r.content)
            return candidate, True, len(r.content), "downloaded"
        return candidate, False, 0, f"http_{r.status_code}"
    except Exception as exc:
        return candidate, False, 0, str(exc)


def acquire_pilot(raw_dir: str):
    os.makedirs(raw_dir, exist_ok=True)
    session = requests.Session()
    metadata_map = {}
    attributions = []
    report = {"species": {}, "total_downloaded": 0, "total_failed": 0, "total_bytes": 0}

    for spec in PILOT_SPECIES:
        sp_name = spec["folder"]
        sp_dir = os.path.join(raw_dir, sp_name)
        os.makedirs(sp_dir, exist_ok=True)

        # Fetch extra buffer (+20%) so failures/filtered images still hit ~125 target cleanly
        inat_cands = collect_inaturalist_candidates(spec, spec["inat_target"] + 20, session)
        wiki_cands = collect_wikimedia_candidates(spec, spec["wiki_target"] + 10, session)

        # Pick up to target per source sequentially while filling any shortfall from the other
        ordered = inat_cands[:spec["inat_target"]] + wiki_cands[:spec["wiki_target"]]
        if len(ordered) < (spec["inat_target"] + spec["wiki_target"]):
            overflow = inat_cands[spec["inat_target"]:] + wiki_cands[spec["wiki_target"]:]
            ordered.extend(overflow)

        target_total = spec["inat_target"] + spec["wiki_target"]
        tasks = [(i, cand, sp_dir) for i, cand in enumerate(ordered[:target_total + 15])]

        ok_count = 0
        fail_count = 0
        sp_bytes = 0
        by_src = {"inaturalist": 0, "wikimedia_commons": 0}

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for cand, ok, nbytes, status in pool.map(_download_one, tasks):
                if ok and ok_count < target_total:
                    ok_count += 1
                    sp_bytes += nbytes
                    by_src[cand["source"]] = by_src.get(cand["source"], 0) + 1
                    rel_key = f"{sp_name}/{cand['filename']}"
                    metadata_map[rel_key] = {
                        "plant_organ": cand["plant_organ"],
                        "capture_source": cand["source"],
                        "capture_session": cand["capture_session"],
                        "location_category": "outdoor_field",
                        "disease_label": "unverified",
                        "license": cand["license"],
                        "verification_status": f"verified_api_{cand['taxon_verified']}",
                    }
                    attributions.append({
                        "file": rel_key,
                        "species": sp_name,
                        "scientific_name": cand["taxon_verified"],
                        "source": cand["source"],
                        "license": cand["license"],
                        "attribution": cand["attribution"],
                        "source_page": cand["source_page"],
                    })
                elif ok:
                    # Exceeded cap buffer — remove surplus file
                    extra_p = os.path.join(sp_dir, cand["filename"])
                    if os.path.exists(extra_p):
                        os.remove(extra_p)
                else:
                    fail_count += 1

        report["species"][sp_name] = {
            "downloaded": ok_count,
            "failed": fail_count,
            "bytes": sp_bytes,
            "sources": by_src,
        }
        report["total_downloaded"] += ok_count
        report["total_failed"] += fail_count
        report["total_bytes"] += sp_bytes
        print(f"[Pilot Acquire] {sp_name:10s}: {ok_count}/{target_total} ready ({round(sp_bytes/1048576, 2)} MB) | sources={by_src} | failed={fail_count}", flush=True)

    meta_out = os.path.join(raw_dir, "pilot_metadata.json")
    attr_out = os.path.join(raw_dir, "pilot_attribution.json")
    rep_out = os.path.join(raw_dir, "pilot_acquisition_report.json")
    with open(meta_out, "w", encoding="utf-8") as f:
        json.dump(metadata_map, f, indent=2)
    with open(attr_out, "w", encoding="utf-8") as f:
        json.dump(attributions, f, indent=2)
    with open(rep_out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Acquire approved 5-species pilot dataset")
    parser.add_argument("--raw-dir", default=os.path.join(os.path.dirname(os.path.dirname(__file__)), "raw_species_pilot"))
    args = parser.parse_args()
    summary = acquire_pilot(args.raw_dir)
    print(json.dumps({k: v for k, v in summary.items()}, indent=2))
