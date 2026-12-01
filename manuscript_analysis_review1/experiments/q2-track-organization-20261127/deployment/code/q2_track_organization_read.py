"""Read every selected burst contribution before track-subset monthly compositing."""
from collections import defaultdict
from pathlib import Path

import bottleneck as bn
import numpy as np
import zarr

from q1_native_block_pilot import block_mapping


def prepare_source_plan(products, raw, tracks):
    """Validate native stores once and freeze one version per burst/physical orbit."""
    partitions = defaultdict(list)
    chosen = {}
    for product in products:
        if not product['selected']:
            continue
        partitions[product['partition']].append(product)
        track = ('A' if product['direction'] == 'ASCENDING' else 'D') + str(int(product['track']))
        if (product['platform'] != 'Sentinel-1A' or track not in tracks
                or not '2017' <= product['acquisition_utc'][:4] <= '2025'):
            continue
        key = product['burst_id'], product['absolute_orbit']
        rank = product['processing_date'] or '', product['product_id']
        if key not in chosen or rank > chosen[key][0]:
            chosen[key] = rank, product['product_id']
    selected = {value[1] for value in chosen.values()}
    plan = []
    for partition, products_in_partition in sorted(partitions.items()):
        group = sorted(products_in_partition, key=lambda p: p['acquisition_utc'])
        entries = []
        for index, product in enumerate(group):
            if product['product_id'] not in selected:
                continue
            stamp = product['acquisition_utc']
            entries.append(dict(t=index, month_index=(int(stamp[:4])-2017)*12+int(stamp[5:7])-1,
                                product_id=product['product_id'], acquisition_utc=stamp,
                                roles=product['roles']))
        if not entries:
            continue
        first = group[0]
        grid = first['grid']
        assert all(p['grid'] == grid for p in group), partition
        store = zarr.open_group(str(Path(raw)/'burst_zarr'/partition), mode='r')
        assert store['product_id'][:].tolist() == [p['product_id'] for p in group], partition
        assert store.attrs['crs'] == grid['crs'], partition
        assert list(store.attrs['transform']) == grid['transform'], partition
        for role in {r for entry in entries for r in entry['roles'] if r in ('vv', 'vh')}:
            assert store[role].shape == (len(group), grid['height'], grid['width']), partition
            assert store[role].dtype == np.dtype('float32'), partition
        track = ('A' if first['direction'] == 'ASCENDING' else 'D') + str(int(first['track']))
        plan.append(dict(partition=partition, grid=grid, burst_id=first['burst_id'],
                         track=track, track_index=tracks.index(track), entries=entries))
    return plan


def read_monthly(plan, raw, grid, block, pixel_indices, role, subsets, tracks, progress=None):
    """Return subset dB series and per-track valid burst counts at requested pixels."""
    pixel_indices = np.asarray(pixel_indices, dtype=np.int64)
    height = min(512, grid['shape'][0]-block[0]*512)
    width = min(512, grid['shape'][1]-block[1]*512)
    assert pixel_indices.ndim == 1 and len(np.unique(pixel_indices)) == len(pixel_indices)
    assert np.all((pixel_indices >= 0) & (pixel_indices < height*width))
    subset_indices = [np.array([tracks.index(track) for track in subset]) for subset in subsets]
    monthly = np.full((len(subsets), 108, len(pixel_indices)), np.nan, dtype='float32')
    counts = np.zeros((len(tracks), 108, len(pixel_indices)), dtype='uint16')
    by_month = [[] for _ in range(108)]
    mappings = {}
    for job in plan:
        source = job['grid']
        key = source['crs'], tuple(source['transform']), source['height'], source['width']
        if key not in mappings:
            mapping = block_mapping(source, grid, block, height, width)
            mappings[key] = _pixel_mapping(mapping, pixel_indices, width)
        mapping = mappings[key]
        if mapping is None or not any(role in entry['roles'] for entry in job['entries']):
            continue
        array = zarr.open_group(str(Path(raw)/'burst_zarr'/job['partition']), mode='r')[role]
        for entry in job['entries']:
            if role in entry['roles']:
                by_month[entry['month_index']].append((array, entry, job['track_index'], mapping))
    reads = 0
    for month, jobs in enumerate(by_month):
        observations, identities = [], []
        for array, entry, track, mapping in jobs:
            r0, r1, c0, c1 = mapping['window']
            source = array[entry['t'], r0:r1, c0:c1]
            values = source[mapping['rows'], mapping['cols']]
            valid = np.isfinite(values) & (values > 0)
            nodata = entry['roles'][role]['nodata']
            if nodata is not None and nodata != 'NaN':
                valid &= values != nodata
            reads += 1
            if not valid.any():
                continue
            sample = np.full(len(pixel_indices), np.nan, dtype='float32')
            positions = mapping['positions'][valid]
            sample[positions] = values[valid]
            counts[track, month, positions] += 1
            observations.append(sample)
            identities.append(track)
        if observations:
            values = np.stack(observations)
            identities = np.asarray(identities)
            for index, members in enumerate(subset_indices):
                selected = np.isin(identities, members)
                if selected.any():
                    # Pool burst samples before the median; track medians are not associative.
                    power = bn.nanmedian(values[selected], axis=0).astype('float32')
                    monthly[index, month] = 10*np.log10(power)
        if progress is not None:
            progress(dict(month_index=month, source_reads=reads))
    return monthly, counts


def _pixel_mapping(mapping, pixels, width):
    if mapping is None or not len(pixels):
        return None
    r0, r1, c0, c1 = mapping['window']
    if 'source_rows' in mapping:
        _, positions, mapped = np.intersect1d(pixels, mapping['target_indices'], return_indices=True)
        rows, cols = mapping['source_rows'][mapped], mapping['source_cols'][mapped]
    else:
        target_rows, target_cols = pixels//width, pixels%width
        ys, xs = mapping['target_rows'], mapping['target_cols']
        positions = np.flatnonzero((target_rows >= ys.start) & (target_rows < ys.stop)
                                   & (target_cols >= xs.start) & (target_cols < xs.stop))
        rows, cols = target_rows[positions]-ys.start, target_cols[positions]-xs.start
    if not len(positions):
        return None
    row_min, row_max = int(rows.min()), int(rows.max())+1
    col_min, col_max = int(cols.min()), int(cols.max())+1
    return dict(window=(r0+row_min, r0+row_max, c0+col_min, c0+col_max),
                rows=rows-row_min, cols=cols-col_min, positions=positions)
