"""Guard a project's build folder before anything writes to or removes from it.

A workspace is build/<project>/ inside a build root. Dutchman owns it only when
it holds a marker file naming the project, its config and the folder's
canonical location. Three entry points:

  inspect_workspace(build_root, project)   read-only check; writes nothing
  workspace_writer(build_root, project)    lock, recheck, mark if new, yield
  clean_workspace(build_root, project)     guarded removal of owned output

Every refusal happens before any mutation. An absent or empty folder is
initialized only by a writer. An unmarked folder with content is never
adopted, so Phase 1 output needs a fresh build root.
"""

import contextlib
import errno
import fcntl
import json
import os
import shutil
from dataclasses import dataclass

from .errors import DutchmanError

MARKER = ".dutchman-workspace"
LOCK = ".lock"
SCHEMA = 1
RESERVED = (MARKER, LOCK)

ABSENT = "absent"   # no folder yet; a writer creates and marks it
EMPTY = "empty"     # folder holds nothing but possibly the lock file
OWNED = "owned"     # marker matches this project and location


class ProjectLock:
    """An exclusive per-project lock, so two writers of one project never overlap.

    Uses flock on build/<project>/.lock; the kernel drops it if the process
    dies. The file itself is left in place. `created` says whether this lock
    made the file, so a refused writer can take back what it added.

    A refused writer may unlink a lock file it created, so after flock the
    held inode is compared with the one now at the path. A lock taken on an
    unlinked or replaced file is dropped and the open is retried, so two
    writers can never both hold "the" lock through different inodes.
    With make_dirs=False a missing folder is refused instead of created.
    """

    RETRIES = 5

    def __init__(self, path, project_name, make_dirs=True):
        self.path = path
        self.project_name = project_name
        self.make_dirs = make_dirs
        self.fd = None
        self.created = False

    def __enter__(self):
        if self.make_dirs:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
        for _ in range(self.RETRIES):
            fd, created = self._open()
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                os.close(fd)
                if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                    raise DutchmanError(
                        f"Another build of '{self.project_name}' is running (lock: {self.path}). "
                        "Wait for it to finish, or stop it first.") from None
                raise
            try:
                held = os.fstat(fd)
                try:
                    now = os.lstat(self.path)
                    same = (held.st_dev, held.st_ino) == (now.st_dev, now.st_ino)
                except FileNotFoundError:
                    same = False
                if not same:
                    # Locked an inode that is no longer the lock file; try again.
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    os.close(fd)
                    continue
                os.ftruncate(fd, 0)
                os.write(fd, f"{os.getpid()}\n".encode())
            except BaseException:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
                raise
            self.fd, self.created = fd, created
            return self
        raise DutchmanError(f"The lock file {self.path} kept changing; try again.")

    def _open(self):
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        try:
            try:
                return os.open(self.path, flags | os.O_CREAT | os.O_EXCL, 0o644), True
            except FileExistsError:
                return os.open(self.path, flags), False
        except FileNotFoundError:
            raise DutchmanError(f"Workspace folder {os.path.dirname(self.path)} is missing.") from None
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.EISDIR, errno.ENOTDIR):
                raise DutchmanError(f"Refusing lock file {self.path}: it is not a regular file.") from None
            raise

    def __exit__(self, *exc):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


@dataclass(frozen=True)
class Workspace:
    project: str
    config: str      # canonical path of the project's dutchman.toml
    root: str        # canonical path of build/<project>
    state: str       # ABSENT, EMPTY or OWNED when inspected

    @property
    def marker(self):
        return os.path.join(self.root, MARKER)

    @property
    def lock(self):
        return os.path.join(self.root, LOCK)

    def owner_record(self):
        return {"schema": SCHEMA, "tool": "dutchman", "project": self.project,
                "config": self.config, "root": self.root}


def canonical_root(build_root, project_name):
    """build/<project> with the build root's symlinks resolved."""
    return os.path.join(os.path.realpath(os.path.abspath(build_root)), project_name)


def _inside(parent, path):
    """True if path is parent or below it. Both must be canonical."""
    parent = parent.rstrip(os.sep) or os.sep
    if path == parent:
        return True
    prefix = parent if parent.endswith(os.sep) else parent + os.sep
    return path.startswith(prefix)


