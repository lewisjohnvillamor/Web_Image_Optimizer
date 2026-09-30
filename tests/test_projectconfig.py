"""Project config: the thing that makes automation short and reproducible.
Wrong behaviour here silently changes everyone's output, so it is tested
hard - especially the search, which must not capture unrelated projects."""
import json
import os
import sys

import pytest

from image_optimizer import projectconfig as pc
from image_optimizer.cli import main


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'proj'
    (root / 'src' / 'deep').mkdir(parents=True)
    (root / '.git').mkdir()
    return root


# --------------------------------------------------------------------------
# Finding it
# --------------------------------------------------------------------------

def test_found_in_the_same_directory(project):
    (project / 'image-optimizer.toml').write_text('effort = 5\n')
    assert pc.find_config(str(project)) == str(project / 'image-optimizer.toml')


def test_found_by_walking_up_from_a_subdirectory(project):
    (project / '.image-optimizer.json').write_text('{"effort": 5}')
    found = pc.find_config(str(project / 'src' / 'deep'))
    assert found == str(project / '.image-optimizer.json')


def test_a_file_path_searches_from_its_folder(project):
    (project / 'image-optimizer.toml').write_text('effort = 5\n')
    image = project / 'src' / 'a.png'
    image.write_bytes(b'')
    assert pc.find_config(str(image)) == str(project / 'image-optimizer.toml')


def test_the_search_stops_at_the_repository_root(tmp_path):
    """A config outside the project must not leak in."""
    (tmp_path / 'image-optimizer.toml').write_text('effort = 6\n')
    inner = tmp_path / 'proj' / 'src'
    inner.mkdir(parents=True)
    (tmp_path / 'proj' / '.git').mkdir()
    assert pc.find_config(str(inner)) is None


def test_no_config_anywhere_is_not_an_error(project):
    assert pc.find_config(str(project)) is None


def test_an_unrelated_pyproject_does_not_capture_the_search(project):
    (project / 'pyproject.toml').write_text('[project]\nname = "something-else"\n')
    assert pc.find_config(str(project)) is None


@pytest.mark.skipif(sys.version_info < (3, 11), reason='needs tomllib')
def test_a_pyproject_with_our_table_is_used(project):
    (project / 'pyproject.toml').write_text(
        '[project]\nname = "site"\n\n[tool.image-optimizer]\neffort = 6\n')
    found = pc.find_config(str(project))
    assert found == str(project / 'pyproject.toml')
    settings, _ = pc.load(found)
    assert settings['effort'] == 6


def test_named_files_win_over_pyproject(project):
    (project / 'pyproject.toml').write_text('[tool.image-optimizer]\neffort = 6\n')
    (project / 'image-optimizer.toml').write_text('effort = 2\n')
    assert pc.find_config(str(project)).endswith('image-optimizer.toml')


# --------------------------------------------------------------------------
# Reading it
# --------------------------------------------------------------------------

def test_json_config_loads(project):
    path = project / '.image-optimizer.json'
    path.write_text(json.dumps({'effort': 6, 'widths': [800, 400],
                                'exclude': ['*.gif'], 'base_url': '/img'}))
    settings, run = pc.load(str(path))
    assert settings['effort'] == 6
    assert settings['widths'] == (800, 400)          # coerced to a tuple
    assert settings['exclude'] == ('*.gif',)
    assert run['base_url'] == '/img'                 # run option, not a setting


@pytest.mark.skipif(sys.version_info < (3, 11), reason='needs tomllib')
def test_toml_config_loads(project):
    path = project / 'image-optimizer.toml'
    path.write_text('output_format = "webp"\nwidths = [800]\nworkers = 2\n')
    settings, run = pc.load(str(path))
    assert settings['output_format'] == 'webp' and settings['widths'] == (800,)
    assert run['workers'] == 2


