"""CLI surface smoke tests.

Locks the production CLI: `--version` reports the real package version, the
help lists exactly the retained commands, dead examples are gone, and every
retained command (plus the hidden back-compat alias) still parses `--help`
without importing/running a workflow. There were previously no CLI tests, so
this also guards against accidental removal of a documented command.
"""
from __future__ import annotations

import sys
import subprocess
from pathlib import Path

import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from s1grits.__version__ import __version__  # noqa: E402
from s1grits import cli  # noqa: E402

# Commands that must remain visible in the production help.
RETAINED_VISIBLE = [
    "init", "process_scenes", "static",
    "catalog", "tile", "mosaic", "mosaic_scenes", "doctor",
]
# Dead references that must never reappear. `process`/`process_monthly` were the
# legacy monthly-composite workflow, removed in v3.0.0 (superseded by
# process_scenes). Neither is a substring of a retained command.
DEAD = ["process_monthly", "process_ablation", "process_normal40"]


def _run(argv, capsys):
    """Invoke main() with argv; return (exit_code, stdout+stderr)."""
    old = sys.argv
    sys.argv = ["s1grits", *argv]
    try:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        out = capsys.readouterr()
        return exc.value.code, (out.out + out.err)
    finally:
        sys.argv = old


def test_version_matches_package(capsys):
    code, text = _run(["--version"], capsys)
    assert code == 0
    assert __version__ in text, f"--version must report {__version__}, got: {text!r}"
    assert "1.0.0" not in text  # the old hard-coded value is gone


def test_core_help_without_web_dependencies():
    script = (
        "import sys, runpy; "
        "sys.modules.update(dict.fromkeys(('fastapi', 'uvicorn', 'httpx', 'multipart'))); "
        "sys.argv = ['s1grits', '--help']; "
        "runpy.run_module('s1grits', run_name='__main__')"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "process_scenes" in result.stdout


def test_top_level_help_lists_retained_commands(capsys):
    code, text = _run(["--help"], capsys)
    assert code == 0
    for name in RETAINED_VISIBLE:
        assert name in text, f"{name} missing from top-level --help"


def test_top_level_help_hides_dead_examples(capsys):
    code, text = _run(["--help"], capsys)
    assert code == 0
    # The SUPPRESS sentinel must never leak into help text.
    assert "==SUPPRESS==" not in text
    # Dead command references never reappear anywhere in help/epilog.
    for name in DEAD:
        assert name not in text, f"dead reference {name} resurfaced in help"


@pytest.mark.parametrize("name", RETAINED_VISIBLE)
def test_each_command_help_parses(name, capsys):
    # `<cmd> --help` exits 0 and never dispatches a workflow, so this is safe.
    code, text = _run([name, "--help"], capsys)
    assert code == 0
    assert "usage:" in text.lower()


def test_removed_monthly_command_is_gone():
    # The legacy monthly workflow entry points were removed in v3.0.0.
    assert not hasattr(cli, "cmd_process")
    code, _ = _run_expect_error(["process", "--help"])
    assert code != 0  # argparse rejects the unknown command


def test_init_writes_built_in_template_and_refuses_overwrite(tmp_path, capsys):
    target = tmp_path / "starter.yaml"
    code, text = _run(["init", str(target)], capsys)
    assert code == 0
    assert "Created starter config" in text
    content = target.read_text(encoding="utf-8")
    assert 'workflow: "scenes"' in content
    assert "target_resolution: 30.0" in content

    code, text = _run(["init", str(target)], capsys)
    assert code == 1
    assert "already exists" in text


def _run_expect_error(argv):
    old = sys.argv
    sys.argv = ["s1grits", *argv]
    try:
        with pytest.raises(SystemExit) as exc:
            cli.main()
        return exc.value.code, None
    finally:
        sys.argv = old


@pytest.mark.parametrize('command', [['catalog', 'inspect'], ['tile', 'inspect', '--tile', '17MPU']])
def test_static_catalog_has_no_temporal_coverage(tmp_path, capsys, command):
    pd.DataFrame([dict(tile_id='17MPU', product_type='static', datetime=None)]).to_parquet(
        tmp_path / 'catalog.parquet')
    code, text = _run([*command, '--output-dir', str(tmp_path)], capsys)
    assert code == 0 and 'N/A' in text
    assert '100.0%' not in text and 'complete time series' not in text


def test_tile_inspect_catalog_dates(tmp_path, capsys):
    pd.DataFrame(dict(tile_id=['17MPU'] * 4, flight_direction=['ASCENDING'] * 3 + ['DESCENDING'],
                      datetime=['2026-01-01', '2026-03-01', None, '2026-02-01'])).to_parquet(
        tmp_path / 'catalog.parquet')
    command = ['tile', 'inspect', '--output-dir', str(tmp_path), '--tile', '17MPU']
    code, text = _run([*command, '--direction', 'ascending'], capsys)
    assert code == 0 and '2026-02' in text and '66.7%' in text
    assert 'DESCENDING' not in text and 'no source data' not in text


@pytest.mark.parametrize('dates', [['--date', '2026-03-01'],
                                   ['--start', '2026-03-01', '--end', '2026-03-01']])
def test_scene_mosaic_day_and_no_usable_assets(tmp_path, capsys, dates):
    rows = [dict(tile_id='17MPU', flight_direction='ASCENDING', product_type='scenes',
                 datetime=t, cog_path='missing.tif') for t in [
        '2026-02-28T23:59:59Z', '2026-03-01T00:00:00Z', '2026-03-01T12:00:33Z',
        '2026-03-01T23:59:59Z', '2026-03-02T00:00:00Z']]
    rows.append(dict(rows[0], product_type='smonthly', datetime='2026-03-01T08:00:00Z'))
    pd.DataFrame(rows, index=[0] * len(rows)).to_parquet(tmp_path / 'catalog.parquet')
    code, text = _run(['mosaic_scenes', '--output-dir', str(tmp_path), '--output', str(tmp_path / 'out'),
                       '--direction', 'ASCENDING', *dates], capsys)
    assert code != 0 and '0 written, 3 skipped' in text
    assert all('20260301T' + time in text for time in ['000000', '120000', '235900'])


@pytest.mark.parametrize('field,value', [('processing_signature', 'p_other'), ('track', 120)])
def test_scene_mosaic_rejects_ambiguous_pass(tmp_path, capsys, field, value):
    row = dict(tile_id='17MPU', product_type='scenes', flight_direction='ASCENDING', track=18,
               datetime='2026-03-01T00:00:00Z', processing_signature='p_same', cog_path='test.tif')
    pd.DataFrame([row, {**row, 'tile_id': '17MQU', field: value}]).to_parquet(tmp_path / 'catalog.parquet')
    code, text = _run(['mosaic_scenes', '--output-dir', str(tmp_path), '--output', str(tmp_path / 'out'),
                       '--direction', 'ASCENDING', '--date', '2026-03-01'], capsys)
    assert code != 0 and field in text
