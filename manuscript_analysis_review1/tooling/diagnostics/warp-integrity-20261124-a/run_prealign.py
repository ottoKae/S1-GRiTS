"""Exercise the writer's prealignment followed by blockwise scene mosaicking."""
import hashlib
import json
import sys
from pathlib import Path

import run_integrity


root = Path(sys.argv[1])
exact = "--exact" in sys.argv
if exact:
    sys.argv.remove("--exact")
dest = root / ("prealigned_exact" if exact else "prealigned_default")
dest.mkdir(exist_ok=True)
for name in ["core_src", "inputs.json", "core_sha256.json"]:
    p = dest / name
    if not p.exists():
        p.symlink_to(root / name, target_is_directory=name == "core_src")
sys.path.insert(0, str(root / "core_src"))
from s1grits.scenes import mosaic

original_warp = mosaic.reproject
original_window = mosaic._mosaic_align_scene_window
aligned = None


def prealigned_window(indices, arrays, profiles, h, w, transform, crs, ys, xs):
    global aligned
    if ys.start == 0 and xs.start == 0:
        aligned = mosaic._prealign_scenes_to_master_grid(arrays, profiles, transform, crs, h, w)
    return original_window(indices, aligned[0], aligned[1], h, w, transform, crs, ys, xs)


def exact_warp(*args, **kwargs):
    kwargs["tolerance"] = 0.0
    return original_warp(*args, **kwargs)


mosaic._mosaic_align_scene_window = prealigned_window
if exact:
    mosaic.reproject = exact_warp
(dest / "path_override.json").write_text(json.dumps({
    "path": "One-time frozen-core _prealign_scenes_to_master_grid followed by frozen-core _mosaic_align_scene_window; native reference still samples original sources",
    "coordinate_tolerance": 0.0 if exact else "Rasterio default 0.125",
    "production_code_modified": False,
    "wrapper_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "scope": "Writer spatial operator chain only, no TV, monthly compositing, quality masks, dB conversion, or Zarr serialization",
}, indent=2))
sys.argv[1] = str(dest)
run_integrity.main()
