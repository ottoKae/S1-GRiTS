"""Read Copernicus GLO-30 windows as terrain context for the two frozen Q1 grids.

This is not a reconstruction of the OPERA v1.1 processing DEM.
"""
import argparse
from contextlib import ExitStack
import json
import math
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.transform import Affine, array_bounds
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window, from_bounds
import requests

from q1_figure7_spatial_geometry import sha, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['mpu', 'mqv', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    records = {}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif'):
        for tile, root in [('17MPU', args.mpu), ('17MQV', args.mqv)]:
            receipt = json.loads((root/'figure_receipt.json').read_text())
            contract = Path(receipt['source']['q1'])/'contract.json'
            grid = json.loads(contract.read_text())['grid']
            shape, transform = tuple(grid['shape']), Affine(*grid['transform'])
            west, south, east, north = transform_bounds(grid['crs'], 'EPSG:4326', *array_bounds(*shape, transform))
            windows, sources = [], []
            for lat in range(math.floor(south), math.floor(north)+1):
                for lon in range(math.floor(west), math.floor(east)+1):
                    name = (f"Copernicus_DSM_COG_10_{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_"
                            f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}_00_DEM")
                    url = f'https://copernicus-dem-30m.s3.eu-central-1.amazonaws.com/{name}/{name}.tif'
                    head = requests.head(url, timeout=30)
                    head.raise_for_status()
                    path = args.out/f'{tile}_{name}.tif'
                    with rasterio.open(url) as src:
                        bounds = (max(west, src.bounds.left), max(south, src.bounds.bottom),
                                  min(east, src.bounds.right), min(north, src.bounds.top))
                        raw = from_bounds(*bounds, src.transform)
                        c0, r0 = max(0, math.floor(raw.col_off)-2), max(0, math.floor(raw.row_off)-2)
                        c1, r1 = min(src.width, math.ceil(raw.col_off+raw.width)+2), min(src.height, math.ceil(raw.row_off+raw.height)+2)
                        window = Window(c0, r0, c1-c0, r1-r0)
                        values = src.read(1, window=window, masked=True).astype('float32').filled(-9999.)
                        with rasterio.open(path, 'w', driver='GTiff', width=values.shape[1], height=values.shape[0],
                                           count=1, dtype='float32', crs=src.crs, transform=src.window_transform(window),
                                           nodata=-9999., compress='deflate') as dst:
                            dst.write(values, 1)
                    windows.append(path)
                    sources.append(dict(url=url, etag=head.headers.get('ETag'), last_modified=head.headers.get('Last-Modified'),
                                        window=list(window.flatten()), file=path.name, sha256=sha(path)))
                    print(tile, name, 'window ready', flush=True)
            with ExitStack() as stack:
                datasets = [stack.enter_context(rasterio.open(p)) for p in windows]
                native, native_transform = merge(datasets, nodata=-9999., dtype='float32')
            dem = np.full(shape, np.nan, dtype='float32')
            reproject(native[0], dem, src_transform=native_transform, src_crs='EPSG:4326', src_nodata=-9999.,
                      dst_transform=transform, dst_crs=grid['crs'], dst_nodata=np.nan, resampling=Resampling.bilinear)
            assert np.isfinite(dem).all(), f'{tile}: incomplete DEM coverage'
            path = args.out/f'{tile}_dem.npy'
            np.save(path, dem)
            records[tile] = dict(grid=grid, contract_sha256=sha(contract), file=path.name, sha256=sha(path),
                                 minimum=float(dem.min()), maximum=float(dem.max()), valid_pixels=int(dem.size), sources=sources)
            print(tile, 'DEM aligned', records[tile]['minimum'], records[tile]['maximum'], flush=True)
    write_json(args.out/'dem_receipt.json', dict(product='Copernicus GLO-30 public COG archive',
               role='Terrain context only; not verified identical to OPERA processing DEM v1.1',
               vertical_datum='EGM2008 orthometric height', units='m', resampling='bilinear',
               source_script_sha256=sha(Path(__file__)), tiles=records))


if __name__ == '__main__':
    main()
