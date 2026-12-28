"""Standalone Vitis recipe. Project settings and the entry point follow the functions."""

import hashlib
import json
import os
import shutil
from pathlib import Path


def create_platform(client, platform: dict):
    return client.create_platform_component(
        name=platform["name"],
        hw_design=platform["xsa"],
        cpu=platform["cpu"],
        os=platform["os"],
        domain_name=platform["domain"],
        no_boot_bsp=True,
    )


def configure_bsp(component, platform: dict) -> None:
    domain = component.get_domain(platform["domain"])
    for key, value in platform["bsp"].items():
        domain.set_config("os", key, str(value))


def build_platform(component, platform: dict) -> None:
    status = component.build()
    if status != 0:
        raise RuntimeError(f"Platform build failed (status {status}).")
    for path in (platform["xpfm"], platform["library"]):
        if not valid_product(path):
            raise RuntimeError(f"Missing or empty platform product {path}")


def create_app(client, name: str, platform: dict):
    return client.create_app_component(
        name=name,
        platform=platform["xpfm"],
        domain=platform["domain"],
        template="empty_application",
    )


def import_sources(component, sources: list[str]) -> None:
    # Reference the original files so edits are visible on the next build.
    folders = {}
    for source in sources:
        path = Path(source)
        folders.setdefault(str(path.parent), []).append(path.name)

    for folder, files in folders.items():
        component.import_files(from_loc=folder, files=files, is_skip_copy_sources=True)


def configure_app(component, app: dict) -> None:
    for folder in app["include"]:
        component.append_app_config(key="USER_INCLUDE_DIRECTORIES", values=folder)


def build_app(component, app: dict) -> None:
    elf = Path(app["elf"])
    elf.unlink(missing_ok=True)
    status = component.build()
    if status != 0:
        raise RuntimeError(f"{elf.name} build failed (status {status}).")
    if not valid_product(elf):
        raise RuntimeError(f"Missing or empty executable {elf}")


def valid_product(path) -> bool:
    path = Path(path)
    return path.is_file() and not path.is_symlink() and path.stat().st_size > 0


def check_workspace(workspace: Path) -> None:
    """Never replace a foreign workspace or follow a redirected component."""
    if workspace.resolve() != workspace:
        raise ValueError(f"Refusing a symlink in {workspace}")
    if not workspace.exists():
        return
    marker = workspace / ".dutchman-vitis"
    if not marker.is_file() or marker.read_text() != str(workspace):
        raise ValueError(f"Unknown Vitis workspace {workspace}. Choose a fresh build directory.")
    for folder, dirs, files in os.walk(workspace):
        for name in dirs + files:
            path = Path(folder, name)
            if path.is_symlink():
                raise ValueError(f"Refusing a symlink in the Vitis workspace: {path}")


def platform_settings(platform: dict) -> str:
    """Include the handoff contents because Vivado can replace the XSA in place."""
    digest = hashlib.sha256()
    with open(platform["xsa"], "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return json.dumps(dict(platform, digest=digest.hexdigest()), sort_keys=True)


def matches(path: Path, settings: str) -> bool:
    try:
        return path.is_file() and path.read_text() == settings
    except UnicodeDecodeError:
        return False


def platform_current(platform: dict, stamp: Path, settings: str) -> bool:
    return (
        matches(stamp, settings)
        and valid_product(platform["xpfm"])
        and valid_product(platform["library"])
    )


def complete(stage: str) -> None:
    run_id = os.environ.get("DUTCHMAN_RUN_ID", "manual")
    print(f"DUTCHMAN: {run_id} {stage} complete", flush=True)


def build(config: dict) -> None:
    """Build selected applications against the shared standalone platform."""
    import vitis

    workspace = Path(config["workspace"])
    platform = config["platform"]
    apps = config["apps"]

    #--------------------------#
    # Workspace Setup          #
    #--------------------------#

    check_workspace(workspace)
    settings = platform_settings(platform)
    platform_stamp = workspace / platform["name"] / ".dutchman.json"
    reuse = platform_current(platform, platform_stamp, settings)

    # Vitis discovers components when it opens the workspace. Remove outdated
    # components before starting the client so it cannot cache their metadata.
    if not reuse:
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True)
        (workspace / ".dutchman-vitis").write_text(str(workspace))

    for name, app in apps.items():
        folder = workspace / name
        if folder.exists() and not matches(
            folder / ".dutchman.json", json.dumps(app, sort_keys=True)
        ):
            shutil.rmtree(folder)

    client = vitis.create_client()
    try:
        client.set_workspace(str(workspace))

        #--------------------------#
        # Platform and BSP         #
        #--------------------------#

        if not reuse:
            component = create_platform(client, platform)
            configure_bsp(component, platform)
            build_platform(component, platform)
            platform_stamp.write_text(settings)
        complete("platform")

        #--------------------------#
        # Applications             #
        #--------------------------#

        for name, app in apps.items():
            folder = workspace / name
            if folder.exists():
                component = client.get_component(name=name)
            else:
                component = create_app(client, name, platform)
                import_sources(component, app["sources"])
                configure_app(component, app)
                (folder / ".dutchman.json").write_text(json.dumps(app, sort_keys=True))

            build_app(component, app)
            complete(f"app:{name}")
    finally:
        vitis.dispose()
