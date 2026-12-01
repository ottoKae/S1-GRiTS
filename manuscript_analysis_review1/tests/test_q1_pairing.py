import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from q1_pairing import build_pairs, pairing_checks


def test_identity_groups_phases_and_year_boundary():
    rows = []
    for platform in ["Sentinel-1A", "Sentinel-1B"]:
        for direction, orbit, offset in [("ASC", 18, 0), ("DESC", 40, 1)]:
            for day in [0, 12, 24, 36]:
                t = pd.Timestamp("2017-12-30T00:00:00Z") + pd.Timedelta(days=day + offset)
                rows.append({"event_array_index": len(rows), "event_id": f"{platform}-{direction}-{day}",
                             "event_time_utc": t.isoformat(), "platform": platform,
                             "direction": direction, "relative_orbit": orbit})
    events = pd.DataFrame(rows)
    pairs = build_pairs(events)
    assert pairing_checks(events, pairs)["passed"]
    primary = pairs[pairs.family == "nonshared_phase0"]
    assert len(primary) == 8
    phase1 = pairs[pairs.family == "nonshared_phase1"]
    assert len(phase1) == 4
    assert (primary.left_event_id.str.rsplit("-", n=1).str[-1].isin(["0", "24"])).all()
    assert (phase1.left_event_id.str.rsplit("-", n=1).str[-1] == "12").all()
    assert pairs[pairs.family == "cross"].orbit_pair_id.eq("A018_D040").all()
    assert pairs.cross_year_pair.any()
    assert pairs[pairs.cross_year_pair].year.eq(-1).all()
    assert set(pairs.domain_id) == {"archive_S1A", "archive_S1B"}


def test_lag_tolerance_is_seconds_not_rounding_to_days():
    events = pd.DataFrame([
        {"event_array_index": i, "event_id": str(i), "event_time_utc": timestamp,
         "platform": "Sentinel-1A", "direction": "ASC", "relative_orbit": 18}
        for i, timestamp in enumerate(["2017-01-01T00:00:00Z", "2017-01-13T00:00:02Z", "2017-01-25T00:00:05Z"])
    ])
    pairs = build_pairs(events, 2)
    assert len(pairs[pairs.family == "adjacent"]) == 1
    assert pairs.lag_seconds.eq(12 * 86400 + 2).all()
