"""Prepare fixed native STATIC geometry on the frozen Q1 target grid."""
import argparse
import csv
import hashlib
import importlib
import json
from pathlib import Path
import sys

import numpy as np
import rasterio
from rasterio.warp import transform


ROLES = {'lia': 'local_incidence_angle', 'mask': 'mask', 'anf': 'rtc_anf_gamma0_to_beta0'}
DIRECTIONS = {'ASCENDING': 'ASC', 'DESCENDING': 'DESC'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.config, args.out), indent=2))


def prepare(config_path, out):
    config_path, out = Path(config_path), Path(out)
    config = json.loads(config_path.read_text(encoding='utf-8'))
    q1 = Path(config['q1_root'])
    inputs = Path(config['inputs_root'])
    raw = Path(config['raw_root'])
    mapping_root = Path(config['mapping_code_root']).resolve()
    sys.path.insert(0, str(mapping_root))
    mapper = importlib.import_module('q1_native_block_pilot')
    if Path(mapper.__file__).resolve().parent != mapping_root:
        raise ValueError('Loaded mapping module does not match mapping_code_root')
    folder = out
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError('Geometry output is not empty; preserve it and use a new output root')
    contract_path = q1 / 'contract.json'
    q1_contract = json.loads(contract_path.read_text())
    grid = q1_contract['grid']
    index_path = Path(config['static_index'])
    assets = json.loads(index_path.read_text())
    frame_path = inputs / 'static_frame.npy'
    frame = np.load(frame_path).astype(bool)
    if list(frame.shape) != grid['shape']:
        raise ValueError('Frozen static frame and Q1 grid differ')
    input_paths = [config_path, contract_path, index_path, frame_path]
    if config.get('roi_path'):
        roi_path = Path(config['roi_path'])
        with rasterio.open(roi_path) as ds:
            check_grid(ds, grid)
            roi = ds.read(1, masked=True).filled(0).astype(bool)
        input_paths.append(roi_path)
    else:
        roi = frame.copy()
    if config['tile_id'] == '17MQV' and not config.get('roi_path'):
        raise ValueError('17MQV requires its frozen ROI mask')
    if (frame & ~roi).any():
        raise ValueError('Frozen Q1 frame extends beyond ROI')
    selected = select_sources(assets)
    if {a['platform'] for _, roles in selected for a in roles.values()} != {'Sentinel-1A'}:
        raise ValueError('Expected the frozen Sentinel-1A STATIC reference products')
    frozen_choices = {}
    frozen_files = {}
    if config['tile_id'] == '17MQV':
        choices_path = inputs / 'static_source_choices.csv'
        freeze_path = inputs / 'freeze.json'
        input_paths.extend([choices_path, freeze_path])
        frozen_files = json.loads(freeze_path.read_text())['frozen_files_sha256']
        with choices_path.open(newline='') as stream:
            frozen_choices = {(r['track'], r['burst_id']): r for r in csv.DictReader(stream)}
    input_hashes = {str(p.resolve()): sha(p) for p in input_paths}
    frame_hashes = [v for k, v in q1_contract['source_hashes'].items() if k.endswith('/static_frame.npy')]
    if len(frame_hashes) != 1 or input_hashes[str(frame_path.resolve())] != frame_hashes[0]:
        raise ValueError('STATIC frame differs from the frozen Q1 input')
    if frozen_files and input_hashes[str(choices_path.resolve())] != frozen_files[choices_path.name]:
        raise ValueError('STATIC source choices differ from the frozen input')
    folder.mkdir(parents=True, exist_ok=True)
    choices, checks, tracks, supports, source_hashes = [], [], {}, [], {}
    track_names = sorted({track_key(roles['lia']) for _, roles in selected})
    reference_union = np.zeros(frame.shape, bool)
    for track in track_names:
        track_sources = [(burst, roles) for burst, roles in selected if track_key(roles['lia']) == track]
        lia = np.full(frame.shape, np.nan, np.float32)
        anf = np.full(frame.shape, np.nan, np.float32)
        valid = np.zeros(frame.shape, bool)
        owner = np.full(frame.shape, -1, np.int16)
        track_choices = []
        for owner_id, (burst, roles) in enumerate(track_sources):
            arrays, native_grid, metadata = read_sources(roles, raw, source_hashes)
            owned, qualified = place_burst(arrays, native_grid, grid, roi, lia, anf, valid,
                                            owner, owner_id, mapper.block_mapping)
            row = dict(track=track, owner_id=owner_id, burst_id=burst,
                       product_id=roles['lia']['product_id'], platform=roles['lia']['platform'],
                       processing_date=roles['lia']['processing_date'],
                       owned_roi_pixels=owned, qualified_owned_pixels=qualified,
                       anf_available='anf' in roles, native_grid=json.dumps(native_grid),
                       raster_metadata=json.dumps(metadata))
            for role in ROLES:
                path = raw / roles[role]['relative_path'] if role in roles else None
                row[role + '_path'] = str(path.resolve()) if path else ''
                row[role + '_sha256'] = source_hashes[str(path.resolve())] if path else ''
            if frozen_choices:
                old = frozen_choices[(track, burst)]
                for name in ['product_id', 'lia_sha256', 'mask_sha256']:
                    if row[name] != old[name]:
                        raise ValueError(f'Frozen STATIC choice differs: {track}/{burst}/{name}')
                for name in ['owned_roi_pixels', 'qualified_owned_pixels']:
                    if row[name] != int(old[name]):
                        raise ValueError(f'Frozen STATIC support differs: {track}/{burst}/{name}')
            choices.append(row)
            track_choices.append(row)
        if frozen_choices:
            mask_path = inputs / ('static_' + track + '.npy')
            input_hashes[str(mask_path.resolve())] = sha(mask_path)
            if input_hashes[str(mask_path.resolve())] != frozen_files[mask_path.name]:
                raise ValueError('Track mask differs from the frozen input')
            np.testing.assert_array_equal(valid, np.load(mask_path))
        checks.extend(check_points(track, track_choices, grid, lia, anf, valid, owner))
        reference_union |= valid
        tracks[track] = {}
        for name, value in [('lia', lia), ('anf', anf), ('valid', valid), ('owner', owner)]:
            filename = track + '_' + name + '.npy'
            np.save(folder / filename, value)
            tracks[track][name] = filename
        supports.append(dict(track=track, roi_pixels=int(roi.sum()), owner_pixels=int((owner >= 0).sum()),
            native_valid_pixels=int(valid.sum()), original_frame_pixels=int(frame.sum()),
            original_frame_and_native_valid=int((frame & valid).sum()),
            original_frame_not_native_valid=int((frame & ~valid).sum()),
            native_valid_with_finite_positive_anf=int((valid & np.isfinite(anf) & (anf > 0)).sum())))
    if frozen_choices and len(frozen_choices) != len(choices):
        raise ValueError('Frozen and reconstructed STATIC choice sets differ')
    if frozen_choices:
        np.testing.assert_array_equal(reference_union, frame)
    write_csv(folder / 'source_choices.csv', choices)
    write_csv(folder / 'point_checks.csv', checks)
    write_csv(folder / 'support.csv', supports)
    for name, expected in input_hashes.items():
        if sha(name) != expected:
            raise ValueError(f'Input changed during preparation: {name}')
    result = dict(passed=True, tile_id=config['tile_id'], grid=grid, tracks=tracks,
        source_platforms=['Sentinel-1A'],
        reference_scope='Fixed track geometry shared across separately analyzed platforms; not per-event B/C geometry',
        source_policy='Latest STATIC product per burst; first lexicographic burst rectangle owner; no validity fallback',
        mapping_policy='Frozen Q1 target centres and existing nearest-neighbour block_mapping',
        units=dict(lia='degrees', anf='native linear dimensionless gamma0-to-beta0 ANF; no logarithm'),
        original_q1_frame_unchanged=True, roi_pixels=int(roi.sum()),
        original_q1_frame_pixels=int(frame.sum()), reference_union_pixels=int(reference_union.sum()),
        original_frame_intersection_pixels=int((frame & reference_union).sum()),
        original_frame_loss_pixels=int((frame & ~reference_union).sum()),
        track_support=supports, checked_points=len(checks), config=config,
        input_sha256=input_hashes, source_files=source_hashes,
        source_sha256=sha(__file__), mapping_sha256=sha(mapper.__file__),
        files={p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()})
    (folder / 'contract.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def select_sources(assets):
    groups = {}
    for asset in assets:
        role = next((key for key, suffix in ROLES.items()
                     if asset['filename'].endswith('_' + suffix + '.tif')), None)
        if role:
            group = groups.setdefault((asset['burst_id'], asset['product_id']), {})
            if role in group:
                raise ValueError('Duplicate STATIC role within a product')
            group[role] = asset
    latest = {}
    for (burst, product), roles in groups.items():
        if not {'lia', 'mask'} <= roles.keys():
            raise ValueError(f'Incomplete LIA/mask product: {product}')
        identities = {(a['burst_id'], a['product_id'], a['platform'], a['direction'], int(a['track']))
                      for a in roles.values()}
        if len(identities) != 1:
            raise ValueError('STATIC roles have inconsistent identities')
        rank = (roles['mask']['processing_date'] or '', product)
        if burst not in latest or rank > latest[burst][0]:
            latest[burst] = (rank, roles)
    if not latest:
        raise ValueError('No STATIC LIA/mask products')
    return [(burst, value[1]) for burst, value in sorted(latest.items())]


def read_sources(roles, raw, hashes):
    arrays, metadata, grid = {}, {}, None
    for role, asset in roles.items():
        path = raw / asset['relative_path']
        actual = sha(path)
        if actual != asset['source_sha256']:
            raise ValueError(f'STATIC hash differs from source index: {path}')
        hashes[str(path.resolve())] = actual
        with rasterio.open(path) as ds:
            if ds.count != 1 or ds.scales != (1.0,) or ds.offsets != (0.0,):
                raise ValueError(f'Unexpected STATIC scale, offset or band count: {path}')
            current = dict(crs=ds.crs.to_string(), transform=list(ds.transform)[:6],
                           height=ds.height, width=ds.width)
            if grid is not None and grid != current:
                raise ValueError('LIA/mask/ANF source grids differ')
            grid = current
            arrays[role] = ds.read(1, masked=True).astype('float32').filled(np.nan)
            metadata[role] = dict(nodata=str(ds.nodata), dtype=ds.dtypes[0],
                                  scales=ds.scales, offsets=ds.offsets, units=ds.units,
                                  tags=ds.tags(), band_tags=ds.tags(1))
    return arrays, grid, metadata


def place_burst(arrays, source, grid, roi, lia, anf, valid, owner, owner_id, mapping):
    owned = qualified = 0
    for by in range((roi.shape[0] + 511) // 512):
        for bx in range((roi.shape[1] + 511) // 512):
            height, width = min(512, roi.shape[0] - by*512), min(512, roi.shape[1] - bx*512)
            mapped = mapping(source, grid, (by, bx), height, width)
            if mapped is None:
                continue
            region = np.s_[by*512:by*512+height, bx*512:bx*512+width]
            r0, r1, c0, c1 = mapped['window']
            coverage = np.zeros((height, width), bool)
            values = {role: np.full((height, width), np.nan, np.float32) for role in ROLES}
            if 'source_rows' in mapped:
                coverage.ravel()[mapped['target_indices']] = True
                for role, array in arrays.items():
                    values[role].ravel()[mapped['target_indices']] = array[r0:r1, c0:c1][mapped['source_rows'], mapped['source_cols']]
            else:
                dst = (mapped['target_rows'], mapped['target_cols'])
                coverage[dst] = True
                for role, array in arrays.items():
                    values[role][dst] = array[r0:r1, c0:c1]
            take = coverage & roi[region] & (owner[region] < 0)
            quality = np.isfinite(values['lia']) & (values['lia'] >= 0) & (values['lia'] <= 90) & (values['mask'] == 0)
            lia[region][take], anf[region][take] = values['lia'][take], values['anf'][take]
            valid[region][take], owner[region][take] = quality[take], owner_id
            owned += int(take.sum())
            qualified += int((take & quality).sum())
    return owned, qualified


def check_points(track, choices, grid, lia, anf, valid, owner):
    indices = np.flatnonzero(valid)
    if not len(indices):
        return []
    checks = []
    for index in np.unique(indices[[0, len(indices)//2, -1]]):
        row, col = np.unravel_index(index, valid.shape)
        choice = choices[int(owner[row, col])]
        x, y = rasterio.Affine(*grid['transform']) * (col+.5, row+.5)
        record = dict(track=track, row=int(row), col=int(col), owner_id=int(owner[row, col]),
                      burst_id=choice['burst_id'], product_id=choice['product_id'])
        for role, target in [('lia', lia), ('anf', anf)]:
            if not choice[role + '_path']:
                assert np.isnan(target[row, col])
                record[role + '_status'] = 'missing_asset'
                continue
            with rasterio.open(choice[role + '_path']) as ds:
                xx, yy = transform(grid['crs'], ds.crs, [x], [y])
                rr, cc = ds.index(xx[0], yy[0])
                expected = ds.read(1, window=((rr, rr+1), (cc, cc+1)), masked=True).astype('float32').filled(np.nan)[0, 0]
            np.testing.assert_equal(target[row, col], expected)
            record.update({role + '_source_row': int(rr), role + '_source_col': int(cc),
                           role + '_native': float(expected), role + '_target': float(target[row, col]),
                           role + '_status': 'passed'})
        checks.append(record)
    return checks


def check_grid(ds, grid):
    if list(ds.shape) != grid['shape'] or list(ds.transform)[:6] != grid['transform'] or ds.crs != grid['crs']:
        raise ValueError('Raster does not match the frozen target grid')


def track_key(asset):
    return DIRECTIONS[asset['direction']] + f"{int(asset['track']):03d}"


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with Path(path).open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
