"""Image pairs to match for new frames, found with a small bag of visual words built from the SIFT features in the database.

Usage: python pipeline/bow_pairs.py <database.db> <new_list.txt> <pairs.txt> [--top 30] [--words 4096] [--sequential 3]

COLMAP's vocab tree matcher needs ~2.5 s per image to index this 4,700-image database (flat 256K-word quantizer on the CPU),
about three hours. Here a 4,096-word vocabulary is clustered on the GPU from a sample of the database's own descriptors,
every image becomes a tf-idf word histogram, and each new frame is paired with the `--top` most similar images plus its
neighbours in time (same clip, listed in order). Runs in a Python that has torch (the project venv does not).
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import numpy as np
import torch


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--words", type=int, default=4096)
    ap.add_argument("--per-image", type=int, default=1500, help="descriptors used per image (the first ones: largest scale)")
    ap.add_argument("--sequential", type=int, default=3)
    args = ap.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    new_names = [n.strip() for n in args.new.read_text().splitlines() if n.strip()]
    con = sqlite3.connect(args.db)
    names = dict(con.execute("select image_id, name from images"))
    ids, descs = [], []
    for i, r, c, d in con.execute("select image_id, rows, cols, data from descriptors"):
        if r:
            ids.append(i)
            descs.append(np.frombuffer(d, np.uint8).reshape(r, c)[: args.per_image])
    con.close()
    rng = np.random.default_rng(0)
    sample = np.concatenate([d[rng.choice(len(d), min(len(d), 120), replace=False)] for d in descs])
    x = torch.tensor(sample, dtype=torch.float32, device=dev)
    x = x / x.norm(dim=1, keepdim=True).clamp_min(1)
    centres = x[torch.randperm(len(x), device=dev)[: args.words]].clone()
    for _ in range(15):
        a = torch.cat([(c @ centres.T).argmax(1) for c in x.split(65536)])
        sums = torch.zeros_like(centres).index_add_(0, a, x)
        count = torch.bincount(a, minlength=args.words).float()[:, None]
        centres = torch.where(count > 0, sums / count.clamp_min(1), centres)
        centres = centres / centres.norm(dim=1, keepdim=True).clamp_min(1e-6)
    hist = torch.zeros(len(ids), args.words, device=dev)
    for k, d in enumerate(descs):
        f = torch.tensor(d, dtype=torch.float32, device=dev)
        f = f / f.norm(dim=1, keepdim=True).clamp_min(1)
        hist[k] = torch.bincount((f @ centres.T).argmax(1), minlength=args.words).float()
    idf = torch.log(len(ids) / ((hist > 0).sum(0).float() + 1))
    v = hist / hist.sum(1, keepdim=True).clamp_min(1) * idf
    v = v / v.norm(dim=1, keepdim=True).clamp_min(1e-9)
    row = {names[i]: k for k, i in enumerate(ids)}
    new_rows = [row[n] for n in new_names if n in row]
    sim = v[new_rows] @ v.T
    pairs = set()
    for q, r in zip([n for n in new_names if n in row], new_rows):
        sim[new_rows.index(r), r] = -1
        for k in sim[new_rows.index(r)].topk(args.top).indices.tolist():
            pairs.add(tuple(sorted((q, names[ids[k]]))))
    for k, q in enumerate(new_names):
        for j in range(1, args.sequential + 1):
            if k + j < len(new_names):
                pairs.add(tuple(sorted((q, new_names[k + j]))))
    args.out.write_text("\n".join(f"{a} {b}" for a, b in sorted(pairs)) + "\n")
    print(f"{len(ids)} images, {len(new_rows)} new, {len(pairs)} pairs on {dev}")


if __name__ == "__main__":
    main()