def project_inputs(project):
    """Consumer inputs a workspace must never contain: (files, folders).

    Folders are scanned by the tools, so a workspace may not sit inside one
    either. The project's own folder is the exception: a workspace inside it
    is allowed, but the workspace may not contain or equal it.
    """
    files = [project.config_path, *project.rtl, *project.filelists, *project.constraints, *project.ip]
    files += [bd.script for bd in project.block_designs]
    for step in project.steps.values():
        files += [*step.hooks.pre, *step.hooks.post]

    folders = [*project.ip_repos, *project.board_repos, *project.rtl_include]
    for app in project.apps:
        files += app.sources
        folders += app.include
    for sim in project.sims:
        files += [*sim.rtl, *sim.testbench, *sim.filelists]
        folders += sim.include

    def real_paths(paths):
        return tuple(sorted({os.path.realpath(p) for p in paths}))

    return real_paths(files), real_paths(folders)


def _check_overlap(root, project):
    files, folders = project_inputs(project)
    here = os.path.realpath(project.root)
    if _inside(root, here):
        raise DutchmanError(f"{project.name}: workspace {root} contains the project folder {here}. "
                            "Choose a build root outside the sources.")
    for f in files:
        if _inside(root, f):
            raise DutchmanError(f"{project.name}: workspace {root} contains the input {f}. "
                                "Choose a build root outside the sources.")
    for d in folders:
        if _inside(root, d) or _inside(d, root):
            raise DutchmanError(f"{project.name}: workspace {root} overlaps the input folder {d}. "
                                "Choose a build root outside the sources.")


def _check_links(tree, boundary):
    """Refuse any symlink under tree that resolves outside boundary."""
    for top, dirs, names in os.walk(tree, followlinks=False):
        for name in dirs + names:
            path = os.path.join(top, name)
            if os.path.islink(path) and not _inside(boundary, os.path.realpath(path)):
                raise DutchmanError(f"Refusing workspace {boundary}: {path} is a symlink to "
                                    f"{os.path.realpath(path)}, outside the workspace.")


def _read_marker(ws):
    path = ws.marker
    if os.path.islink(path) or not os.path.isfile(path):
        raise DutchmanError(f"Refusing workspace {ws.root}: {MARKER} is not a regular file.")
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError) as exc:
        raise DutchmanError(f"Refusing workspace {ws.root}: unreadable {MARKER} ({exc}).") from None
    if not isinstance(record, dict) or record.get("schema") != SCHEMA or record.get("tool") != "dutchman":
        raise DutchmanError(f"Refusing workspace {ws.root}: {MARKER} has an unknown format.")
    expected = ws.owner_record()
    for key in ("project", "config", "root"):
        if record.get(key) != expected[key]:
            raise DutchmanError(
                f"Refusing workspace {ws.root}: it belongs to {key} {record.get(key)!r}, "
                f"not {expected[key]!r}. Use a different build root.")


def inspect_workspace(build_root, project):
    """Validate project's workspace without writing anything. Returns a Workspace.

    Raises DutchmanError for a symlinked or non-folder workspace, overlap with
    consumer inputs, an unmarked folder with content, another owner, a moved
    workspace or a symlink escaping it.
    """
    lexical = os.path.join(os.path.abspath(build_root), project.name)
    root = canonical_root(build_root, project.name)
    config = os.path.realpath(project.config_path)
    if os.path.islink(lexical) or os.path.islink(root):
        raise DutchmanError(f"Refusing workspace {lexical}: it is a symlink.")
    _check_overlap(root, project)
    if not os.path.lexists(root):
        _check_ancestor(root)
        return Workspace(project.name, config, root, ABSENT)
    if not os.path.isdir(root):
        raise DutchmanError(f"Refusing workspace {root}: it is not a folder.")
    entries = set(os.listdir(root))
    lock = os.path.join(root, LOCK)
    if LOCK in entries and (os.path.islink(lock) or not os.path.isfile(lock)):
        raise DutchmanError(f"Refusing workspace {root}: {LOCK} is not a regular file.")
    if MARKER not in entries:
        if entries - {LOCK}:
            raise DutchmanError(
                f"Refusing workspace {root}: it has content but no {MARKER}, so Dutchman does "
                "not own it. Dutchman never adopts existing output, including Phase 1 builds. "
                "Use a fresh build root, or move the folder aside yourself.")
        return Workspace(project.name, config, root, EMPTY)
    ws = Workspace(project.name, config, root, OWNED)
    _read_marker(ws)
    _check_links(root, root)
    return ws


def _check_ancestor(root):
    """The nearest existing folder above an absent workspace must be a folder."""
    path = os.path.dirname(root)
    while not os.path.lexists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    if not os.path.isdir(path):
        raise DutchmanError(f"Cannot create workspace {root}: {path} is not a folder.")


