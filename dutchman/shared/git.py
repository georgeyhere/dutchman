"""Record the consumer checkout revision for a build."""

import subprocess


def git_context(folder: str) -> dict:
    """Git revision and dirty state of the consumer, for diagnosis only."""

    def git(*args):
        return subprocess.run(
            ["git", "-C", folder, *args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=30,
        )

    try:
        head = git("rev-parse", "HEAD")
        if head.returncode != 0:
            return {}
        dirty = git("status", "--porcelain", "--untracked-files=no")
        return {
            "revision": head.stdout.strip(),
            "dirty": bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
        }
    except (OSError, subprocess.SubprocessError):
        return {}