def test_hyphenated_keys_are_accepted(project):
    path = project / '.image-optimizer.json'
    path.write_text('{"output-format": "webp", "skip-existing": true}')
    settings, _ = pc.load(str(path))
    assert settings['output_format'] == 'webp' and settings['skip_existing'] is True


def test_an_unknown_key_is_reported_not_ignored(project):
    """Silently dropping a typo would mean a setting that never applies."""
    path = project / '.image-optimizer.json'
    path.write_text('{"qualty": 80}')
    with pytest.raises(pc.ConfigError) as exc:
        pc.load(str(path))
    assert 'qualty' in str(exc.value)


def test_broken_json_says_so(project):
    path = project / '.image-optimizer.json'
    path.write_text('{not json')
    with pytest.raises(pc.ConfigError):
        pc.load(str(path))


# --------------------------------------------------------------------------
# Scaffolding
# --------------------------------------------------------------------------

def test_scaffold_writes_a_usable_config(project):
    path = pc.scaffold(str(project))
    assert os.path.exists(path)
    settings, run = pc.load(path)          # the template must actually parse
    assert settings and 'base_url' in run


def test_scaffold_refuses_to_clobber(project):
    pc.scaffold(str(project))
    with pytest.raises(pc.ConfigError):
        pc.scaffold(str(project))


# --------------------------------------------------------------------------
# Through the CLI
# --------------------------------------------------------------------------

def test_version_flag(capsys):
    assert main(['--version']) == 0
    assert 'image-optimizer' in capsys.readouterr().out


def test_list_settings_names_real_fields(capsys):
    assert main(['--list-settings']) == 0
    printed = capsys.readouterr().out
    assert 'output_format' in printed and 'base_url' in printed


def test_config_changes_the_run(sample_tree, tmp_path):
    cfg = tmp_path / '.image-optimizer.json'
    cfg.write_text(json.dumps({'output_format': 'webp', 'exclude': ['*.png']}))
    out = tmp_path / 'out'
    assert main([str(sample_tree), str(out), '--config', str(cfg), '--quiet']) == 0
    assert (out / 'photo.webp').exists()
    assert not (out / 'logo.webp').exists()        # excluded by the config


def test_flags_still_beat_the_config(sample_tree, tmp_path):
    cfg = tmp_path / '.image-optimizer.json'
    cfg.write_text(json.dumps({'output_format': 'png'}))
    out = tmp_path / 'out'
    main([str(sample_tree), str(out), '--config', str(cfg), '-f', 'webp', '--quiet'])
    assert (out / 'photo.webp').exists() and not (out / 'photo.png').exists()


def test_no_config_ignores_a_present_file(sample_tree, tmp_path):
    (sample_tree / '.image-optimizer.json').write_text('{"exclude": ["*"]}')
    out = tmp_path / 'out'
    assert main([str(sample_tree), str(out), '-f', 'webp', '--no-config',
                 '--quiet']) == 0
    assert (out / 'photo.webp').exists()


def test_a_missing_named_config_is_an_error(sample_tree, tmp_path):
    with pytest.raises(SystemExit):
        main([str(sample_tree), str(tmp_path / 'out'), '--config',
              str(tmp_path / 'nope.toml')])


def test_a_bad_config_exits_two_without_running(sample_tree, tmp_path, capsys):
    cfg = tmp_path / 'bad.json'
    cfg.write_text('{"nonsense_key": 1}')
    out = tmp_path / 'out'
    assert main([str(sample_tree), str(out), '--config', str(cfg)]) == 2
    assert 'nonsense_key' in capsys.readouterr().err
    assert not out.exists()


def test_fingerprint_tracks_changes(tmp_path):
    from image_optimizer.cli import _fingerprint
    target = tmp_path / 'a.txt'
    target.write_text('one')
    before = _fingerprint([str(target)])
    target.write_text('one and a bit more')
    assert _fingerprint([str(target)]) != before
    assert _fingerprint([str(tmp_path / 'missing')]) == {}
