"""Prepare isolated Q3 comparison dependencies; never alter production environments."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['python', 'r'])
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    status = {'mode': args.mode, 'started_utc': datetime.now(timezone.utc).isoformat(), 'passed': False}
    env = dict(os.environ, PYTHONNOUSERSITE='1', PIP_DISABLE_PIP_VERSION_CHECK='1')
    try:
        if args.mode == 'python':
            env.update(PROJ_DATA=str(Path(sys.base_prefix) / 'share/proj'),
                       GDAL_DATA=str(Path(sys.base_prefix) / 'share/gdal'))
            target = root / 'python_env'
            if not (target / 'bin/python').exists():
                subprocess.run([sys.executable, '-m', 'venv', '--system-site-packages', str(target)], check=True)
            python = str(target / 'bin/python')
            packages = ['stackstac==0.5.1', 'xcube-core==1.14.1', 'datacube==1.9.22',
                        'odc-stac', 'zarr==3.1.5', 'psutil', 'pytest', 'pyarrow']
            subprocess.run([python, '-m', 'pip', 'install', *packages], env=env, check=True)
            subprocess.run([python, '-m', 'pip', 'freeze'], env=env,
                           stdout=(root / 'python_freeze.txt').open('w'), check=True)
            probe = "import stackstac, xcube, datacube, odc.stac, rasterio, zarr; print('imports passed')"
            subprocess.run([python, '-c', probe], env=env, check=True)
            status['python'] = python
        else:
            archive = root / 'micromamba.tar.bz2'
            binary = root / 'bin/micromamba'
            if not binary.exists():
                urllib.request.urlretrieve('https://micro.mamba.pm/api/micromamba/linux-64/latest', archive)
                with tarfile.open(archive) as tar:
                    member = tar.getmember('bin/micromamba')
                    assert member.isfile()
                    binary.parent.mkdir(exist_ok=True)
                    with tar.extractfile(member) as source, binary.open('wb') as output:
                        shutil.copyfileobj(source, output)
                binary.chmod(0o755)
            env['MAMBA_ROOT_PREFIX'] = str(root / 'mamba')
            subprocess.run([str(binary), 'create', '-y', '-p', str(root / 'r_env'),
                            '-c', 'conda-forge', 'r-base', 'r-gdalcubes', 'r-jsonlite'],
                           env=env, check=True)
            subprocess.run([str(root / 'r_env/bin/Rscript'), '-e',
                            'library(gdalcubes); library(jsonlite); print(packageVersion("gdalcubes"))'],
                           env=env, check=True)
            status['rscript'] = str(root / 'r_env/bin/Rscript')
        status['passed'] = True
    except Exception as error:
        status.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        status['finished_utc'] = datetime.now(timezone.utc).isoformat()
        (root / f'bootstrap_{args.mode}.json').write_text(json.dumps(status, indent=2))


if __name__ == '__main__':
    main()
