"""deploy/settings.html, the page a site merges deploy/recommended.env with its own settings on.
Its merge logic runs in node; the tests skip without it."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import pytest

from test_settings_files import entries
from waxwing.nltosqlandback import settings

ROOT = Path(__file__).resolve().parent.parent.parent
PAGE = ROOT / "deploy" / "settings.html"
RECOMMENDED = ROOT / "deploy" / "recommended.env"

SITE_ENV = """\
NLSQL_LLM_BASE_URL=https://models.example.com/v1
NLSQL_LLM_MODEL=site-model
NLSQL_LLM_API_KEY=not-a-real-key-123
NLSQL_STRUCTURE_READ=PER_SCHEMA
NLSQL_SCHEMA_TOP_K=12
NLSQL_EMBEDDING_MODEL=site-embedder
"""

SITE_K8S = """\
        env:
        - name: NLSQL_LLM_MODEL
          value: "site-model"
        - name: NLSQL_LLM_CLIENT_KEY_PASSWORD
          valueFrom:
            secretKeyRef:
              name: model-service
              key: password
        - name: NLSQL_EMBEDDING
          value: '{"query": {"prefix": "Instruct: Given a natural-language database query, retrieve the database table most relevant to answering it.\\nQuery:"}, "model": "qwen/qwen3-embedding-8b"}'
        - name: NLSQL_SCHEMA_EMBEDDINGS
          value: "true"
"""

SITE_CONFIGMAP = """\
apiVersion: v1
kind: ConfigMap
data:
  NLSQL_STRUCTURE_READ: per_schema
  NLSQL_LLM_USER_HEADER: "X-User"
  NLSQL_DATA_DICTIONARY: |
    {"schemas": {"table": "meta.schemas"}}
