"""deploy/recommended.env and dev/settings/*.env, the files each environment's settings come from."""

import re
from pathlib import Path

import pytest

from waxwing.nltosqlandback import settings

ROOT = Path(__file__).resolve().parent.parent.parent
FILES = [ROOT / "deploy" / "recommended.env", *sorted((ROOT / "dev" / "settings").glob("*.env"))]
FILES = [path for path in FILES if not path.name.endswith(".local.env")]


def entries(path):
    """(line number, name, value, the line before) for each setting, read as Docker Compose reads
    them: a double-quoted value may hold \\n, and a single-quoted one is taken as written."""
    lines = path.read_text(encoding="utf-8").splitlines()
    found = []
    for number, line in enumerate(lines):
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line)
        assert match, f"{path.name}:{number + 1} isn't NAME=value"
        name, value = match.groups()
        if value.startswith('"'):
            assert value.endswith('"') and len(value) > 1, f"{path.name}:{number + 1} has no closing quote"
            value = value[1:-1].replace("\\n", "\n")
        elif value.startswith("'"):
            assert value.endswith("'") and len(value) > 1, f"{path.name}:{number + 1} has no closing quote"
            value = value[1:-1]
        found.append((number + 1, name, value, lines[number - 1] if number else ""))
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_each_line_is_a_setting_the_plugin_knows_and_can_read(path):
    for number, name, value, _ in entries(path):
        assert name in settings.KNOWN, f"{path.name}:{number} sets {name}, which isn't a setting"
        setting = settings.ALL[name]
        if value.strip() or setting.kind is str:
            parsed = settings._parse(name, value, setting.kind)
            if setting.check:
                setting.check(name, parsed)


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_each_group_of_settings_says_why(path):
    for number, name, _, before in entries(path):
        assert before.startswith("#") or re.match(r"[A-Z]", before), f"{path.name}:{number} ({name}) has no reason above it"


def test_what_we_recommend_holds_no_secrets():
    names = [name for _, name, _, _ in entries(FILES[0])]
    assert names and not [name for name in names if re.search(r"KEY|PASSWORD|TOKEN|SECRET", name)]


def test_each_environment_sets_a_setting_once():
    for path in FILES:
        names = [name for _, name, _, _ in entries(path)]
        assert len(names) == len(set(names)), path.name
