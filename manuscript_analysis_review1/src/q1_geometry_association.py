"""Associate frozen Q1 difference metrics with track geometry, without rereading imagery."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
from scipy.stats import spearmanr


COMPARISONS = {
    '17MPU': [('ASC_DESC', 'cross', 'A018_D040')],
    '17MQV': [('ASC_DESC', 'cross', 'A018_D040'),
              ('ASC_DESC', 'cross', 'A120_D142'),
              ('ASC_ASC', 'aux_4_6d', 'A018_A120'),
              ('DESC_DESC', 'aux_4_6d', 'D040_D142')],
}
GROUP_KEYS = ['platform', 'pair_type', 'family', 'orbit_pair_id', 'role']
EDGES = np.arange(0., 95., 5.)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['q1', 'geometry', 'out']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--response', choices=['abs_mean_diff', 'mean_abs_diff'], default='abs_mean_diff')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if sys.platform != 'win32':
        import fcntl
        lock = (args.out/'runner.lock').open('w')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    run(args.q1, args.geometry, args.out, args.pilot, args.response)


def run(q1, geometry, out, pilot=False, response='abs_mean_diff'):
    if response not in ['abs_mean_diff', 'mean_abs_diff']:
        raise ValueError('Unknown Q1 response metric')
    started = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    qc = json.loads((q1/'contract.json').read_text())
    gc = json.loads((geometry/'contract.json').read_text())
    accepted = json.loads((q1/'full_acceptance.json').read_text())
    qhash = sha(q1/'contract.json')
    assert accepted['passed'] and accepted['contract_sha256'] == qhash
    assert all(qc['grid'][k] == gc['grid'][k] for k in ['shape', 'transform', 'crs'])
    tile = gc['tile_id']
    assert qc.get('tile_id', tile) == tile and tile in COMPARISONS
    shape = tuple(qc['grid']['shape'])
    expected_blocks = [(y, x) for y in range((shape[0]+511)//512)
                       for x in range((shape[1]+511)//512)]
    assert sorted(map(tuple, qc['blocks'])) == expected_blocks
    tracks, geometry_hashes = {}, {}
    for track, files in gc['tracks'].items():
        arrays = {}
        for kind in ['lia', 'anf', 'valid']:
            filename = files[kind]
            actual = sha(geometry/filename)
            assert actual == gc['files'][filename], filename
            geometry_hashes[filename] = actual
            arrays[kind] = np.load(geometry/filename, mmap_mode='r')
            assert arrays[kind].shape == shape
        assert arrays['valid'].dtype == np.bool_
        assert not np.any(arrays['valid'] & (~np.isfinite(arrays['lia'])
                          | (arrays['lia'] < 0) | (arrays['lia'] > 90)))
        tracks[track] = arrays
    blocks, block_hashes = {}, {}
    for by, bx in expected_blocks:
        filename = f'y{by}_x{bx}/complete.json'
        block = json.loads((q1/filename).read_text())
        assert block['passed'] and block['contract_sha256'] == qhash
        assert block['shape'] == [min(512, shape[0]-by*512), min(512, shape[1]-bx*512)]
        blocks[(by, bx)] = block
        block_hashes[filename] = sha(q1/filename)
    pairs = pd.read_csv(q1/'pairs.csv')
    split = pairs.groupby(['platform', 'pair_type', 'family']).orbit_pair_id.nunique().gt(1).any()
    platforms = sorted(p for p in pairs.platform.unique() if '__' not in p)
    counts = pairs.groupby(['platform', 'pair_type', 'family', 'orbit_pair_id']).size()
    groups = [dict(zip(GROUP_KEYS, (p, kind, family, pair, role)),
                   catalogue_pairs=int(counts.get((p, kind, family, pair), 0)))
              for kind, family, pair in COMPARISONS[tile]
              for p in platforms for role in ['vv', 'vh']]
    if pilot:
        groups = groups[:1]
    identity = dict(tile_id=tile, response=response, source=sha(Path(__file__)), q1_contract=qhash,
                    geometry_contract=sha(geometry/'contract.json'),
                    geometry_files=geometry_hashes, pairs=sha(q1/'pairs.csv'),
                    block_receipts=block_hashes, grid=qc['grid'],
                    comparisons=COMPARISONS[tile], lia_bin_edges=EDGES.tolist())
    frozen = out/'contract.json'
    if frozen.exists():
        assert json.loads(frozen.read_text()) == json.loads(json.dumps(identity)), 'Different frozen inputs'
    else:
        write_json(frozen, identity)
    identity_hash = sha(frozen)
    summaries, bins = [], []
    for group in groups:
        stem = '_'.join(str(group[k]) for k in GROUP_KEYS)
        folder = out/stem
        folder.mkdir(exist_ok=True)
        done = folder/'done.json'
        if done.exists():
            receipt = json.loads(done.read_text())
            assert receipt['passed'] and receipt['contract_sha256'] == identity_hash
            assert all(sha(folder/name) == checksum for name, checksum in receipt['files'].items())
        else:
            group_start = time.monotonic()
            table, binned, checks = analyze_group(q1, tracks, blocks, group, split, response)
            table.insert(0, 'tile_id', tile)
            binned.insert(0, 'tile_id', tile)
            table.to_csv(folder/'association.csv', index=False)
            binned.to_csv(folder/'lia_bins.csv', index=False)
            receipt = dict(passed=True, contract_sha256=identity_hash, **checks,
                           elapsed_seconds=time.monotonic()-group_start,
                           peak_process_rss_bytes=peak_rss(),
                           files={name: sha(folder/name) for name in ['association.csv', 'lia_bins.csv']})
            write_json(done, receipt)
        summaries.append(pd.read_csv(folder/'association.csv'))
        bins.append(pd.read_csv(folder/'lia_bins.csv'))
        print(json.dumps(dict(group=stem, eligible_pixels=receipt['eligible_pixels'],
                              common_pixels=receipt['common_pixels'],
                              elapsed_seconds=receipt['elapsed_seconds'])), flush=True)
    summary = pd.concat(summaries, ignore_index=True)
    binned = pd.concat(bins, ignore_index=True)
    assert len(summary) == 2*len(groups) and len(binned) == 18*18*len(groups)
    summary.to_csv(out/'association_summary.csv', index=False)
    binned.to_csv(out/'lia_binned_summary.csv', index=False)
    write_json(out/'acceptance.json', dict(passed=True, pilot=pilot, tile_id=tile, response=response,
        groups=len(groups), association_rows=len(summary), bin_rows=len(binned),
        contract_sha256=identity_hash, elapsed_seconds=time.monotonic()-started,
        peak_process_rss_bytes=peak_rss(),
        files={name: sha(out/name) for name in ['association_summary.csv', 'lia_binned_summary.csv']},
        validation='Frozen block receipts; CRC of loaded NPZ members; abs_mean_diff identity; qualified-pixel and bin-count reconciliation. A_delta additionally requires finite, nonnegative values and mean_abs_diff >= abs_mean_diff within 8*float64_eps*n_pairs*max(1,mean_abs_diff,abs_mean_diff). Whole NPZ files were not rehashed.',
        interpretation='Descriptive spatial associations with fixed track geometry; no causal attribution or independent-pixel significance test.'))


def analyze_group(q1, tracks, blocks, group, split, response='abs_mean_diff'):
    left, right = group['orbit_pair_id'].split('_')
    a = tracks[('ASC' if left[0] == 'A' else 'DESC')+left[1:]]
    b = tracks[('ASC' if right[0] == 'A' else 'DESC')+right[1:]]
    parts = [[], [], []]
    counts = np.zeros((18, 18), dtype=np.int64)
    signed_sum, absolute_sum = np.zeros((18, 18)), np.zeros((18, 18))
    amplitude_sum = np.zeros((18, 18)) if response == 'mean_abs_diff' else None
    eligible = common = 0
    sources = []
    filename = '_'.join(str(group[k]) for k in ['platform', 'pair_type', 'family'])
    filename += ('_'+group['orbit_pair_id'] if split else '')+'_'+group['role']+'.npz'
    if group['catalogue_pairs']:
        for (by, bx), block in blocks.items():
            with np.load(q1/f'y{by}_x{bx}'/filename) as stored:
                mu, n, absolute = stored['mean_diff'], stored['n_pairs'], stored['abs_mean_diff']
                target = stored['mean_abs_diff'] if response == 'mean_abs_diff' else absolute
            h, w = block['shape']
            assert mu.shape == n.shape == absolute.shape == (h*w,)
            np.testing.assert_allclose(absolute, np.abs(mu), rtol=0, atol=0, equal_nan=True)
            selected = (n >= 2) & np.isfinite(mu)
            if response == 'mean_abs_diff':
                assert target.shape == mu.shape
                amplitude = target[selected]
                assert np.isfinite(amplitude).all() and (amplitude >= 0).all()
                # Allow float64 accumulation roundoff in the triangle inequality.
                tolerance = 8*np.finfo(np.float64).eps*n[selected]*np.maximum(1., np.maximum(amplitude, absolute[selected]))
                assert (amplitude >= absolute[selected]-tolerance).all()
            expected = [r['qualified_pixels'] for r in block['summaries']
                        if all(r[k] == group[k] for k in ['platform', 'pair_type', 'family', 'role'])
                        and r.get('orbit_pair_id', group['orbit_pair_id']) == group['orbit_pair_id']]
            assert len(expected) == 1 and int(selected.sum()) == expected[0]
            eligible += expected[0]
            region = np.s_[by*512:by*512+h, bx*512:bx*512+w]
            al, bl = a['lia'][region].ravel(), b['lia'][region].ravel()
            af, bf = a['anf'][region].ravel(), b['anf'][region].ravel()
            selected &= a['valid'][region].ravel() & b['valid'][region].ravel()
            selected &= np.isfinite(af) & np.isfinite(bf) & (af > 0) & (bf > 0)
            used = int(selected.sum())
            common += used
            x, y, values = al[selected], bl[selected], mu[selected]
            parts[0].append(np.abs(x.astype(float)-y))
            parts[1].append(np.abs(af[selected].astype(float)-bf[selected]))
            parts[2].append(target[selected])
            counts += np.histogram2d(x, y, bins=(EDGES, EDGES))[0].astype(np.int64)
            signed_sum += np.histogram2d(x, y, bins=(EDGES, EDGES), weights=values)[0]
            absolute_sum += np.histogram2d(x, y, bins=(EDGES, EDGES), weights=np.abs(values))[0]
            if response == 'mean_abs_diff':
                amplitude_sum += np.histogram2d(x, y, bins=(EDGES, EDGES), weights=target[selected])[0]
            sources.append(dict(path=f'y{by}_x{bx}/{filename}', frozen_sha256=block['files'][filename]))
    vectors = [np.concatenate(p) if p else np.array([]) for p in parts]
    del parts
    assert int(counts.sum()) == common and all(len(v) == common for v in vectors)
    rows = []
    for predictor, values, unit in zip(['abs_delta_lia', 'abs_delta_anf'], vectors[:2], ['degree', 'native_linear']):
        status = 'ok'
        if not group['catalogue_pairs']:
            status = 'no_catalogue_pairs'
        elif common == 0:
            status = 'no_common_support'
        elif common < 2:
            status = 'insufficient_common_support'
        elif np.ptp(values) == 0 or np.ptp(vectors[2]) == 0:
            status = 'constant_input'
        rho = float(spearmanr(values, vectors[2]).statistic) if status == 'ok' else None
        rows.append(dict(group, predictor=predictor, predictor_unit=unit, response=response,
                         response_unit='dB', eligible_pixels=eligible, common_pixels=common,
                         excluded_geometry_pixels=eligible-common, rho=rho, status=status))
    binned = [dict(group, lia1_lower=EDGES[i], lia1_upper=EDGES[i+1],
                   lia2_lower=EDGES[j], lia2_upper=EDGES[j+1], count=int(counts[i, j]),
                   mean_signed_mu=float(signed_sum[i, j]/counts[i, j]) if counts[i, j] else None,
                   mean_abs_mu=float(absolute_sum[i, j]/counts[i, j]) if counts[i, j] else None)
              for i in range(18) for j in range(18)]
    if response == 'mean_abs_diff':
        for row, total in zip(binned, amplitude_sum.ravel()):
            row['mean_A_delta'] = float(total/row['count']) if row['count'] else None
    return pd.DataFrame(rows), pd.DataFrame(binned), dict(
        eligible_pixels=eligible, common_pixels=common, checked_blocks=len(sources),
        source_files=sources, bin_count=int(counts.sum()))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False))
    temporary.replace(path)


def peak_rss():
    if sys.platform == 'win32':
        return None
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024


if __name__ == '__main__':
    main()
