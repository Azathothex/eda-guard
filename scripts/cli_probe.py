"""CLI-only feasibility exercise; not the competition product implementation.

Use the installed JLCEDA CLI and retain unedited stdout/stderr for every call.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDA = Path("F:/嘉立创/lceda-pro/lceda-pro.exe")
STATE = ROOT / "checkpoint.json"


def read_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save_state(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def command(label, args, *, timeout=90):
    folder = ROOT / "evidence" / "commands"
    folder.mkdir(parents=True, exist_ok=True)
    argv = [str(EDA), *map(str, args)]
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        p = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        record = dict(event="command_execution", argv=argv, started_at=started,
                      exit_status=p.returncode, stdout=p.stdout, stderr=p.stderr)
    except subprocess.TimeoutExpired as exc:
        def text(value):
            return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")
        record = dict(event="command_execution", argv=argv, started_at=started,
                      exit_status=None, timed_out_seconds=timeout,
                      stdout=text(exc.stdout), stderr=text(exc.stderr))
    path = folder / f"{label}.json"
    # Never overwrite an earlier command result.
    if path.exists():
        path = folder / f"{label}-{dt.datetime.now().strftime('%H%M%S%f')}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    display = dict(label=label, evidence=str(path), **record)
    if len(display["stdout"]) > 8000:
        display["stdout"] = display["stdout"][:8000]
        display["stdout_preview_only"] = True
        display["full_stdout_characters"] = len(record["stdout"])
    print(json.dumps(display, ensure_ascii=False), flush=True)
    if record["exit_status"] != 0:
        raise RuntimeError(f"{label}: CLI process failed; see {path}")
    try:
        result = json.loads(record["stdout"].strip())
    except json.JSONDecodeError:
        return record["stdout"]
    if isinstance(result, dict) and result.get("ok") is False:
        raise RuntimeError(f"{label}: CLI returned ok:false; see {path}")
    return result


def invoke(label, code, args=None, *, timeout=90):
    session = read_state()["session_id"]
    argv = ["invoke", "--session", session, "--ext-uuid", "eda", "--code", code,
            "--timeout", str(min((timeout - 5) * 1000, 1800000))]
    if args is not None:
        argv += ["--args", json.dumps(args, ensure_ascii=False)]
    return command(label, argv, timeout=timeout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "invoke", "doc", "close"])
    parser.add_argument("--label", default="probe")
    parser.add_argument("--script", type=Path)
    parser.add_argument("--args", default="{}")
    parser.add_argument("--class-name")
    parser.add_argument("--method-name")
    opts = parser.parse_args()
    if opts.action == "start":
        state = read_state()
        if state.get("session_id") and not state.get("session_closed"):
            raise RuntimeError("Existing exercise session is recorded; reuse it instead of opening another.")
        result = command("open-headless", ["open", "--headless", "true"])
        sid = result.get("value", {}).get("sessionId")
        if not sid:
            raise RuntimeError("open did not return a sessionId")
        state.update(session_id=sid, session_closed=False,
                     ACTIVE_OBJECT="JLCEDA CLI feasibility exercise / competition application",
                     LAST_CONFIRMED_RESULT="Hidden editor session created by official CLI",
                     NEXT_EXECUTABLE_ACTION="Query environment and create disposable tutorial schematic",
                     INPUT_PATHS=[str(ROOT)], ACCEPTANCE_EVENT="Real netlist/BOM/DRC and reversible edit evidence")
        save_state(state)
        result = invoke("runtime-environment", "return {version: eda.sys_Environment.getEditorCurrentVersion(), isClient: eda.sys_Environment.isClient(), halfOffline: eda.sys_Environment.isHalfOfflineMode(), projectsPaths: await eda.sys_FileSystem.getProjectsPaths()};")
        state["environment"] = result["value"]
        save_state(state)
    elif opts.action == "invoke":
        if not opts.script:
            parser.error("--script is required")
        result = invoke(opts.label, opts.script.read_text(encoding="utf-8"), json.loads(opts.args))
        state = read_state()
        state[opts.label] = result.get("value")
        save_state(state)
    elif opts.action == "doc":
        args = ["doc", "api"]
        if opts.class_name:
            args += ["--class-name", opts.class_name]
        if opts.method_name:
            args += ["--method-name", opts.method_name]
        command(opts.label, args)
    elif opts.action == "close":
        state = read_state()
        command("session-close", ["session", "close", "--session", state["session_id"], "--destroy"])
        state["session_closed"] = True
        save_state(state)


if __name__ == "__main__":
    main()
