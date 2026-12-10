"""Read-only CLI capability checks while the competition application is reviewed.

This is an environment / editor API exercise, not the competition product.
Every process result is kept verbatim, including unsuccessful attempts.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDA = Path("F:/嘉立创/lceda-pro/lceda-pro.exe")
OUT = ROOT / "evidence" / "readiness-20261209"


def run(label: str, args: list[str], timeout: int = 100):
    OUT.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    argv = [str(EDA), *args]
    try:
        p = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        event = dict(event="command_execution", label=label, argv=argv,
                     started_at=started, exit_status=p.returncode,
                     stdout=p.stdout, stderr=p.stderr)
    except subprocess.TimeoutExpired as exc:
        def text(value):
            return value.decode("utf-8", "replace") if isinstance(value, bytes) else value or ""
        event = dict(event="command_execution", label=label, argv=argv,
                     started_at=started, exit_status=None, timeout_seconds=timeout,
                     stdout=text(exc.stdout), stderr=text(exc.stderr))
    path = OUT / f"{label}.json"
    if path.exists():
        path = OUT / f"{label}-{dt.datetime.now().strftime('%H%M%S%f')}.json"
    path.write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = dict(label=label, evidence=str(path), exit_status=event["exit_status"],
                   stderr=event["stderr"])
    try:
        result = json.loads(event["stdout"].strip())
        summary["ok"] = result.get("ok") if isinstance(result, dict) else None
        summary["value"] = result.get("value") if isinstance(result, dict) else result
    except json.JSONDecodeError:
        result = event["stdout"]
        summary["stdout"] = result[:4000]
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    if event["exit_status"] != 0 or isinstance(result, dict) and result.get("ok") is False:
        raise RuntimeError(f"{label}: observed CLI failure; see {path}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["inspect", "doc"])
    parser.add_argument("--class-name")
    parser.add_argument("--method-name")
    opts = parser.parse_args()
    if opts.action == "inspect":
        run("doctor", ["doctor"])
        for name in ("SCH_PrimitiveComponent", "SCH_PrimitiveWire", "LIB_Device"):
            run("doc-" + name, ["doc", "api", "--class-name", name])
    else:
        args = ["doc", "api", "--class-name", opts.class_name]
        if opts.method_name:
            args += ["--method-name", opts.method_name]
        run("doc-" + opts.class_name + "-" + (opts.method_name or "class"), args)


if __name__ == "__main__":
    main()
