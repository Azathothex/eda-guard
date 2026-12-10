"""Export native schematic PNGs for the evidence playback, without saving edits."""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("native", ROOT / "scripts/05_native_export_integration.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)

PNG_CODE = """
const args = __CLI__.args;
await eda.dmt_EditorControl.openDocument(args.pageUuid);
await new Promise(resolve => setTimeout(resolve, 3000));
const picture = await eda.sch_ManufactureData.getPngFile('schematic-demo', {width: 1600});
if (!picture?.size) throw new Error('Native PNG export is empty.');
const encoded = await new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',')[1]);
  reader.onerror = reject;
  reader.readAsDataURL(picture);
});
return {pageUuid: args.pageUuid, picture: {name: picture.name, size: picture.size, base64: encoded},
  scope: 'Native schematic image export. No document save, netlist verification, SPICE or physical measurement.'};
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transaction", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tx = args.transaction.resolve()
    state = json.loads((tx / "status.json").read_text(encoding="utf-8"))
    if state.get("status") != "PASS" or state.get("formal_cases_passed") is not True:
        raise ValueError("An existing accepted formal transaction is required")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    execution = native.Execution(output)
    summary = {"schema": "eda_guard.native-demo-assets/v1", "status": "RUNNING", "images": {},
               "transaction": str(tx), "runner_sha256": native.sha(Path(__file__)),
               "scope": "Native schematic PNG exports from completed disposable candidates; no save or new electrical acceptance"}
    try:
        from PIL import Image

        for label in ("AUTHORIZED_ECO", "MISWIRE"):
            folder = tx / label
            page = folder / native.PAGE
            before = native.sha(page)
            if before != state["exports"][label]["source_schematic_sha256"]:
                raise ValueError(f"Completed {label} schematic hash changed")
            manifest, = folder.glob("*.eprj3")
            path = manifest.as_posix()
            opened = execution.native(label + "-open", native.template("open", path=path))
            session = opened["value"]["sessionId"]
            try:
                ready = execution.native(label + "-select", native.template(
                    "select", session=session, code=native.SELECT_PAGE_CODE,
                    args=json.dumps({"projectUuid": hashlib.sha256(path.encode("utf-8")).hexdigest(),
                                     "pageUuid": native.PAGE_UUID})), timeout=90)["value"]
                if ready.get("ready") is not True:
                    raise ValueError("Requested copied project and page were not ready")
                result = execution.native(label + "-png", native.template(
                    "select", session=session, code=PNG_CODE,
                    args=json.dumps({"pageUuid": native.PAGE_UUID})), timeout=120)["value"]
            finally:
                execution.native(label + "-close", native.template("close", session=session))
            raw = base64.b64decode(result["picture"]["base64"], validate=True)
            if len(raw) != result["picture"]["size"]:
                raise ValueError("Native PNG byte size does not match the returned File")
            destination = output / (label + ".png")
            destination.write_bytes(raw)
            with Image.open(destination) as image:
                image.verify()
            with Image.open(destination) as image:
                dimensions = list(image.size)
            after = native.sha(page)
            if after != before:
                raise ValueError("Read-only image export changed the native schematic bytes")
            summary["images"][label] = {"path": str(destination), "sha256": native.sha(destination),
                                        "bytes": len(raw), "dimensions": dimensions,
                                        "schematic_sha256_before": before, "schematic_sha256_after": after}
            native.write_json(output / "summary.json", summary)
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="FAIL", error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        native.write_json(output / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(output / "summary.json")}), flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