"""


def _logic() -> str:
    found = re.search(r'<script id="merge-logic">(.*?)</script>', PAGE.read_text(encoding="utf-8"), re.S)
    assert found, "settings.html has no merge-logic script"
    return found.group(1)


def _node(body: str, **inputs) -> object:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node isn't installed")
    script = _logic() + "\nconst inputs = " + json.dumps(inputs) + ";\n(async () => {\n" + body + "\n})().catch(e => { console.error(e); process.exit(1); });"
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _merge(theirs: str, choices: Optional[dict] = None, whys: Optional[dict] = None, values: bool = True) -> dict:
    return _node(
        """
        const ours = Merge.parse(inputs.ours), theirs = Merge.parse(inputs.theirs);
        const rows = Merge.compare(ours, theirs);
        const choices = Object.assign(Merge.defaults(rows), inputs.choices);
        const result = Merge.merged(rows, choices);
        console.log(JSON.stringify({
          groups: Object.fromEntries(rows.map(r => [r.name, r.group])),
          env: Merge.envFile(result, "abc1234"),
          k8s: Merge.k8sBlock(result, "abc1234"),
          note: Merge.note(rows, choices, inputs.whys, "abc1234", inputs.values),
        }));
        """,
        ours=RECOMMENDED.read_text(encoding="utf-8"), theirs=theirs, choices=choices or {}, whys=whys or {}, values=values,
    )


def test_the_page_knows_every_replaced_setting():
    found = re.search(r"var REPLACED = (\{.*?\});", _logic(), re.S)
    assert found and json.loads(found.group(1)) == settings.REPLACED


def test_it_reads_recommended_env_as_compose_does_with_each_group_s_reason():
    parsed = _node("const p = Merge.parse(inputs.text); console.log(JSON.stringify(p));", text=RECOMMENDED.read_text(encoding="utf-8"))
    assert {name: s["value"] for name, s in parsed["settings"].items()} == {name: value for _, name, value, _ in entries(RECOMMENDED)}
    assert parsed["settings"]["NLSQL_STRUCTURE_READ"]["reason"].startswith("Read a database's structure")
    assert "The AI Assistant's settings" not in json.dumps(parsed)


def test_it_reads_a_k8s_env_block_and_a_configmap():
    block = _node("console.log(JSON.stringify(Merge.parse(inputs.text).settings));", text=SITE_K8S)
    assert block["NLSQL_LLM_MODEL"]["value"] == "site-model"
    assert block["NLSQL_LLM_CLIENT_KEY_PASSWORD"]["fromSecret"]
    assert "\\nQuery:" in block["NLSQL_EMBEDDING"]["value"]
    configmap = _node("console.log(JSON.stringify(Merge.parse(inputs.text).settings));", text=SITE_CONFIGMAP)
    assert configmap["NLSQL_LLM_USER_HEADER"]["value"] == "X-User"
    assert json.loads(configmap["NLSQL_DATA_DICTIONARY"]["value"]) == {"schemas": {"table": "meta.schemas"}}


def test_settings_land_in_the_right_groups():
    groups = _merge(SITE_ENV)["groups"]
    assert groups["NLSQL_LLM_MODEL"] == "different"
    assert groups["NLSQL_STRUCTURE_READ"] == "different"  # per_schema and PER_SCHEMA are different text
    assert groups["NLSQL_EMBEDDING"] == "ours"
    assert groups["NLSQL_SCHEMA_TOP_K"] == "theirs"
    assert groups["NLSQL_EMBEDDING_MODEL"] == "replaced"
    assert groups["NLSQL_LLM_API_KEY"] == "theirs"


def test_json_in_another_key_order_and_true_written_otherwise_count_as_the_same():
    groups = _merge(SITE_K8S)["groups"]
    assert groups["NLSQL_EMBEDDING"] == "same"


def test_by_default_ours_are_added_the_site_s_own_stay_replaced_ones_go_and_differences_wait():
    merged = _merge(SITE_ENV)
    assert "# NLSQL_LLM_MODEL: not decided yet" in merged["env"] and "# NLSQL_LLM_MODEL: not decided yet" in merged["k8s"]
    assert "Not decided yet: NLSQL_LLM_BASE_URL, NLSQL_LLM_MODEL, NLSQL_STRUCTURE_READ." in merged["note"]
    assert "Added the recommended NLSQL_EMBEDDING=" in merged["note"] and "...." not in merged["note"]
    assert "NLSQL_SCHEMA_TOP_K=12" in merged["env"]
    assert "NLSQL_EMBEDDING_MODEL" not in merged["env"]
    assert merged["note"].startswith("Merged with deploy/recommended.env abc1234.")
    assert "Kept the site's NLSQL_SCHEMA_TOP_K=12, which we don't recommend." in merged["note"]
    assert "Dropped NLSQL_EMBEDDING_MODEL, replaced by NLSQL_EMBEDDING." in merged["note"]


def test_keeping_the_site_s_value_says_why_and_leaving_values_out_drops_them():
    choices, whys = {"NLSQL_LLM_MODEL": "theirs"}, {"NLSQL_LLM_MODEL": "the model service only serves this one"}
    merged = _merge(SITE_ENV, choices, whys)
    assert "NLSQL_LLM_MODEL=site-model" in merged["env"]
    assert ("Kept the site's NLSQL_LLM_MODEL=site-model over the recommended google/gemma-4-31b-it: "
            "the model service only serves this one.") in merged["note"]
    quiet = _merge(SITE_ENV, choices, whys, values=False)["note"]
    assert "Kept the site's NLSQL_LLM_MODEL over the recommended value: the model service only serves this one." in quiet
    assert "site-model" not in quiet and "12" not in quiet.replace("abc1234", "")


def test_keys_never_appear_in_what_it_gives_back():
    for site in (SITE_ENV, SITE_K8S):
        merged = _merge(site)
        for text in (merged["env"], merged["k8s"], merged["note"]):
            assert "not-a-real-key-123" not in text
    merged = _merge(SITE_ENV)
    assert "# NLSQL_LLM_API_KEY: kept where it is now, not shown here" in merged["env"]


def test_the_merged_settings_read_back_the_same_from_either_form(tmp_path):
    choices = {"NLSQL_LLM_BASE_URL": "theirs", "NLSQL_LLM_MODEL": "ours", "NLSQL_STRUCTURE_READ": "theirs"}
    merged = _merge(SITE_ENV + "NLSQL_LLM_USER_HEADER=\nNLSQL_SCHEMA_SOURCE=inspector, catalog\n", choices)
    assert "not decided" not in merged["env"]
    back = _node(
        "console.log(JSON.stringify([Merge.parse(inputs.env).settings, Merge.parse(inputs.k8s).settings]));",
        env=merged["env"], k8s=merged["k8s"],
    )
    from_env = {name: s["value"] for name, s in back[0].items()}
    from_k8s = {name: s["value"] for name, s in back[1].items()}
    assert from_env == from_k8s
    assert from_env["NLSQL_EMBEDDING"] == {name: value for _, name, value, _ in entries(RECOMMENDED)}["NLSQL_EMBEDDING"]
    assert from_env["NLSQL_LLM_USER_HEADER"] == "" and from_env["NLSQL_SCHEMA_SOURCE"] == "inspector, catalog"
    env_file = tmp_path / "merged.env"
    env_file.write_text(merged["env"], encoding="utf-8")
    assert {name: value for _, name, value, _ in entries(env_file)} == from_env


def test_the_note_names_the_recommended_file_by_its_git_hash():
    found = _node(
        "console.log(JSON.stringify(await Merge.blobHash(inputs.text, (a, d) => crypto.subtle.digest(a, d))));",
        text=RECOMMENDED.read_text(encoding="utf-8"),
    )
    expected = subprocess.run(["git", "hash-object", str(RECOMMENDED)], capture_output=True, text=True, check=True).stdout.strip()
    assert found == expected
