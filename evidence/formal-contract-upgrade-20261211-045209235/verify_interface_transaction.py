"""Capture this interface upgrade on disposable copies, without editing the product."""
from __future__ import annotations

import base64
import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[1]
PRODUCT = ROOT / "product_draft"
RELATIVES = ("eda_guard/gate.py", "eda_guard/cli.py", "tests/test_gate.py",
             "tests/test_cli.py", "README.md")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def execute(label: str, argv: list[str], cwd: Path, env: dict[str, str]) -> dict:
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True)
    stdout_path = EVIDENCE / f"{label}.stdout.txt"
    stderr_path = EVIDENCE / f"{label}.stderr.txt"
    stdout_path.write_bytes(result.stdout)
    stderr_path.write_bytes(result.stderr)
    record = {"event": "command_execution", "label": label, "argv": argv,
              "cwd": str(cwd), "started_utc": started,
              "exit_status": result.returncode,
              "stdout": result.stdout.decode("utf-8"),
              "stderr": result.stderr.decode("utf-8"),
              "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
              "stdout_sha256": digest(stdout_path), "stderr_sha256": digest(stderr_path)}
    write_json(EVIDENCE / f"{label}.command.json", record)
    return record


def snapshot(destination: Path) -> None:
    if destination.exists():
        raise FileExistsError(f"Evidence snapshot already exists: {destination}")
    shutil.copytree(PRODUCT, destination,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))


