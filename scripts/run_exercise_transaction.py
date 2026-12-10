"""Execute and document a reversible, value-only fault in the native CLI exercise."""
from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from cli_probe import ROOT, command, invoke, read_state, save_state

TX = ROOT / "transaction"
EXERCISE = ROOT / "exercise"
SH = Path("E:/Gitee/Git/bin/sh.exe")
PATCH = Path("E:/Gitee/Git/usr/bin/patch.exe")
PAGE = Path("sch/Schematic1/P1.esch2")
JOURNAL = TX / "status.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def journal(data):
    JOURNAL.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def host(label, argv, *, cwd=ROOT, expected=0):
    p = subprocess.run(list(map(str, argv)), cwd=cwd, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    event = dict(event="command_execution", label=label, argv=list(map(str, argv)), cwd=str(cwd),
                 started_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                 exit_status=p.returncode, stdout=p.stdout, stderr=p.stderr)
    (TX / f"{label}-command.json").write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(event, ensure_ascii=False), flush=True)
    if p.returncode != expected:
        raise RuntimeError(f"{label}: expected exit {expected}, observed {p.returncode}")
    return event


def modified_bytes(original, parent_id):
    changed = []
    count = 0
    for line in original.splitlines(keepends=True):
        if b"||" not in line:
            changed.append(line)
            continue
        header, body = line.split(b"||", 1)
        meta = json.loads(header)
        if meta.get("type") != "ATTR":
            changed.append(line)
            continue
        payload_bytes = body.rstrip(b"\r\n")
        if payload_bytes.endswith(b"|"):
            payload_bytes = payload_bytes[:-1]
        if not payload_bytes:
            # Observed native deletion/tombstone records carry no JSON payload.
            changed.append(line)
            continue
        payload = json.loads(payload_bytes)
        if meta.get("type") == "ATTR" and payload.get("parentId") == parent_id and payload.get("key") == "Value":
            if payload["value"] != "10kΩ":
                raise ValueError("R2 baseline is not 10kΩ")
            old = '"value":"10kΩ"'.encode()
            new = '"value":"1kΩ"'.encode()
            if body.count(old) != 1:
                raise ValueError("Value token is ambiguous")
            line = header + b"||" + body.replace(old, new, 1)
            count += 1
        changed.append(line)
    if count != 1:
        raise ValueError(f"Expected exactly one R2.Value record, observed {count}")
    return b"".join(changed)


def export_native(label, project_folder, info):
    result_path = TX / label / "result.json"
    if result_path.exists():
        return result_path
    state = read_state()
    project_files = list(project_folder.glob("*.eprj3"))
    if len(project_files) != 1:
        raise RuntimeError("Expected exactly one native project file")
    path_arg = project_files[0].as_posix()
    # The installed client registers the exact CLI path string, including the
    # manifest filename and slash style. Do not substitute the original UUID.
    project_uuid = hashlib.sha256(path_arg.encode("utf-8")).hexdigest()
    opened = command(f"tx-{label}-open", ["open", "--headless", "true", "--path", path_arg], timeout=100)
    sid = opened["value"]["sessionId"]
    state.update(session_id=sid, session_closed=False)
    save_state(state)
    try:
        selected = invoke(f"tx-{label}-select", """
await new Promise(resolve=>setTimeout(resolve,5000));
const opened=await eda.dmt_Project.openProject(__CLI__.args.projectUuid);
let project;
for(let i=0;i<40;i++) {
  project=await eda.dmt_Project.getCurrentProjectInfo();
  if(project?.uuid===__CLI__.args.projectUuid && project?.data?.length) break;
  await new Promise(resolve=>setTimeout(resolve,500));
}
if(project?.uuid!==__CLI__.args.projectUuid || !project?.data?.length)
  throw new Error('Requested CLI path did not produce the expected project identity');
return {opened,project};
""", dict(projectUuid=project_uuid), timeout=75)["value"]
        pages = [page["uuid"] for board in selected["project"]["data"]
                 for page in board.get("schematic", {}).get("page", [])]
        if info["page_uuid"] not in pages:
            raise RuntimeError("Expected schematic page is absent from the selected copy")
        info.setdefault("native_projects", {})[label] = dict(
            uuid=project_uuid, path=str(project_folder.resolve()), cli_path=path_arg,
            open_return=selected.get("opened"), identity_verified=True,
            schematic_sha256_before_export=digest(project_folder / PAGE))
        journal(info)
        exported = invoke(f"tx-{label}-export", (ROOT / "scripts/03_export_exercise.js").read_text(encoding="utf-8"),
                          dict(pageUuid=info["page_uuid"], readOnly=True, includeImage=False), timeout=120)
        payload = exported["value"]
        if len(payload.get("components", [])) != 2:
            raise RuntimeError("Native export did not return the two resistor instances")
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (result_path.parent / "divider.net").write_text(payload["netlist"]["text"], encoding="utf-8")
        (result_path.parent / "divider-bom.csv").write_text(payload["bom"]["text"], encoding="utf-8")
    finally:
        command(f"tx-{label}-close", ["session", "close", "--session", sid, "--destroy"])
        state = read_state()
        state["session_closed"] = True
        save_state(state)
    info["native_projects"][label]["schematic_sha256_after_close"] = digest(project_folder / PAGE)
    journal(info)
    return result_path


