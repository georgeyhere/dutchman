import subprocess
from pathlib import Path

from dutchman.inputs import provenance


ROOT = Path(__file__).resolve().parents[2]


def test_nested_repositories_and_ignored_declared_inputs(tmp_path):
    # Local fixture clones reuse existing history; no test commits or network.
    outer = tmp_path / "outer"
    nested = outer / "dependency"
    subprocess.run(["git", "clone", "--shared", "--quiet", str(ROOT), str(outer)], check=True)
    subprocess.run(["git", "clone", "--shared", "--quiet", str(ROOT), str(nested)], check=True)
    (outer / "README.md").write_text("outer working edit")
    (nested / "README.md").write_text("dependency working edit")
    ignored = outer / "scratch/input.vh"
    ignored.parent.mkdir()
    ignored.write_text("// declared ignored input\n")
    with (outer / ".git/info/exclude").open("a") as stream:
        stream.write("\nscratch/\ndependency/\n")
    records = provenance([outer / "README.md"], [str(outer / "README.md"), str(nested / "README.md"), str(ignored)])
    by_root = {record["root"]: record for record in records}
    assert set(by_root) == {str(outer), str(nested)}
    assert any(item["path"] == "README.md" for item in by_root[str(nested)]["dirty_inputs"])
    assert any(item["status"] == "!!" for item in by_root[str(outer)]["dirty_inputs"])
    assert not any(item["path"].startswith("dependency/") for item in by_root[str(outer)]["dirty_inputs"])
    assert all(record["revision"] for record in records)
