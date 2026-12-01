"""Render safe per-tile S1-GRiTS YAML files and a checkpointed wave runner."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shlex
from pathlib import Path, PurePosixPath

import yaml


NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
TILE_RE = re.compile(r"^[0-9]{2}[A-Z]{3}$")
SLICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def require_posix_absolute(value: object, field: str) -> str:
    text = str(value or "")
    path = PurePosixPath(text)
    if not text.startswith("/") or text in {"/", "/home"} or "\n" in text:
        raise ValueError(f"{field} must be a specific absolute POSIX path")
    if ".." in path.parts:
        raise ValueError(f"{field} must not contain '..'")
    return text.rstrip("/")


def require_int(value: object, field: str, low: int, high: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if not low <= result <= high:
        raise ValueError(f"{field} must be between {low} and {high}")
    return result


def validate_spec(raw: dict) -> dict:
    spec = dict(raw)
    spec["execution_mode"] = spec.get("execution_mode", "independent_roots")
    if spec["execution_mode"] not in {"independent_roots", "native_shared_root"}:
        raise ValueError("execution_mode must be independent_roots or native_shared_root")
    name = str(spec.get("name", ""))
    if not NAME_RE.fullmatch(name):
        raise ValueError("name must match [a-z0-9][a-z0-9_-]{0,63}")

    tiles = [str(value) for value in spec.get("tiles", [])]
    if not tiles or any(not TILE_RE.fullmatch(tile) for tile in tiles):
        raise ValueError("tiles must be a non-empty list of five-character MGRS IDs")
    if len(tiles) != len(set(tiles)):
        raise ValueError("tiles contains duplicates")

    waves = [[str(tile) for tile in wave] for wave in spec.get("waves", [])]
    flat = [tile for wave in waves for tile in wave]
    if not waves or any(not wave for wave in waves):
        raise ValueError("waves must contain one or more non-empty tile lists")
    if sorted(flat) != sorted(tiles) or len(flat) != len(set(flat)):
        raise ValueError("every tile must occur exactly once across waves")

    slices = []
    for item in spec.get("time_slices", []):
        label = str(item.get("name", ""))
        if not SLICE_RE.fullmatch(label):
            raise ValueError(f"invalid time slice name: {label!r}")
        years = [require_int(value, f"{label}.years", 2014, 2100) for value in item.get("years", [])]
        months = [require_int(value, f"{label}.months", 1, 12) for value in item.get("months", [])]
        if not years:
            raise ValueError(f"time slice {label!r} has no years")
        if len(years) != len(set(years)) or len(months) != len(set(months)):
            raise ValueError(f"time slice {label!r} contains duplicate years or months")
        entry = {"name": label, "years": sorted(years)}
        if months:
            entry["months"] = sorted(months)
        slices.append(entry)
    if not slices or len({item["name"] for item in slices}) != len(slices):
        raise ValueError("time_slices must contain unique named slices")

    spec.update(
        {
            "name": name,
            "tiles": tiles,
            "waves": waves,
            "time_slices": slices,
            "remote_repo": require_posix_absolute(spec.get("remote_repo"), "remote_repo"),
            "remote_python": require_posix_absolute(spec.get("remote_python"), "remote_python"),
            "remote_config_dir": require_posix_absolute(
                spec.get("remote_config_dir"), "remote_config_dir"
            ),
            "remote_log_dir": require_posix_absolute(
                spec.get("remote_log_dir"), "remote_log_dir"
            ),
            "stage_root": require_posix_absolute(spec.get("stage_root"), "stage_root"),
            "flight_direction": str(spec.get("flight_direction", "ASCENDING")).upper(),
            "polarization": str(spec.get("polarization", "VV+VH")),
            "min_tile_coverage_frac": float(spec.get("min_tile_coverage_frac", 0.20)),
            "target_resolution": float(spec.get("target_resolution", 30.0)),
            "max_download_workers": require_int(
                spec.get("max_download_workers", 4), "max_download_workers", 1, 16
            ),
            "min_free_gb": require_int(spec.get("min_free_gb", 100), "min_free_gb", 1, 100000),
            "include_static": bool(spec.get("include_static", True)),
        }
    )
    if spec["flight_direction"] not in {"ASCENDING", "DESCENDING"}:
        raise ValueError("flight_direction must be ASCENDING or DESCENDING")
    if not 0 < spec["min_tile_coverage_frac"] <= 1:
        raise ValueError("min_tile_coverage_frac must be in (0, 1]")
    if spec["target_resolution"] <= 0:
        raise ValueError("target_resolution must be positive")
    return spec


def render_config(template: dict, spec: dict, tile: str, time_slice: dict, tiles=None) -> dict:
    config = copy.deepcopy(template)
    config["workflow"] = "scenes"
    config.setdefault("metadata", {}).setdefault("product_config", "config/s1grits_products.yaml")
    config["static_layers"] = {
        "run_after_scenes": spec["include_static"],
        "grid_reference": "required",
        "reference_product_type": "smonthly",
        "on_failure": "fail",
    }
    roi = config.setdefault("roi", {})
    roi.update(
        {
            "manual_mgrs_tiles": tiles or [tile],
            "flight_direction": spec["flight_direction"],
            "polarization": spec["polarization"],
            "min_tile_coverage_frac": spec["min_tile_coverage_frac"],
        }
    )
    config["time"] = {key: value for key, value in time_slice.items() if key != "name"}
    output = config.setdefault("output", {})
    output.update(
        {
            "base_dir": spec['stage_root'] if spec['execution_mode'] == 'native_shared_root' else f"{spec['stage_root']}/{tile}",
            "existing_store": "resume",
            "existing_month": "skip",
        }
    )
    output.setdefault("formats", {}).update({"cog": False, "preview": False})
    config.setdefault("preflight", {}).setdefault("disk", {}).update(
        {"mode": "fail", "min_free_gb": spec["min_free_gb"]}
    )
    config["parallel"] = {"enabled": bool(tiles and len(tiles) > 1), "max_workers": len(tiles) if tiles else 1}
    memory = config.setdefault("memory", {})
    memory.update(
        {
            "batch_strategy": "monthly",
            "max_download_workers": spec["max_download_workers"],
            "download_prefetch": False,
            "clear_cache_per_batch": True,
        }
    )
    processing = config.setdefault("processing", {})
    processing.update(
        {
            "spatial_despeckle": False,
            "target_resolution": spec["target_resolution"],
        }
    )
    processing.setdefault("monthly", {}).update(
        {
            "enabled": True,
            "only": True,
            "composite_method": "nanmedian",
            "generate_cog": False,
            "generate_preview": False,
        }
    )
    config.setdefault("logging", {})["log_file"] = (
        f"{spec['remote_log_dir']}/{tile}_{time_slice['name']}_{{timestamp}}.log"
    )
    return config


def q(value: str) -> str:
    return shlex.quote(value)


def render_runner(spec: dict, config_names: dict[tuple[str, str], str]) -> str:
    lines = [
        "#!/usr/bin/env bash",
        "set -Eeuo pipefail",
        "",
        f"repo={q(spec['remote_repo'])}",
        f"python={q(spec['remote_python'])}",
        f"config_dir={q(spec['remote_config_dir'])}",
        f"log_dir={q(spec['remote_log_dir'])}",
        f"stage_root={q(spec['stage_root'])}",
        'summary="$log_dir/runner_summary.log"',
        'checkpoint_dir="$log_dir/checkpoints"',
        'mkdir -p "$log_dir" "$checkpoint_dir" "$stage_root"',
        'exec 9>"$log_dir/runner.lock"',
        'flock -n 9 || { echo "another runner owns this job" >&2; exit 3; }',
        'cd "$repo"',
        'export PYTHONPATH="$repo/src${PYTHONPATH:+:$PYTHONPATH}"',
        "",
        "log() { printf '%s %s\\n' \"$(date --iso-8601=seconds)\" \"$*\" | tee -a \"$summary\"; }",
        "trap 'code=$?; log \"RUNNER EXIT exit=$code line=$LINENO\"; exit $code' ERR",
        "",
        'log "RUN START version=$($python -m s1grits --version)"',
        'df -h "$stage_root" | tee -a "$summary"',
        "",
        "run_tile() {",
        "  local tile=$1 slice cfg marker code digest",
        '  log "TILE START tile=$tile"',
    ]
    lines.append("  for slice in " + " ".join(q(item["name"]) for item in spec["time_slices"]) + "; do")
    lines.extend(
        [
            '    cfg="$config_dir/${tile}_${slice}.yaml"',
            '    marker="$checkpoint_dir/${tile}_${slice}.COMPLETE"',
            '    [[ -f "$cfg" ]] || { log "SLICE FAILED tile=$tile slice=$slice reason=missing_config"; return 2; }',
            '    digest=$(sha256sum "$cfg"); digest=${digest%% *}',
            '    if [[ -f "$marker" ]]; then',
            '      [[ "$(cat "$marker")" == "$digest" ]] || { log "CHECKPOINT HASH MISMATCH tile=$tile slice=$slice"; return 3; }',
            '      log "SLICE SKIP tile=$tile slice=$slice"; continue',
            '    fi',
            '    log "SLICE START tile=$tile slice=$slice config=$cfg"',
            '    if "$python" -m s1grits process_scenes --config "$cfg" --zarr-only; then',
            '      printf "%s\\n" "$digest" > "$marker.pending"; mv "$marker.pending" "$marker"',
            '      log "SLICE COMPLETE tile=$tile slice=$slice"',
            "    else",
            "      code=$?",
            '      log "SLICE FAILED tile=$tile slice=$slice exit=$code"',
            '      return "$code"',
            "    fi",
            "  done",
            '  log "TILE COMPLETE tile=$tile"',
            "}",
            "",
        ]
    )
    for index, wave in enumerate(spec["waves"], start=1):
        if spec['execution_mode'] == 'native_shared_root':
            wave = [f'wave_{index:02d}']
        lines.append(f"log \"WAVE START wave={index} tiles={' '.join(wave)}\"")
        lines.append("pids=()")
        for tile in wave:
            lines.append(f"run_tile {q(tile)} & pids+=(\"$!\")")
        lines.extend(
            [
                "failed=0",
                'for pid in "${pids[@]}"; do if wait "$pid"; then :; else code=$?; if [[ "$failed" == 0 || "$code" == 2 || "$code" == 3 ]]; then failed=$code; fi; fi; done',
                f'if [[ "$failed" -ne 0 ]]; then log "WAVE FAILED wave={index}"; exit "$failed"; fi',
                f'log "WAVE COMPLETE wave={index}"',
                "",
            ]
        )
    lines.extend(
        [
            'log "RUN COMPLETE stage_root=$stage_root"',
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    spec = validate_spec(json.loads(args.spec.read_text(encoding="utf-8")))
    template = yaml.safe_load(args.template.read_text(encoding="utf-8"))
    if not isinstance(template, dict):
        raise ValueError("template must contain a YAML mapping")

    output = args.output_dir.resolve()
    config_dir = output / "configs"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_names: dict[tuple[str, str], str] = {}
    jobs = ([(f'wave_{i:02d}', wave) for i, wave in enumerate(spec['waves'], 1)]
            if spec['execution_mode'] == 'native_shared_root' else [(tile, None) for tile in spec['tiles']])
    for tile, tiles in jobs:
        for time_slice in spec["time_slices"]:
            name = f"{tile}_{time_slice['name']}.yaml"
            config_names[(tile, time_slice["name"])] = name
            config = render_config(template, spec, tile, time_slice, tiles)
            (config_dir / name).write_text(
                yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8"
            )

    runner = output / f"run_{spec['name']}.sh"
    runner.write_text(render_runner(spec, config_names), encoding="utf-8", newline="\n")
    manifest = {
        "spec": spec,
        "template": str(args.template.resolve()),
        "configs": sorted(config_names.values()),
        "runner": runner.name,
        "config_sha256": {name: hashlib.sha256((config_dir/name).read_bytes()).hexdigest() for name in config_names.values()},
        "notes": [
            "Upload configs to remote_config_dir and runner to an approved remote path.",
            "native_shared_root uses one root-locking workflow at a time; independent_roots uses one base per tile.",
            "COMPLETE markers certify successful command exit and config hash, not full scientific acceptance.",
        ],
    }
    (output / "render_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"output": str(output), "configs": len(config_names), "runner": str(runner)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
