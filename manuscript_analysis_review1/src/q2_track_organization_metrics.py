"""Annual track-mixing contrasts on a shared 2017--2025 monthly calendar."""
import numpy as np

from q2_annual_fast import month_quantiles


def annual_comparison(mixed, members):
    """Compare monthly dB arrays ``(108, P)`` and ``(K, 108, P)``.

    Common-support outputs have shape ``(9, P)``. R/D and native-support
    outputs have shape ``(K+1, 9, P)``, with the mixture first. Deltas and
    added_months have shape ``(K, 9, P)`` in the supplied member order.
    Spatial/class selection belongs to the caller; NaN denotes missing months.
    """
    series = np.concatenate((np.asarray(mixed)[None], members), axis=0)
    series = np.asarray(series, dtype=float).reshape(len(members) + 1, 9, 12, -1)
    valid = np.isfinite(series)
    common = valid.all(axis=0)
    support, previous = _coverage(common)
    native, _ = _coverage(valid)
    result = {
        'n_common': support['n'], 'n_D_common': support['n_D'],
        'quarters_common': support['quarters'],
        'quarters_D_common': support['quarters_D'],
        'eligible_R': support['eligible_R'], 'eligible_D': support['eligible_D'],
        'native_n': native['n'], 'native_n_D': native['n_D'],
        'native_eligible_R': native['eligible_R'],
        'native_eligible_D': native['eligible_D'],
        'added_months': (valid[0] & ~valid[1:]).sum(axis=2).astype('uint8'),
    }

    # All members use the same months; sorting one series at a time bounds memory.
    ranges, changes = [], []
    for values in series:
        lo, hi = month_quantiles(np.where(common, values, np.nan), [.1, .9])
        ranges.append(np.where(support['eligible_R'], hi - lo, np.nan))
        differences = np.full_like(values, np.nan)
        differences[1:] = values[1:] - values[:-1]
        median, = month_quantiles(np.where(previous, differences, np.nan), [.5])
        changes.append(np.where(support['eligible_D'], median, np.nan))
    result['R'] = np.stack(ranges)
    result['D'] = np.stack(changes)
    result['delta_R'] = result['R'][0] - result['R'][1:]
    result['delta_D'] = result['D'][0] - result['D'][1:]
    return result


def _coverage(valid):
    previous = np.zeros_like(valid)
    previous[..., 1:, :, :] = valid[..., 1:, :, :] & valid[..., :-1, :, :]
    n = valid.sum(axis=-2).astype('uint8')
    nd = previous.sum(axis=-2).astype('uint8')
    quarter_shape = (*valid.shape[:-2], 4, 3, valid.shape[-1])
    q = valid.reshape(quarter_shape).any(axis=-2).sum(axis=-2).astype('uint8')
    qd = previous.reshape(quarter_shape).any(axis=-2).sum(axis=-2).astype('uint8')
    return dict(n=n, n_D=nd, quarters=q, quarters_D=qd,
                eligible_R=(n >= 9) & (q == 4),
                eligible_D=(nd >= 9) & (qd == 4)), previous
