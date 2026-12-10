"""Record the actual local artifacts, Git state and GitHub CLI authentication.

This is a read-only publication preflight. It never creates a remote repository,
changes Git configuration/remotes, uploads a file, or submits a contest entry.
The only writes are inside the new --output evidence directory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
KNOWN_WINDOWS_GIT = Path(r"E:\Gitee\Git\bin\git.exe")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


class Execution:
    """Capture the requested processes without a shell or credential inspection."""

    def __init__(self, output: Path):
        self.output = output
        self.events: list[dict] = []

    def run(self, label: str, argv: list[str], *, cwd: Path, timeout: int = 90) -> dict:
        folder = self.output / "commands"
        folder.mkdir(exist_ok=True)
        prefix = folder / f"{len(self.events) + 1:02d}-{label}"
        event = {"event": "command_execution", "label": label, "argv": argv,
                 "cwd": str(cwd), "started_at": now(), "shell": False}
        write(prefix.with_suffix(".started.json"), event)
        started = time.perf_counter()
        stdout, stderr, exit_status = b"", b"", None
        try:
            result = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout, shell=False)
            stdout, stderr, exit_status = result.stdout, result.stderr, result.returncode
            event["launch_succeeded"] = True
        except OSError as exc:
            # An unavailable executable is an observed launch failure, not a
            # fabricated process return code. Keep the script's exit separately.
            event["launch_succeeded"] = False
            event["command_launch_error"] = {"type": type(exc).__name__, "exception_family": "OSError",
                                             "message": str(exc), "errno": exc.errno,
                                             "winerror": getattr(exc, "winerror", None)}
        except subprocess.TimeoutExpired as exc:
            event["launch_succeeded"] = True
            stdout, stderr = exc.stdout or b"", exc.stderr or b""
            event["command_timeout"] = {"type": type(exc).__name__, "timeout_seconds": timeout,
                                         "message": str(exc)}
        event.update(exit_status=exit_status, wall_seconds=time.perf_counter() - started, ended_at=now())
        for key, raw in (("stdout", stdout), ("stderr", stderr)):
            raw_path = prefix.with_suffix(f".{key}.bin")
            raw_path.write_bytes(raw)
            event[key] = raw.decode("utf-8", errors="backslashreplace")
            event[key + "_encoding"] = "utf-8; invalid bytes backslash-escaped; raw bytes retained"
            event[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
            event[key + "_raw"] = raw_path.relative_to(self.output).as_posix()
        path = prefix.with_suffix(".command.json")
        write(path, event)
        self.events.append({"path": path.relative_to(self.output).as_posix(), "sha256": sha(path),
                            "label": label, "exit_status": exit_status,
                            "launch_succeeded": event["launch_succeeded"]})
        # Never echo authentication output, account data, environment variables,
        # or credentials to the caller. The command's own official masking is
        # retained unchanged in its raw evidence files.
        print(json.dumps({"event": "command_finished", "label": label, "exit_status": exit_status,
                          "launch_succeeded": event["launch_succeeded"]}), flush=True)
        return event


def inspect_artifact(path: Path, suffix: str) -> dict:
    resolved = path.resolve(strict=True)
    require(resolved.is_file(), "Artifact is not a regular file: " + str(resolved))
    require(resolved.suffix.lower() == suffix, "Unexpected artifact suffix: " + str(resolved))
    before = resolved.stat()
    require(before.st_size > 0, "Artifact is empty: " + str(resolved))
    digest = sha(resolved)
    after = resolved.stat()
    require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
            "Artifact changed while hashing: " + str(resolved))
    return {"path": str(resolved), "size": after.st_size, "sha256": digest,
            "mtime_ns": after.st_mtime_ns, "nonempty": True}


def inspect_bundle(path: Path) -> dict:
    result = inspect_artifact(path, ".zip")
    with zipfile.ZipFile(result["path"]) as archive:
        bad_member = archive.testzip()
        require(bad_member is None, "ZIP CRC failed for member: " + str(bad_member))
        result.update(zip_crc_status="PASS", zip_file_count=len([item for item in archive.infolist() if not item.is_dir()]))
    require(sha(Path(result["path"])) == result["sha256"], "Bundle changed during CRC validation")
    return result


def git_executable() -> str:
    discovered = shutil.which("git")
    if discovered:
        return discovered
    return str(KNOWN_WINDOWS_GIT) if KNOWN_WINDOWS_GIT.is_file() else "git"


def inspect_git(execution: Execution) -> dict:
    executable = git_executable()
    base = [executable, "--no-optional-locks", "-C", str(ROOT)]
    root_event = execution.run("git-repository-root", [*base, "rev-parse", "--show-toplevel"], cwd=ROOT)
    head_event = execution.run("git-head", [*base, "rev-parse", "--verify", "HEAD"], cwd=ROOT)
    status_event = execution.run("git-worktree-status", [*base, "status", "--porcelain=v1", "--untracked-files=all"], cwd=ROOT)
    valid = all(item["exit_status"] == 0 for item in (root_event, head_event, status_event))
    observed_root = root_event["stdout"].strip() if root_event["exit_status"] == 0 else None
    head = head_event["stdout"].strip() if head_event["exit_status"] == 0 else None
    bound_root_matches = False
    if observed_root:
        try:
            bound_root_matches = Path(observed_root).resolve() == ROOT
        except (OSError, ValueError):
            bound_root_matches = False
    valid = valid and bound_root_matches and bool(head and re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", head))
    return {"status": "OBSERVED" if valid else "NOT_CONFIRMED", "bound_root": str(ROOT),
            "observed_repository_root": observed_root, "bound_root_matches": bound_root_matches,
            "head": head, "dirty": bool(status_event["stdout"].strip()) if status_event["exit_status"] == 0 else None,
            "status_format": "git status --porcelain=v1 --untracked-files=all",
            "status_stdout": status_event["stdout"],
            "sample_context": "Sampled after creating the new evidence directory; that path may appear if not ignored.",
            "command_exits": {"root": root_event["exit_status"], "head": head_event["exit_status"],
                              "status": status_event["exit_status"]}}


def inspect_github(execution: Execution, gh: str | None) -> dict:
    # Even when discovery returns nothing, actually attempt the fixed command.
    # --gh is one executable path, never a shell command or a split argument list.
    executable = gh if gh is not None else (shutil.which("gh") or "gh")
    event = execution.run("github-auth-status", [executable, "auth", "status", "--hostname", "github.com"], cwd=ROOT)
    if "command_launch_error" in event:
        status = "TOOL_UNAVAILABLE"
    elif event["exit_status"] == 0:
        status = "VERIFIED"
    else:
        status = "NOT_CONFIRMED"
    return {"status": status, "hostname": "github.com", "executable": executable,
            "exit_status": event["exit_status"], "launch_succeeded": event["launch_succeeded"],
            "command_launch_error": event.get("command_launch_error"), "command_timeout": event.get("command_timeout"),
            "interpretation": "Authentication is confirmed only by this command returning zero; no repository access or push permission is inferred.",
            "output_handling": "Original CLI masking preserved in raw files; authentication output is not echoed.",
            "credentials_read_by_runner": False, "show_token_requested": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True, help="actual final ZIP")
    parser.add_argument("--video", type=Path, required=True, help="actual nonempty MP4")
    parser.add_argument("--output", type=Path, required=True, help="new evidence directory; never overwritten")
    parser.add_argument("--gh", help="optional GitHub CLI executable path, passed as a single argv element")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    try:
        require(not output.exists(), "Evidence output directory must be new")
        require(not output.is_relative_to(ROOT / ".git"), "Evidence must be outside Git internals")
        output.mkdir(parents=True, exist_ok=False)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "INVALID_OUTPUT", "runner_exit_status": 1,
                          "error": {"type": type(exc).__name__, "message": str(exc)}}, ensure_ascii=True), file=sys.stderr)
        return 1
    execution = Execution(output)
    summary = {"schema": "eda_guard.publication-preflight/v1", "status": "RUNNING", "runner_exit_status": None,
               "started_at": now(), "repository": str(ROOT), "output": str(output), "runner_sha256": sha(Path(__file__)),
               "requested_inputs": {"bundle": str(args.bundle), "video": str(args.video)},
               "scope": {"read_only_external_check": True, "artifact_nonempty_hash_and_zip_crc_only": True,
                         "video_playback_validated_here": False, "package_replay_rerun_here": False,
                         "git_config_changed": False, "git_remote_changed": False, "token_or_credential_file_read": False,
                         "environment_dumped": False, "tool_installed": False, "browser_opened": False,
                         "repository_created": False, "files_uploaded": False, "published": False, "contest_submitted": False}}
    started = time.perf_counter()
    write(output / "summary.json", summary)
    try:
        summary["artifacts"] = {"bundle": inspect_bundle(args.bundle), "video": inspect_artifact(args.video, ".mp4")}
        write(output / "artifacts.json", summary["artifacts"])
        summary["git"] = inspect_git(execution)
        write(output / "git-state.json", summary["git"])
        summary["github"] = inspect_github(execution, args.gh)
        write(output / "github-auth.json", summary["github"])
        for item in summary["artifacts"].values():
            require(sha(Path(item["path"])) == item["sha256"], "Input artifact changed during preflight")
        if summary["git"]["status"] != "OBSERVED":
            summary.update(status="NEEDS_GIT_STATE", runner_exit_status=1,
                           reason="The bound repository root, HEAD or working-tree status was not confirmed by real Git commands.")
        elif summary["github"]["status"] == "TOOL_UNAVAILABLE":
            summary.update(status="NEEDS_PUBLISH_TOOL", runner_exit_status=5,
                           reason="The GitHub CLI launch raised the recorded OSError; no installation was attempted.")
        elif summary["github"]["status"] != "VERIFIED":
            summary.update(status="NEEDS_GITHUB_AUTH", runner_exit_status=5,
                           reason="The actual GitHub authentication check did not return zero; authentication is not confirmed.")
        else:
            summary.update(status="READY_FOR_PUBLICATION", runner_exit_status=0,
                           reason="Local artifact checks, bound Git state and GitHub CLI authentication were observed; nothing was published.")
    except Exception as exc:
        summary.update(status="INVALID_INPUT_OR_PREFLIGHT_ERROR", runner_exit_status=1,
                       error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        summary.update(commands=execution.events, wall_seconds=time.perf_counter() - started, ended_at=now())
        write(output / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "runner_exit_status": summary["runner_exit_status"],
                      "summary": str(output / "summary.json")}, ensure_ascii=True), flush=True)
    return summary["runner_exit_status"]


if __name__ == "__main__":
    raise SystemExit(main())
