"""Second round of pairs for new frames: old frames filmed near the nearest already-placed new frame of the same clip.

Usage: python pipeline/near_pairs.py <old_sparse> <placed_new_sparse> <new_names.json> <pairs.txt> [--radius 3 --top 15 --angle 50 --scale 2.226]

Picture retrieval found too few old partners for the close-up seat frames (rows of identical seats look alike). Once some
new frames are placed, every unplaced frame borrows the position of the placed frame nearest in time in its clip and is
paired with the old frames whose cameras stand within `--radius` metres and look within `--angle` degrees of it.
"""
import argparse, json
from pathlib import Path
import numpy as np, pycolmap

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
for n in ("old", "placed", "names", "out"):
    ap.add_argument(n, type=Path)
ap.add_argument("--radius", type=float, default=3.0)
ap.add_argument("--top", type=int, default=15)
ap.add_argument("--angle", type=float, default=50)
ap.add_argument("--scale", type=float, default=2.226, help="metres per model unit")
a = ap.parse_args()
old, placed, names = pycolmap.Reconstruction(str(a.old)), pycolmap.Reconstruction(str(a.placed)), json.loads(a.names.read_text())
oc = np.array([i.projection_center() for i in old.images.values()])
od = np.array([i.cam_from_world().rotation.matrix()[2] for i in old.images.values()])
on = [i.name for i in old.images.values()]
anchors = {i.name: (i.projection_center(), i.cam_from_world().rotation.matrix()[2]) for i in placed.images.values()}
pairs = set()
for n, (clip, t) in names.items():
    if n in anchors:
        continue
    same = [(abs(names[m][1] - t), m) for m in anchors if names[m][0] == clip]
    if not same:
        continue
    _, m = min(same)
    c, d = anchors[m]
    dist = np.linalg.norm(oc - c, axis=1) * a.scale
    ang = np.degrees(np.arccos(np.clip(od @ d, -1, 1)))
    ok = np.where((dist < a.radius) & (ang < a.angle))[0]
    for k in ok[np.argsort(ang[ok] + 20 * dist[ok])][: a.top]:
        pairs.add(tuple(sorted((n, on[k]))))
a.out.write_text("\n".join(f"{x} {y}" for x, y in sorted(pairs)) + "\n")
print(len(pairs), "pairs")
