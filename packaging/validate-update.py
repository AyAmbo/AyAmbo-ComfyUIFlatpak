"""Runs under the candidate interpreter, with the selected profile on sys.path."""
import importlib.metadata as metadata
from contextlib import closing
import os
from pathlib import Path
import site
import sqlite3
import sys

from packaging.requirements import InvalidRequirement, Requirement


def requirement_files(root):
    """Use the same file set for preflight checks and extension installation."""
    skip = {'.git', '__pycache__', '.cache', 'venv', '.venv', 'env'}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip and not d.endswith('.disabled')]
        path = Path(folder)
        if len(path.relative_to(root).parts) >= 4:
            dirs.clear()
        for name in sorted(names):
            if name.lower().startswith('requirements') and name.lower().endswith('.txt'):
                yield path / name


def check_requirement(req, source, optional=False):
    if req.marker and not req.marker.evaluate():
        return
    try:
        installed = metadata.version(req.name)
    except metadata.PackageNotFoundError:
        if optional:
            return  # The normal extension installer handles missing packages.
        raise
    if not req.specifier.contains(installed, prereleases=True):
        raise RuntimeError(f'{source} needs {req}, found {installed}')


def validate(slot, data):
    if not site.ENABLE_USER_SITE:
        raise RuntimeError('Profile Python packages are not visible')
    for name in ('constraints.txt', 'requirements.txt'):
        for line in (slot / name).read_text().splitlines():
            check_requirement(Requirement(line), name)

    for path in requirement_files(data / 'custom_nodes'):
        if path.is_symlink() or not path.is_file():
            continue
        for line in path.read_text(errors='replace').splitlines():
            try:
                req = Requirement(line.split('#', 1)[0].strip())
            except InvalidRequirement:
                continue  # Ignore pip options, comments and non-index requirements.
            check_requirement(req, path, optional=True)

    import torch
    if not Path(torch.__file__).is_relative_to('/app'):
        raise RuntimeError('An extension shadows the bundled torch package')
    if torch.cuda.is_available():
        from comfy_kitchen.backends import cuda
        if not cuda._EXT_AVAILABLE:
            raise RuntimeError(f'Kitchen CUDA backend unavailable: {cuda._EXT_ERROR}')

    # Migrate the backup without starting an asset scan against the empty test profile.
    from comfy.cli_args import args
    args.database_url = 'sqlite:///' + str(slot / 'comfyui.db')
    from alembic.script import ScriptDirectory
    from app.database.db import get_alembic_config, init_db
    init_db()
    expected = ScriptDirectory.from_config(get_alembic_config()).get_current_head()
    with closing(sqlite3.connect((slot / 'comfyui.db').as_uri() + '?mode=ro', uri=True)) as db:
        if not expected or db.execute('SELECT version_num FROM alembic_version').fetchall() != [(expected,)]:
            raise RuntimeError(f'Asset catalog did not reach expected revision {expected}')


if __name__ == '__main__':
    if sys.argv[1] == '--list-requirements':
        for file in requirement_files(Path(sys.argv[2])):
            print(file, end='\0')
    else:
        validate(Path(sys.argv[1]), Path(sys.argv[2]))
