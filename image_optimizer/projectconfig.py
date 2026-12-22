"""Project-local configuration, so automation does not live in shell history.

A team automating this wants the settings committed next to the project, not
retyped as eight flags in every script and not living in one person's home
directory where the GUI put them. This finds a config file by walking up from
the working directory, the way linters and formatters do, so the command in a
Makefile or a pre-commit hook stays short and everyone gets identical output.

Precedence, lowest to highest: built-in defaults, the user's saved config,
the project file, then explicit command-line flags.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

# Checked in this order in each directory on the way up.
CONFIG_NAMES: Tuple[str, ...] = (
    'image-optimizer.toml',
    '.image-optimizer.toml',
    '.image-optimizer.json',
)
PYPROJECT = 'pyproject.toml'
PYPROJECT_TABLE = 'image-optimizer'

# Keys accepted in a project file that are not encoder settings.
RUN_KEYS = ('output', 'base_url', 'sizes', 'workers', 'markup', 'json', 'csv', 'html')


class ConfigError(RuntimeError):
    """A config file exists but could not be used."""


def _load_toml(path: str) -> Dict[str, Any]:
    try:
        import tomllib          # Python 3.11+
    except ImportError:
        try:
            import tomli as tomllib   # type: ignore[no-redef]
        except ImportError:
            raise ConfigError(
                f'{os.path.basename(path)} needs TOML support: either run on '
                'Python 3.11+ or `pip install tomli`. A .image-optimizer.json '
                'file works on every version.')
    with open(path, 'rb') as fh:
        return tomllib.load(fh)


def _read(path: str) -> Dict[str, Any]:
    """Parse one config file into a flat settings mapping."""
    name = os.path.basename(path)
    if name.endswith('.json'):
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ConfigError(f'{name} is not valid JSON: {exc}') from None
    else:
        data = _load_toml(path)
        if name == PYPROJECT:
            data = (data.get('tool') or {}).get(PYPROJECT_TABLE) or {}

    if not isinstance(data, dict):
        raise ConfigError(f'{name} must contain a table of settings')
    # Both a bare table and a [image-optimizer] / "image-optimizer" section work.
    inner = data.get(PYPROJECT_TABLE)
    if isinstance(inner, dict):
        data = inner
    return {str(k).replace('-', '_'): v for k, v in data.items()}


def find_config(start: Optional[str] = None,
                stop_at_git_root: bool = True) -> Optional[str]:
    """Nearest config file, searching upward. None when there is none.

    A pyproject.toml only counts when it actually carries the tool's table,
    so an unrelated Python project does not silently capture the search.
    """
    directory = os.path.abspath(start or os.getcwd())
    if os.path.isfile(directory):
        directory = os.path.dirname(directory)

    while True:
        for name in CONFIG_NAMES:
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate):
                return candidate
        pyproject = os.path.join(directory, PYPROJECT)
        if os.path.isfile(pyproject):
            try:
                if _read(pyproject):
                    return pyproject
            except ConfigError:
                pass        # unreadable pyproject is not our problem; keep walking
        if stop_at_git_root and os.path.isdir(os.path.join(directory, '.git')):
            return None
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def load(path: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Read a config file into (encoder settings, run options)."""
    from .engine import OptimizeSettings

    raw = _read(path)
    known = set(OptimizeSettings.__dataclass_fields__)
    settings: Dict[str, Any] = {}
    run: Dict[str, Any] = {}
    unknown: List[str] = []
    for key, value in raw.items():
        if key in known:
            settings[key] = value
        elif key in RUN_KEYS:
            run[key] = value
        else:
            unknown.append(key)
    if unknown:
        raise ConfigError(
            f'{os.path.basename(path)}: unknown setting(s) '
            f'{", ".join(sorted(unknown))}. Run `image-optimizer --list-settings` '
            'to see what is accepted.')
    if 'widths' in settings and settings['widths'] is not None:
        settings['widths'] = tuple(int(w) for w in settings['widths'])
    if 'exclude' in settings and settings['exclude'] is not None:
        settings['exclude'] = tuple(str(x) for x in settings['exclude'])
    return settings, run


TEMPLATE = '''# Committed next to the project so every run - yours, a teammate's, CI -
# produces identical output from one short command:
#
#     image-optimizer ./src/images ./dist/images
#
# Command-line flags still win over anything set here.

output_format = "auto"      # auto | webp | avif | jpeg | png
mode = "smart"              # smart | fixed | lossless
target = "balanced"         # maximum | high | balanced | small
effort = 4                  # 0-6, encoder CPU budget

# Responsive sizes to emit alongside the full-size image.
widths = [1600, 1200, 800, 400]

# Paths to leave alone, relative to the source folder.
exclude = ["icons/*", "*.gif"]

skip_existing = true        # incremental rebuilds
recursive = true

# URL prefix used in the generated <picture> markup.
base_url = "/assets/img"
sizes = "100vw"
'''


def scaffold(directory: str, name: str = 'image-optimizer.toml') -> str:
    """Write a starter config. Refuses to clobber an existing one."""
    path = os.path.join(os.path.abspath(directory), name)
    if os.path.exists(path):
        raise ConfigError(f'{name} already exists here - delete it first if you '
                          'want a fresh one.')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(TEMPLATE)
    return path
