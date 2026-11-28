import json
from pathlib import Path

import pytest

from dutchman import api, diagnostics
from dutchman.model import BuildError
from dutchman.records import read, write
from dutchman.workspace import Workspace


def generate(root):
    workspace = Workspace(root, root / "build", "dev")
    result = api.run(workspace, command="generate", project_name="demo", targets=["xsa"])
    return workspace, result


def test_generation_repeat_updates_request_and_protects_scripts(consumer):
    workspace, first = generate(consumer)
    second = api.run(workspace, command="generate")
    assert first["generation"] == second["generation"]
    prior = workspace.generation()
    third = api.run(workspace, command="generate", profile="release", options={"jobs": 3})
    assert third["generation"] != first["generation"]
    assert read(workspace.generation() / "request.json")["options"] == {"jobs": 3}
    assert prior.is_dir()
    script = workspace.generation() / "project.tcl"
    script.write_text(script.read_text() + "\nerror injected\n")
    with pytest.raises(BuildError, match="modified"):
        api.request(workspace)


def test_reset_options_and_goal_replacement(consumer):
    workspace, _ = generate(consumer)
    api.run(workspace, command="generate", options={"jobs": 7})
    result = api.request(workspace, targets=["project"], reset=True)
    assert result.options == {}
    assert result.targets == ["project"]
    with pytest.raises(BuildError, match="bitstream"):
        api.request(workspace, options={"include_bitstream": 1})


def test_read_only_commands_do_not_create_output(consumer):
    workspace = Workspace(consumer, consumer / "build", "uncreated")
    result = diagnostics.build_plan(workspace, project_name="demo", targets=["xsa"])
    assert result["tool_check"] == "pending"
    assert not workspace.build_root.exists()


def test_clean_retains_lock_and_blocks_recreation_until_release(consumer):
    workspace, _ = generate(consumer)
    with workspace.writer():
        inode = workspace.lock_file.stat().st_ino
        workspace.clean()
        assert not workspace.root.exists()
        assert workspace.lock_file.stat().st_ino == inode
        with pytest.raises(BuildError, match="writer"):
            with Workspace(consumer, workspace.build_root, "dev").writer():
                pytest.fail("second writer entered")
    with workspace.writer():
        assert workspace.lock_file.stat().st_ino == inode


def test_wrong_owner_or_symlink_cannot_delete_source(consumer, tmp_path):
    workspace, _ = generate(consumer)
    owner = read(workspace.root / "owner.json")
    owner["consumer_root"] = str(tmp_path / "somebody-else")
    write(workspace.root / "owner.json", owner)
    with pytest.raises(BuildError):
        with workspace.writer():
            workspace.clean()
    assert (consumer / "dutchman.toml").is_file()
    (consumer / "link").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(BuildError, match="Symlink"):
        Workspace(consumer, consumer / "link", "oops")


def test_uncertain_orphan_blocks_even_if_leader_is_unknown(consumer):
    workspace, _ = generate(consumer)
    write(workspace.root / "state/active.json", {"schema": 1, "status": "starting", "process": None})
    with pytest.raises(BuildError, match="Unreconciled"):
        with workspace.writer():
            pass


def test_callable_clean_locks_and_refuses_nested_escape(consumer, tmp_path):
    workspace, _ = generate(consumer)
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "source.txt"
    marker.write_text("must survive cleanup")
    (workspace.root / "nested").mkdir()
    link = workspace.root / "nested/escape"
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(BuildError, match="escaping symlink"):
        api.clean(workspace)
    assert marker.read_text() == "must survive cleanup"
    link.unlink()
    with workspace.writer():
        with pytest.raises(BuildError, match="writer"):
            api.clean(workspace)
    assert api.clean(workspace)["outcome"] == "cleaned"
    assert workspace.lock_file.is_file()
    assert not workspace.root.exists()


def test_generate_refuses_symlinked_output_tree_before_writing(consumer):
    workspace, _ = generate(consumer)
    (workspace.root / "generated").rename(workspace.root / "saved-generation")
    (workspace.root / "generated").symlink_to(consumer, target_is_directory=True)
    before = sorted(str(p) for p in consumer.iterdir())
    with pytest.raises(BuildError, match="Symlink"):
        api.run(workspace, command="generate")
    assert sorted(str(p) for p in consumer.iterdir()) == before