def main() -> None:
    old_record = json.loads((EVIDENCE / "BASELINE.command.json").read_text(encoding="utf-8"))
    original_manifest = json.loads((EVIDENCE / "before-manifest.json").read_text(encoding="utf-8"))
    baseline_hashes = {}
    modified_hashes = {}
    embedded = {}
    patch = []
    for relative in RELATIVES:
        original = EVIDENCE / "before" / relative
        changed = PRODUCT / relative
        key = relative.replace("/", "\\")
        assert digest(original) == original_manifest[key]["sha256"]
        baseline_hashes[relative] = digest(original)
        modified_hashes[relative] = digest(changed)
        embedded[relative] = base64.b64encode(original.read_bytes()).decode("ascii")
        patch.extend(difflib.unified_diff(
            original.read_bytes().decode("utf-8").splitlines(keepends=True),
            changed.read_bytes().decode("utf-8").splitlines(keepends=True),
            fromfile=f"a/{relative}", tofile=f"b/{relative}"))
    patch_path = EVIDENCE / "DIFF_FILE.patch"
    patch_path.write_bytes("".join(patch).encode("utf-8"))
    baseline_product = EVIDENCE / "baseline-product"
    modified_product = EVIDENCE / "modified"
    rollback_product = EVIDENCE / "rollback-product"
    for destination in (baseline_product, modified_product, rollback_product):
        snapshot(destination)
    for relative in RELATIVES:
        (baseline_product / relative).write_bytes((EVIDENCE / "before" / relative).read_bytes())

    payload = json.dumps({"baseline": embedded, "modified_sha256": modified_hashes}, sort_keys=True)
    rollback_script = '''#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
    echo "Usage: ROLLBACK.sh TARGET_PRODUCT_COPY" >&2
    exit 64
fi
if [ -n "${EDA_GUARD_PYTHON:-}" ]; then
    rollback_python="$EDA_GUARD_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
    rollback_python=python3
else
    rollback_python=python
fi
"$rollback_python" -B - "$1" <<'PY'
import base64, hashlib, json, pathlib, sys
payload = json.loads(PAYLOAD_LITERAL)
target = pathlib.Path(sys.argv[1]).resolve(strict=True)
if not target.is_dir():
    raise SystemExit("Target must be an existing product copy directory")
restored = {}
for relative, encoded in payload["baseline"].items():
    path = target.joinpath(*relative.split("/"))
    resolved = path.resolve(strict=True)
    if target not in resolved.parents:
        raise SystemExit("Rollback path escaped its target copy")
    raw = base64.b64decode(encoded, validate=True)
    baseline_hash = hashlib.sha256(raw).hexdigest()
    observed_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if observed_hash not in (baseline_hash, payload["modified_sha256"][relative]):
        raise SystemExit("Unexpected target bytes: " + relative)
    restored[relative] = (path, raw, baseline_hash)
for relative, (path, raw, expected) in restored.items():
    path.write_bytes(raw)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit("Restored hash mismatch: " + relative)
print(json.dumps({"restored": {key: value[2] for key, value in restored.items()}}, sort_keys=True))
PY
'''.replace("PAYLOAD_LITERAL", repr(payload))
    rollback_path = EVIDENCE / "ROLLBACK.sh"
    rollback_path.write_bytes(rollback_script.encode("utf-8"))
    rollback_path.chmod(rollback_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["EDA_GUARD_PYTHON"] = Path(sys.executable).as_posix()
    env.pop("PYTHONPATH", None)
    default_argv = old_record["argv"]
    new_argv = default_argv + ["--baseline-contract", str(PRODUCT / "cases/divider_contract.json")]
    results = []
    for label, directory in (("BASELINE", baseline_product), ("MODIFIED", modified_product)):
        default = execute(f"DEFAULT_{label}", default_argv, directory, env)
        assert default["exit_status"] == 3
        assert json.loads(default["stdout"])["status"] == "BLOCKED"
        results.append(default)
        new = execute(f"DUAL_{label}", new_argv, directory, env)
        if label == "BASELINE":
            assert new["exit_status"] == 2
            assert "unrecognized arguments: --baseline-contract" in new["stderr"]
        else:
            assert new["exit_status"] == 0 and json.loads(new["stdout"])["status"] == "PASS"
        results.append(new)
    bash = Path(r"E:\Gitee\Git\bin\bash.exe")
    if not bash.is_file():
        raise FileNotFoundError("Git Bash executable not found: " + str(bash))
    rollback = execute("ROLLBACK_EXECUTION", [str(bash), rollback_path.as_posix(),
                       rollback_product.as_posix()], EVIDENCE, env)
    assert rollback["exit_status"] == 0
    results.append(rollback)
    restored_hashes = {relative: digest(rollback_product / relative) for relative in RELATIVES}
    assert restored_hashes == baseline_hashes
    default = execute("DEFAULT_ROLLBACK", default_argv, rollback_product, env)
    assert default["exit_status"] == 3 and json.loads(default["stdout"])["status"] == "BLOCKED"
    results.append(default)
    new = execute("DUAL_ROLLBACK", new_argv, rollback_product, env)
    assert new["exit_status"] == 2 and "unrecognized arguments: --baseline-contract" in new["stderr"]
    results.append(new)

    reconstruction = EVIDENCE / "patch-reconstruction"
    reconstruction.mkdir(exist_ok=False)
    for relative in RELATIVES:
        path = reconstruction / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((EVIDENCE / "before" / relative).read_bytes())
    git = shutil.which("git")
    if not git:
        raise FileNotFoundError("git executable not found")
    applied = execute("PATCH_RECONSTRUCTION", [git, "-c", "core.autocrlf=false", "apply",
                      "--whitespace=nowarn", str(patch_path)], reconstruction, env)
    assert applied["exit_status"] == 0
    results.append(applied)
    assert {relative: digest(reconstruction / relative) for relative in RELATIVES} == modified_hashes
    assert {relative: digest(PRODUCT / relative) for relative in RELATIVES} == modified_hashes
    input_paths = []
    for option in ("--baseline", "--candidate", "--contract", "--identity", "--authorization", "--baseline-contract"):
        path = Path(new_argv[new_argv.index(option) + 1])
        input_paths.append({"option": option, "path": str(path), "sha256": digest(path)})
    suite = json.loads((EVIDENCE / "SUITE.command.json").read_text(encoding="utf-8"))
    roles = {"MODIFIED_FILE": str(modified_product / "eda_guard/gate.py"),
             "DIFF_FILE": str(patch_path), "VERIFICATION": str(EVIDENCE / "VERIFICATION.txt"),
             "ROLLBACK": str(rollback_path)}
    ledger = {"scope": "Interface regression on legacy exports; not formal material replacement validation",
              "changed_symbols": ["evaluate_gate.baseline_contract", "--baseline-contract",
                                  "contracts.baseline", "contracts.candidate", "_load_contract"],
              "roles": roles, "baseline_sha256": baseline_hashes, "modified_sha256": modified_hashes,
              "restored_sha256": restored_hashes, "input_files": input_paths,
              "same_argv_all_states": {"default": default_argv, "dual_contract": new_argv},
              "original_failure": old_record, "suite": suite, "executions": results,
              "product_kept_modified": True, "patch_reconstruction_verified": True}
    write_json(EVIDENCE / "VERIFICATION.txt", ledger)
    write_json(EVIDENCE / "ROLE_PATHS.json", roles)
    reopened = {}
    for role, value in roles.items():
        path = Path(value)
        raw = path.read_bytes()
        if path.name == "VERIFICATION.txt":
            assert json.loads(raw)["product_kept_modified"] is True
        reopened[role] = {"path": value, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    write_json(EVIDENCE / "reopened-roles.json", reopened)
    print(json.dumps({"event": "interface_transaction_verified", "roles": reopened,
                      "suite_exit": suite["exit_status"],
                      "dual_exit_statuses": [2, 0, 2], "default_exit_statuses": [3, 3, 3],
                      "restored_hashes_equal_baseline": True}, ensure_ascii=False))


if __name__ == "__main__":
    main()
