"""Safe Git Worktree isolation, diff inspection, merge/discard, and local workspace browser."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from tonytak_cc.core.interfaces import redact_secrets

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_seg(text: str, default: str = "item") -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("_", str(text or "").strip()).strip("._-")
    return cleaned[:48] or default


def _run_git(cwd: Path, args: list[str], *, timeout: float = 20.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def get_git_root(path: str | Path) -> Path | None:
    """Return the resolved git repository root for `path`, or None if not inside a git repo."""
    p = Path(path).expanduser()
    if p.is_file():
        p = p.parent
    if not p.is_dir():
        return None
    try:
        res = _run_git(p, ["rev-parse", "--show-toplevel"], timeout=5.0)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    out = res.stdout.strip()
    return Path(out).resolve() if out else None


def is_git_repo(path: str | Path) -> bool:
    return get_git_root(path) is not None


def get_current_branch(repo_dir: str | Path) -> str:
    root = get_git_root(repo_dir)
    if root is None:
        return ""
    try:
        res = _run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=5.0)
        if res.returncode == 0:
            return res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def create_worktree(
    repo_dir: str | Path,
    worktrees_base: str | Path,
    job_id: str,
    role: str,
) -> dict[str, Any]:
    """Create an isolated git worktree + branch for a parallel worker job."""
    root = get_git_root(repo_dir)
    if root is None:
        return {"ok": False, "error": f"Not a git repository: {repo_dir}"}

    # Verify repo has at least one commit (HEAD resolves)
    head_chk = _run_git(root, ["rev-parse", "--verify", "HEAD"], timeout=5.0)
    if head_chk.returncode != 0:
        return {"ok": False, "error": "Repository has no commits yet (HEAD does not exist)."}

    base_branch = get_current_branch(root) or "HEAD"
    safe_role = _safe_seg(role, "worker")
    safe_job = _safe_seg(job_id, "job")
    branch = f"tcc/{safe_role}/{safe_job}"

    base_dir = Path(worktrees_base).expanduser().resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    wt_path = (base_dir / f"{safe_role}_{safe_job}").resolve()
    if not wt_path.is_relative_to(base_dir):
        return {"ok": False, "error": "Worktree path escaped containment directory."}

    if wt_path.exists():
        shutil.rmtree(wt_path, ignore_errors=True)

    # Remove stale branch of identical name if any
    _run_git(root, ["branch", "-D", branch], timeout=5.0)

    res = _run_git(root, ["worktree", "add", "-b", branch, str(wt_path), "HEAD"], timeout=30.0)
    if res.returncode != 0:
        return {"ok": False, "error": redact_secrets((res.stderr or res.stdout or "git worktree add failed").strip())}

    return {
        "ok": True,
        "worktree_path": str(wt_path),
        "branch": branch,
        "base_branch": base_branch,
        "repo_root": str(root),
    }


def get_worktree_diff(
    worktree_path: str | Path,
    repo_dir: str | Path,
    branch: str = "",
    *,
    max_bytes: int = 65536,
) -> dict[str, Any]:
    """Inspect committed + uncommitted changes inside a worker's isolated worktree."""
    wt = Path(worktree_path).expanduser()
    root = get_git_root(repo_dir) or get_git_root(wt)
    if root is None:
        return {"ok": False, "error": "Git repository not found."}

    files_changed: list[str] = []
    diff_chunks: list[str] = []
    stat_chunks: list[str] = []

    if wt.is_dir():
        st = _run_git(wt, ["status", "--short"], timeout=10.0)
        if st.returncode == 0 and st.stdout.strip():
            for line in st.stdout.splitlines():
                if line.strip():
                    files_changed.append(line.strip())

        wt_stat = _run_git(wt, ["diff", "--stat", "HEAD"], timeout=10.0)
        if wt_stat.returncode == 0 and wt_stat.stdout.strip():
            stat_chunks.append(wt_stat.stdout.strip())

        wt_diff = _run_git(wt, ["diff", "HEAD"], timeout=15.0)
        if wt_diff.returncode == 0 and wt_diff.stdout.strip():
            diff_chunks.append(wt_diff.stdout)

        # Include small preview of untracked files so users see newly created files too
        untracked = _run_git(wt, ["ls-files", "--others", "--exclude-standard"], timeout=10.0)
        if untracked.returncode == 0:
            for rel in [ln.strip() for ln in untracked.stdout.splitlines() if ln.strip()][:15]:
                fpath = (wt / rel).resolve()
                if not fpath.is_relative_to(wt.resolve()) or not fpath.is_file():
                    continue
                try:
                    raw = fpath.read_bytes()[:4096]
                    if b"\x00" in raw:
                        sz = fpath.stat().st_size
                        diff_chunks.append(
                            f"--- /dev/null\n+++ b/{rel}\n@@ new binary file ({sz} bytes) @@\n"
                        )
                    else:
                        txt = raw.decode("utf-8", errors="replace")
                        prefixed = "\n".join(f"+{ln}" for ln in txt.splitlines())
                        nlines = len(txt.splitlines())
                        diff_chunks.append(
                            f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{nlines} @@\n{prefixed}\n"
                        )
                except OSError:
                    continue

    # Also check committed changes on branch vs current repo HEAD
    if branch:
        br_stat = _run_git(root, ["diff", "--stat", f"HEAD...{branch}"], timeout=10.0)
        if br_stat.returncode == 0 and br_stat.stdout.strip():
            stat_chunks.insert(0, br_stat.stdout.strip())
        br_names = _run_git(root, ["diff", "--name-status", f"HEAD...{branch}"], timeout=10.0)
        if br_names.returncode == 0:
            for ln in br_names.stdout.splitlines():
                if ln.strip() and ln.strip() not in files_changed:
                    files_changed.append(ln.strip())
        br_diff = _run_git(root, ["diff", f"HEAD...{branch}"], timeout=15.0)
        if br_diff.returncode == 0 and br_diff.stdout.strip():
            diff_chunks.insert(0, br_diff.stdout)

    full_diff = redact_secrets("\n".join(diff_chunks).strip())
    truncated = len(full_diff.encode("utf-8", errors="ignore")) > max_bytes
    if truncated:
        full_diff = full_diff[:max_bytes] + "\n... [diff truncated]"

    return {
        "ok": True,
        "files_changed": files_changed,
        "stat": redact_secrets("\n".join(stat_chunks).strip()),
        "diff": full_diff,
        "truncated": truncated,
        "branch": branch,
        "worktree_path": str(wt),
    }


