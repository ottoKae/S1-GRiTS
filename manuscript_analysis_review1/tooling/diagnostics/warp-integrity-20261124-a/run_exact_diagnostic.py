"""Isolated tolerance=0 sensitivity run; never edits the tested package."""
import hashlib
import json
import sys
from pathlib import Path

import run_integrity


root = Path(sys.argv[1])
diagnostic = root / "exact_transform"
diagnostic.mkdir(exist_ok=True)
for name in ["core_src", "inputs.json", "core_sha256.json"]:
    dest = diagnostic / name
    if not dest.exists():
        dest.symlink_to(root / name, target_is_directory=name == "core_src")
sys.path.insert(0, str(root / "core_src"))
from s1grits.scenes import mosaic

original = mosaic.reproject


def exact_reproject(*args, **kwargs):
    kwargs["tolerance"] = 0.0
    return original(*args, **kwargs)


mosaic.reproject = exact_reproject
(diagnostic / "diagnostic_override.json").write_text(json.dumps({
    "purpose": "Post-baseline sensitivity diagnosis of coordinate approximation; not production behavior",
    "override": "rasterio.warp.reproject tolerance=0.0; all other inputs and parameters unchanged",
    "wrapper_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "baseline_root": str(root),
}, indent=2))
sys.argv[1] = str(diagnostic)
run_integrity.main()