def main():
    TX.mkdir(exist_ok=True)
    EXERCISE.mkdir(exist_ok=True)
    state = read_state()
    if JOURNAL.exists():
        info = json.loads(JOURNAL.read_text(encoding="utf-8"))
    else:
        if state.get("baseline_drc", {}).get("passed") is not True:
            raise RuntimeError("Freeze requires the observed clean native schematic DRC")
        if not state.get("session_closed"):
            command("exercise-original-close", ["session", "close", "--session", state["session_id"], "--destroy"])
            state["session_closed"] = True
            save_state(state)
        project = state["create-exercise"]["project"]
        source_folder = Path(project["teamUuid"]) / project["name"].lstrip("/")
        target = source_folder / PAGE
        original = target.read_bytes()
        baseline_hash = hashlib.sha256(original).hexdigest()
        for label in ("baseline", "modified", "rollback"):
            destination = EXERCISE / label
            if destination.exists():
                source_files = {p.relative_to(source_folder).as_posix(): digest(p) for p in source_folder.rglob("*") if p.is_file()}
                destination_files = {p.relative_to(destination).as_posix(): digest(p) for p in destination.rglob("*") if p.is_file()}
                if destination_files != source_files:
                    raise RuntimeError(f"Unjournaled exercise directory has changed; preserve it: {destination}")
            else:
                shutil.copytree(source_folder, destination)
        r2_id = next(r["id"] for r in state["populate-exercise"]["resistors"] if r["ref"] == "R2")
        candidate = modified_bytes(original, r2_id)
        (TX / "BASELINE.esch2").write_bytes(original)
        modified_file = EXERCISE / "modified" / PAGE
        modified_file.write_bytes(candidate)
        (EXERCISE / "rollback" / PAGE).write_bytes(candidate)
        diff_path = TX / "DIFF_FILE.patch"
        diff_path.write_text("".join(difflib.unified_diff(
            original.decode().splitlines(keepends=True), candidate.decode().splitlines(keepends=True),
            fromfile="a/P1.esch2", tofile="b/P1.esch2")), encoding="utf-8", newline="")
        rollback = TX / "ROLLBACK.sh"
        rollback.write_text("""#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  printf 'usage: ROLLBACK.sh target-copy.esch2\\n' >&2
  exit 64
fi
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
case "$1" in
  /*|[A-Za-z]:/*) target_copy=$1 ;;
  *) target_copy=$(pwd)/$1 ;;
esac
test -f "$script_dir/BASELINE.esch2"
test -f "$target_copy"
cp "$script_dir/BASELINE.esch2" "$target_copy"
printf 'restored pristine schematic bytes\\n'
""", encoding="utf-8", newline="\n")
        rollback.chmod(0o755)
        info = dict(TARGET=str(target), original_project=str(source_folder), page_uuid=state["page_uuid"],
                    changed_field="R2.Value", parent_id=r2_id, baseline_value="10kΩ", modified_value="1kΩ",
                    original_sha256=baseline_hash, modified_sha256=hashlib.sha256(candidate).hexdigest(),
                    MODIFIED_FILE=str(modified_file), DIFF_FILE=str(diff_path),
                    VERIFICATION=str(TX / "VERIFICATION.txt"), ROLLBACK_FILE=str(rollback),
                    fixture_note="Value-only synthetic fault; original 10k MPN is retained, not a real 1k device substitution.",
                    completed=[])
        journal(info)
    # Older journals used ROLLBACK both for a path and for the observed result.
    # Preserve the completed result and migrate only the artifact path key.
    if "ROLLBACK_FILE" not in info:
        info["ROLLBACK_FILE"] = str(TX / "ROLLBACK.sh")
        journal(info)
    original_path = Path(info["TARGET"])
    if digest(original_path) != info["original_sha256"]:
        raise RuntimeError("Original target changed since freeze")
    reconstruction = TX / "patch-reconstruction"
    if "patch" not in info["completed"]:
        reconstruction.mkdir(exist_ok=True)
        (reconstruction / "P1.esch2").write_bytes((TX / "BASELINE.esch2").read_bytes())
        host("patch-apply", [PATCH, "--batch", "--forward", "-p1", "-i", Path(info["DIFF_FILE"]).as_posix()], cwd=reconstruction)
        if digest(reconstruction / "P1.esch2") != info["modified_sha256"]:
            raise RuntimeError("Diff did not reconstruct the candidate bytes")
        info["completed"].append("patch")
        journal(info)
    for label, expected in (("BASELINE", 0), ("MODIFIED", 2), ("ROLLBACK", 0)):
        if label in info["completed"]:
            continue
        if label == "ROLLBACK":
            restore_target = EXERCISE / "rollback" / PAGE
            host("rollback-script", [SH, Path(info["ROLLBACK_FILE"]).as_posix(), restore_target.as_posix()])
            restored = digest(restore_target)
            info["restored_sha256_before_native_open"] = restored
            if restored != info["original_sha256"]:
                raise RuntimeError("Rollback did not restore the original SHA-256")
            journal(info)
        path = export_native(label, EXERCISE / label.lower(), info)
        event = host(label, [sys.executable, ROOT / "scripts/check_divider_exercise.py", "--export", path,
                             "--contract", ROOT / "exercise-contract.json"], expected=expected)
        info[label] = json.loads(event["stdout"])
        if label == "ROLLBACK":
            info["restored_sha256_after_native_close"] = digest(EXERCISE / "rollback" / PAGE)
        info["completed"].append(label)
        journal(info)
    # Keep the final candidate in the requested modified state after rollback was tested elsewhere.
    Path(info["MODIFIED_FILE"]).write_bytes(modified_bytes((TX / "BASELINE.esch2").read_bytes(), info["parent_id"]))
    info["original_sha256_after"] = digest(original_path)
    info["final_modified_sha256"] = digest(Path(info["MODIFIED_FILE"]))
    if info["original_sha256_after"] != info["original_sha256"]:
        raise RuntimeError("Original bytes changed")
    if info["final_modified_sha256"] != info["modified_sha256"]:
        raise RuntimeError("Final candidate differs from the patch reconstruction")
    if info["restored_sha256_after_native_close"] != info["original_sha256"]:
        raise RuntimeError("Native rollback export changed the restored schematic bytes")
    info["controller_command"] = [sys.executable, str(Path(__file__).resolve())]
    journal(info)
    records = []
    for path in sorted((ROOT / "evidence/commands").glob("tx-*.json")):
        records.append((path, json.loads(path.read_text(encoding="utf-8"))))
    for name in ("patch-apply", "rollback-script", "BASELINE", "MODIFIED", "ROLLBACK"):
        path = TX / f"{name}-command.json"
        records.append((path, json.loads(path.read_text(encoding="utf-8"))))
    sections = ["CLI EXERCISE VERIFIED TRANSACTION — NOT A COMPLETED COMPETITION PRODUCT\n",
                json.dumps(info, ensure_ascii=False, indent=2),
                "\nTHEORY: ideal 3.3 V source; unloaded DC divider. Not a physical measurement or SPICE.\n",
                "FAULT: only R2.Value 10kΩ -> 1kΩ; 10k library device/MPN deliberately retained.\n",
                "INPUT: " + str(ROOT / "exercise-contract.json") + "\n" + (ROOT / "exercise-contract.json").read_text(encoding="utf-8")]
    for path, event in records:
        sections += ["\nEVIDENCE: " + str(path), "\nCOMMAND_ARRAY: " + json.dumps(event["argv"], ensure_ascii=False),
                     "\nEXIT_STATUS: " + str(event["exit_status"]), "\nLITERAL_STDOUT_BEGIN\n" + event["stdout"] + "LITERAL_STDOUT_END\n",
                     "LITERAL_STDERR_BEGIN\n" + event["stderr"] + "LITERAL_STDERR_END\n"]
    Path(info["VERIFICATION"]).write_text("\n".join(sections), encoding="utf-8")
    reopened = []
    for role, key in (("MODIFIED_FILE", "MODIFIED_FILE"), ("DIFF_FILE", "DIFF_FILE"),
                      ("VERIFICATION.txt", "VERIFICATION"), ("ROLLBACK.sh", "ROLLBACK_FILE")):
        path = Path(info[key])
        content = path.read_bytes()
        reopened.append(dict(role=role, path=str(path.resolve()), bytes=len(content), sha256=hashlib.sha256(content).hexdigest()))
    (TX / "roles.json").write_text(json.dumps(reopened, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    state = read_state()
    state.update(LAST_CONFIRMED_RESULT="CLI exercise baseline/modified/rollback executed; original bytes preserved",
                 NEXT_EXECUTABLE_ACTION="Complete application with participant login and true identity, then await project approval",
                 transaction_status=str(JOURNAL), transaction_complete=True)
    save_state(state)
    print(json.dumps(dict(result="EXERCISE_TRANSACTION_COMPLETE", reopened_roles=reopened,
                          behaviors={k:info[k]["status"] for k in ("BASELINE","MODIFIED","ROLLBACK")}), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