def merge_worktree(
    repo_dir: str | Path,
    worktree_path: str | Path,
    branch: str,
    *,
    cleanup: bool = True,
    commit_message: str = "",
    worktrees_base: str | Path | None = None,
) -> dict[str, Any]:
    """Commit dirty worker changes in worktree and merge branch cleanly into repo's current branch."""
    root = get_git_root(repo_dir)
    if root is None:
        return {"ok": False, "conflict": False, "error": "Target git repository not found."}
    if not branch or branch.startswith("-"):
        return {"ok": False, "conflict": False, "error": "Invalid worktree branch name."}

    wt = Path(worktree_path).expanduser()
    if wt.is_dir():
        st = _run_git(wt, ["status", "--porcelain"], timeout=10.0)
        if st.returncode == 0 and st.stdout.strip():
            add_res = _run_git(wt, ["add", "-A"], timeout=15.0)
            if add_res.returncode != 0:
                return {"ok": False, "conflict": False, "error": redact_secrets(add_res.stderr.strip())}
            msg = (commit_message or f"tonytak worker changes ({branch})").strip()
            commit_res = _run_git(
                wt,
                [
                    "-c",
                    "user.name=tonytak Control Center",
                    "-c",
                    "user.email=tonytak@local",
                    "commit",
                    "-m",
                    msg,
                ],
                timeout=15.0,
            )
            combined = (commit_res.stdout + commit_res.stderr).lower()
            if commit_res.returncode != 0 and "nothing to commit" not in combined:
                err_msg = redact_secrets((commit_res.stderr or commit_res.stdout).strip())
                return {"ok": False, "conflict": False, "error": err_msg}

    target_branch = get_current_branch(root) or "HEAD"
    merge_res = _run_git(
        root,
        [
            "-c",
            "user.name=tonytak Control Center",
            "-c",
            "user.email=tonytak@local",
            "merge",
            "--no-ff",
            "-m",
            f"Merge worker branch {branch}",
            branch,
        ],
        timeout=30.0,
    )
    if merge_res.returncode != 0:
        _run_git(root, ["merge", "--abort"], timeout=10.0)
        err = redact_secrets((merge_res.stderr or merge_res.stdout or "Merge conflict").strip())
        return {"ok": False, "conflict": True, "error": err}

    cleaned = False
    if cleanup:
        disc = discard_worktree(root, wt, branch, worktrees_base=worktrees_base)
        cleaned = bool(disc.get("ok"))

    return {
        "ok": True,
        "merged_branch": branch,
        "target_branch": target_branch,
        "cleaned": cleaned,
        "summary": redact_secrets((merge_res.stdout or "Merged successfully.").strip()),
    }


def discard_worktree(
    repo_dir: str | Path,
    worktree_path: str | Path,
    branch: str,
    *,
    worktrees_base: str | Path | None = None,
) -> dict[str, Any]:
    """Remove a worker git worktree and delete its temporary branch safely."""
    root = get_git_root(repo_dir)
    wt = Path(worktree_path).expanduser()
    if worktrees_base is not None:
        base = Path(worktrees_base).expanduser().resolve()
        try:
            resolved_wt = wt.resolve()
        except OSError:
            resolved_wt = wt
        if not resolved_wt.is_relative_to(base):
            return {"ok": False, "error": "Refused to remove worktree outside managed worktrees directory."}

    if root is not None:
        if wt.exists():
            _run_git(root, ["worktree", "remove", "--force", str(wt)], timeout=15.0)
        _run_git(root, ["worktree", "prune"], timeout=10.0)
        if branch and branch.startswith("tcc/"):
            _run_git(root, ["branch", "-D", branch], timeout=10.0)

    if wt.exists():
        shutil.rmtree(wt, ignore_errors=True)

    return {"ok": True, "removed_path": str(wt), "removed_branch": branch}


def browse_directories(path: str | Path = "") -> dict[str, Any]:
    """Safely browse local directories for the Workspace Picker modal."""
    raw = str(path or "").strip()
    target = Path(raw).expanduser() if raw else Path.home()
    try:
        resolved = target.resolve()
    except OSError:
        return {"ok": False, "error": f"Invalid path: {raw}"}
    if not resolved.is_dir():
        return {"ok": False, "error": f"Directory not found: {resolved}"}

    entries: list[dict[str, Any]] = []
    try:
        children = sorted(resolved.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        return {"ok": False, "error": f"Cannot list directory: {exc}"}

    for child in children:
        if child.name.startswith("."):
            continue
        try:
            if not child.is_dir():
                continue
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "is_git": (child / ".git").exists(),
                }
            )
        except OSError:
            continue
        if len(entries) >= 120:
            break

    parent = str(resolved.parent) if resolved.parent != resolved else ""
    return {
        "ok": True,
        "path": str(resolved),
        "parent": parent,
        "is_git": is_git_repo(resolved),
        "entries": entries,
    }
