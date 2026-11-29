"""Render a released overview without requiring the original native-resolution cube."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
import rasterio

parser = argparse.ArgumentParser(__doc__)
parser.add_argument('input', type=Path)
parser.add_argument('output', type=Path)
parser.add_argument('--max-size', type=int, default=2400)
args = parser.parse_args()
with rasterio.open(args.input) as src:
    scale = min(1, args.max_size / max(src.shape))
    shape = (round(src.height * scale), round(src.width * scale))
    values = src.read(out_shape=(src.count, *shape))
    if src.count == 4 and src.dtypes[0] == 'uint8':
        rgba = values.transpose(1, 2, 0)
    else:
        assert src.count == 3 and src.descriptions[0] == 'VV_TV_dB'
        limits = [(-22.96257972717285, -4.803164482116699),
                  (-32.474056243896484, -11.75256061553955), (0, 0.4725119471549988)]
        rgb = np.stack([np.nan_to_num(np.clip((band-lo)/(hi-lo), 0, 1))**3
                        for band, (lo, hi) in zip(values, limits)], axis=-1)
        rgba = np.dstack([(rgb*255).round().astype('uint8'),
                          np.isfinite(values).all(axis=0).astype('uint8')*255])
Image.fromarray(rgba).save(args.output)
print(args.output)