def _write_marker(ws):
    tmp = ws.marker + f".tmp{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ws.owner_record(), f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ws.marker)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _missing_dirs(path):
    """Folders makedirs(path) would create, outermost first."""
    made = []
    while not os.path.lexists(path):
        made.append(path)
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return made[::-1]


@contextlib.contextmanager
def workspace_writer(build_root, project, create=True, undo_on_refusal=False):
    """Hold the project's workspace for writing.

    Checks first without writing, then creates the folder if needed, takes the
    lock and checks again. A new or empty folder gets its marker only after
    the recheck passes. On refusal, anything this call created is removed and
    the lock file of a live writer is left alone. With create=False only an
    already owned workspace is held: otherwise it yields None, creating and
    marking nothing.

    undo_on_refusal: if the body raises DutchmanError and this call marked the
    workspace, take back the folder, marker and lock it created, but only
    while the workspace holds nothing else.
    """
    first = inspect_workspace(build_root, project)
    if first.state != OWNED and not create:
        yield None
        return
    made = _missing_dirs(first.root) if create else []
    if create:
        os.makedirs(first.root, exist_ok=True)
    lock = ProjectLock(first.lock, project.name, make_dirs=create)
    try:
        lock.__enter__()
    except BaseException:
        _undo(made, None)
        raise
    marked = False
    try:
        try:
            ws = inspect_workspace(build_root, project)
            if ws.root != first.root:
                raise DutchmanError(f"Workspace {first.root} moved while waiting for the lock.")
            if ws.state != OWNED:
                if not create:
                    raise DutchmanError(f"Workspace {ws.root} lost its {MARKER} while waiting "
                                        "for the lock.")
                _write_marker(ws)
                marked = True
                ws = Workspace(ws.project, ws.config, ws.root, OWNED)
        except BaseException:
            _undo(made, lock)
            raise
        try:
            yield ws
        except DutchmanError:
            if undo_on_refusal and marked and _only_reserved(ws.root):
                with contextlib.suppress(OSError):
                    os.unlink(ws.marker)
                _undo(made, lock)
            raise
    finally:
        lock.__exit__(None, None, None)


def _only_reserved(root):
    try:
        return set(os.listdir(root)) <= set(RESERVED)
    except OSError:
        return False


def _undo(made, lock):
    """Take back what a refused writer added. Runs while the lock is still held."""
    if lock is not None and lock.created:
        with contextlib.suppress(OSError):
            os.unlink(lock.path)
    for path in reversed(made):
        with contextlib.suppress(OSError):
            os.rmdir(path)


def owned_path(ws, path):
    """Return path's canonical form if it is removable output inside ws, else refuse.

    Every component below the workspace must be a real folder, so removal can
    never follow a symlink out. The marker and lock are never removable.
    """
    full = os.path.abspath(path)
    if not _inside(ws.root, full) or full == ws.root:
        raise DutchmanError(f"Refusing to remove {path}: it is outside workspace {ws.root}.")
    rel = os.path.relpath(full, ws.root)
    parts = rel.split(os.sep)
    if parts[0] in RESERVED:
        raise DutchmanError(f"Refusing to remove Dutchman's own {parts[0]} in {ws.root}.")
    walk = ws.root
    for part in parts[:-1]:
        walk = os.path.join(walk, part)
        if os.path.islink(walk):
            raise DutchmanError(f"Refusing to remove {path}: {walk} is a symlink.")
    return full


def remove_owned(ws, path):
    """Remove one file, symlink or folder inside an owned workspace. No-op if absent.

    A symlink is removed itself; its target is never touched.
    """
    full = owned_path(ws, path)
    if os.path.islink(full) or (os.path.lexists(full) and not os.path.isdir(full)):
        os.unlink(full)
    elif os.path.isdir(full):
        _check_links(full, ws.root)
        shutil.rmtree(full)


def clean_workspace(build_root, project, dry_run=False):
    """Remove the project's owned output. Returns the paths removed (or that would be).

    The marker and the lock stay, so the folder remains owned. A dry run only
    inspects: it creates no folder, lock or marker. An absent workspace is a
    no-op; an empty one is not marked.
    """
    ws = inspect_workspace(build_root, project)
    if ws.state != OWNED:
        return []
    if dry_run:
        return removable_outputs(ws)
    with workspace_writer(build_root, project, create=False) as held:
        if held is None:
            return []
        doomed = removable_outputs(held)
        for path in doomed:
            remove_owned(held, path)
        return doomed


def removable_outputs(ws: Workspace) -> list[str]:
    if ws.state != OWNED:
        return []
    return sorted(os.path.join(ws.root, e) for e in os.listdir(ws.root)
                  if e not in RESERVED and not e.startswith(MARKER + ".tmp"))
