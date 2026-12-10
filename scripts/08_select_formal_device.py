"""Record a real native-library search without changing the bound candidate.

Only the already-created formal transaction is accepted. Completed selection is
reused after hash checks; neither source projects nor previous evidence is reset.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "native_export_integration", ROOT / "scripts/05_native_export_integration.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transaction", type=Path, required=True)
    args = parser.parse_args()
    transaction = args.transaction.resolve()
    status_path = transaction / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if status.get("schema") != "eda_guard.formal-candidate-transaction/v1":
        raise ValueError("An existing formal transaction is required")
    if status.get("selected_device_record"):
        recorded = Path(status["selected_device_record"])
        if native.sha(recorded) != status["selected_device_record_sha256"]:
            raise ValueError("Recorded library selection changed")
        print(json.dumps({"event": "reused_real_library_device", "record": str(recorded)}), flush=True)
        return 0
    output = transaction / "device-search" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output.mkdir(parents=True, exist_ok=False)
    execution = native.Execution(output)
    original_hashes = {label: native.sha(transaction / label / native.PAGE)
                       for label in ("BASELINE", "AUTHORIZED_ECO", "MISWIRE")}
    session_id = None
    try:
        execution.native("doctor", [str(native.CLI), "doctor"])
        manifest = next((transaction / "AUTHORIZED_ECO").glob("*.eprj3"))
        opened = execution.native("open", native.template("open", path=manifest.as_posix()))
        session_id = opened["value"]["sessionId"]
        project_uuid = hashlib.sha256(manifest.as_posix().encode("utf-8")).hexdigest()
        readiness = execution.native("select-page", native.template(
            "select", session=session_id, code=native.SELECT_PAGE_CODE,
            args=json.dumps({"projectUuid": project_uuid, "pageUuid": native.PAGE_UUID})),
            timeout=90)["value"]
        if readiness.get("ready") is not True:
            raise ValueError("The bound copied project/page did not become ready")
        keyword = "0603WAF1001T5E"
        result = execution.native("search", native.template(
            "select", session=session_id,
            code="return await eda.lib_Device.search(__CLI__.args.keyword);",
            args=json.dumps({"keyword": keyword})), timeout=90)
        devices = result["value"]
        native.write_json(output / "devices.json", devices)
        matching = [device for device in devices if device.get("name") == keyword]
        if len(matching) != 1:
            raise ValueError(f"Expected one exact library match; observed {len(matching)}")
        selected = matching[0]
        if not all(selected.get(key) for key in ("uuid", "libraryUuid", "supplierId")):
            raise ValueError("The exact library result has no complete native identity")
        detail = execution.native("device-detail", native.template(
            "select", session=session_id,
            code="return await eda.lib_Device.get(__CLI__.args.uuid, __CLI__.args.libraryUuid);",
            args=json.dumps(selected)), timeout=90)["value"]
        if not detail:
            raise ValueError("The selected native device has no library detail")
        native.write_json(output / "device-detail.json", detail)
        native.write_json(output / "selected-device.json", selected)
        status.update(status="REAL_LIBRARY_DEVICE_FOUND", selected_device=selected,
                      selected_device_record=str(output / "selected-device.json"),
                      selected_device_record_sha256=native.sha(output / "selected-device.json"),
                      selected_device_detail=str(output / "device-detail.json"),
                      selected_device_detail_sha256=native.sha(output / "device-detail.json"),
                      next_required="Read full native device data; replace R2 on the authorized copy, "
                                    "then export clean/miswire candidates with explicit contract migration.")
        print(json.dumps({"event": "real_library_device_found", "device": selected,
                          "evidence": str(output)}, ensure_ascii=False), flush=True)
    except Exception as exc:
        status.update(status="DEVICE_SELECTION_INCOMPLETE", selection_error=str(exc),
                      selection_evidence=str(output))
        print(str(exc), file=sys.stderr, flush=True)
    finally:
        if session_id:
            execution.native("close", native.template("close", session=session_id))
        after = {label: native.sha(transaction / label / native.PAGE)
                 for label in original_hashes}
        status["selection_candidate_schematics_unchanged"] = after == original_hashes
        if after != original_hashes:
            status.update(status="DEVICE_SELECTION_INCOMPLETE",
                          selection_error="Candidate bytes changed during read-only library selection")
        status["selection_evidence"] = str(output)
        native.write_json(status_path, status)
        checkpoint_path = ROOT / "checkpoint.json"
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        checkpoint.update(formal_candidate_transaction=str(transaction),
                          formal_candidate_transaction_created=True,
                          formal_device_selection_evidence=str(output),
                          formal_cases_complete=False,
                          LAST_CONFIRMED_RESULT="The approved formal transaction already exists. "
                                                + status["status"] + "; legacy results remain retained.",
                          NEXT_EXECUTABLE_ACTION="Reuse the existing formal transaction and real library "
                                                 "identity; perform native R2 replacement, explicit contract "
                                                 "migration, and clean/miswire verification.")
        # The directory-creation command has already run and must never be dispatched again.
        checkpoint.pop("pending_controller_command", None)
        native.write_json(checkpoint_path, checkpoint)
    return 0 if status["status"] == "REAL_LIBRARY_DEVICE_FOUND" else 3


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
