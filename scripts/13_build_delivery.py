"""Build and actually relocate a self-contained delivery of a PASS clean replay.

Only a new --output directory, its new sibling ZIP, and a new evidence directory
are written. The native editor is never opened, and nothing is published.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import email.parser
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "CG-001": ("BASELINE", 0, "baseline-contract.json"),
    "CG-002": ("AUTHORIZED_ECO", 2, "baseline-contract.json"),
    "CG-003-CLEAN": ("AUTHORIZED_ECO", 0, "eco-contract.json"),
    "CG-003-MISWIRE": ("MISWIRE", 2, "eco-contract.json"),
    "ROLLBACK": ("ROLLBACK", 0, "baseline-contract.json"),
}
EXPORTS = ("BASELINE", "MATERIAL_REFERENCE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK")
CONTROLS = {"authorization-origin.json", "authorization.json", "baseline-contract.json",
            "eco-contract.json", "identity.json"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def safe_path(root: Path, relative: str) -> Path:
    require(isinstance(relative, str) and bool(relative) and "\\" not in relative and ":" not in relative,
            "Expected a portable relative POSIX path")
    parts = PurePosixPath(relative).parts
    require(not relative.startswith("/") and all(part not in {"", ".", ".."} for part in relative.split("/")),
            "Unsafe relative path: " + relative)
    path = root.joinpath(*parts)
    require(path.resolve().is_relative_to(root.resolve()), "Path escaped its bound root: " + relative)
    require(not any(root.joinpath(*parts[:i]).is_symlink() for i in range(1, len(parts) + 1)),
            "Symlink is not a delivery input: " + relative)
    return path


def copy_file(source: Path, destination: Path, expected: str | None = None) -> None:
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    require(expected is None or digest == expected, "Source hash mismatch: " + str(source))
    destination.parent.mkdir(parents=True, exist_ok=True)
    require(not destination.exists(), "Copy destination already exists: " + str(destination))
    destination.write_bytes(raw)
    require(sha(destination) == digest, "Copy changed bytes: " + str(destination))


def copy_tree(source: Path, destination: Path) -> None:
    require(source.is_dir() and not source.is_symlink(), "Missing or linked source directory: " + str(source))
    for path in sorted(source.rglob("*")):
        require(not path.is_symlink(), "Linked input: " + str(path))
        if path.is_file():
            require(not any(part in {"__pycache__", "build", "venv", ".venv"} or part.endswith(".egg-info")
                            for part in path.relative_to(source).parts), "Unexpected cache in copied tree")
            require(path.suffix.lower() not in {".pyc", ".pdf"}, "Unexpected non-delivery input")
            copy_file(path, destination / path.relative_to(source))


class Execution:
    """Keep command arrays, literal bytes, decoded outputs, exits and times."""

    def __init__(self, output: Path):
        self.output, self.events = output, []

    def run(self, label: str, argv: list[str], *, timeout: int = 600,
            env_updates: dict[str, str] | None = None) -> dict:
        folder = self.output / "commands"
        folder.mkdir(exist_ok=True)
        prefix = folder / f"{len(self.events) + 1:02d}-{label}"
        event = {"event": "command_execution", "label": label, "argv": argv, "cwd": str(self.output),
                 "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        environment = None
        if env_updates:
            environment = os.environ.copy()
            environment.update(env_updates)
            event["environment_updates"] = env_updates
        write(prefix.with_suffix(".started.json"), event)
        started = time.perf_counter()
        try:
            result = subprocess.run(argv, cwd=self.output, capture_output=True, timeout=timeout, env=environment)
            stdout, stderr, exit_status = result.stdout, result.stderr, result.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            stdout = getattr(exc, "stdout", None) or b""
            stderr = getattr(exc, "stderr", None) or b""
            exit_status = None
            event["execution_error"] = {"type": type(exc).__name__, "message": str(exc)}
        event.update(exit_status=exit_status, wall_seconds=time.perf_counter() - started)
        for key, raw in (("stdout", stdout), ("stderr", stderr)):
            raw_path = prefix.with_suffix("." + key + ".bin")
            raw_path.write_bytes(raw)
            event[key] = raw.decode("utf-8", errors="backslashreplace")
            event[key + "_encoding"] = "utf-8; invalid bytes backslash-escaped; raw bytes retained"
            event[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
            event[key + "_raw"] = raw_path.relative_to(self.output).as_posix()
        command_path = prefix.with_suffix(".command.json")
        write(command_path, event)
        self.events.append({"path": command_path.relative_to(self.output).as_posix(), "sha256": sha(command_path),
                            "label": label, "exit_status": exit_status})
        print(json.dumps({"event": "command_finished", "label": label, "exit_status": exit_status,
                          "wall_seconds": round(event["wall_seconds"], 4)}), flush=True)
        require("execution_error" not in event, label + ": execution error; inspect retained command evidence")
        return event


PORTABLE_REPLAY = r'''"""Replay the bundled exports through an independently installed eda_guard.

Run with a venv interpreter and -I. The new output directory must be outside this
bundle. No source checkout, historical absolute path, EDA or network is used.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time

CASES = {
    "CG-001": ("BASELINE", 0, "baseline-contract.json"),
    "CG-002": ("AUTHORIZED_ECO", 2, "baseline-contract.json"),
    "CG-003-CLEAN": ("AUTHORIZED_ECO", 0, "eco-contract.json"),
    "CG-003-MISWIRE": ("MISWIRE", 2, "eco-contract.json"),
    "ROLLBACK": ("ROLLBACK", 0, "baseline-contract.json"),
}
EXPORTS = {"BASELINE", "MATERIAL_REFERENCE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK"}
CONTROLS = {"authorization-origin.json", "authorization.json", "baseline-contract.json",
            "eco-contract.json", "identity.json"}
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
load = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))

def require(condition, message):
    if not condition:
        raise ValueError(message)

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def safe_path(root, relative):
    require(isinstance(relative, str) and bool(relative) and "\\" not in relative and ":" not in relative,
            "Expected a portable relative POSIX path")
    parts = PurePosixPath(relative).parts
    require(not relative.startswith("/") and all(part not in {"", ".", ".."} for part in relative.split("/")),
            "Unsafe relative path: " + relative)
    path = root.joinpath(*parts)
    require(path.resolve().is_relative_to(root.resolve()), "Path escaped bound bundle: " + relative)
    require(not any(root.joinpath(*parts[:i]).is_symlink() for i in range(1, len(parts) + 1)),
            "Symlink is not a replay input: " + relative)
    return path

def verify_bundle(bundle):
    record = load(bundle / "MANIFEST.sha256.json")
    require(record.get("schema") == "eda_guard.delivery-manifest/v1", "Wrong bundle manifest schema")
    require(isinstance(record.get("files"), list) and bool(record["files"]), "Empty bundle manifest")
    seen = set()
    for item in record["files"]:
        relative = item["path"]
        path = safe_path(bundle, relative)
        require(relative != "MANIFEST.sha256.json" and relative.casefold() not in seen,
                "Duplicate or self-referencing bundle entry: " + relative)
        seen.add(relative.casefold())
        require(path.is_file() and path.stat().st_size == item["size"] and sha(path) == item["sha256"],
                "Bundle hash/size mismatch: " + relative)
    require({"replay.py", "verify_installed.py", "replay-inputs.json", "delivery.json", "license", "readme.md"}
            <= seen, "Required bundle files are missing from the manifest")
    return {"file_count": len(seen), "manifest_sha256": sha(bundle / "MANIFEST.sha256.json")}

def validate_inputs(bundle):
    manifest = load(bundle / "replay-inputs.json")
    require(manifest.get("schema") == "eda_guard.clean-replay-inputs/v1", "Wrong replay inputs schema")
    require(set(manifest["cases"]) == set(CASES) and set(manifest["exports"]) == EXPORTS,
            "Exactly five fixed cases and five export sets are required")
    require(set(manifest["frozen_control_hashes"]) == CONTROLS, "Wrong frozen control set")
    provenance = {}
    for item in manifest["provenance"]:
        relative = item["copy"]
        path = safe_path(bundle, relative)
        require(relative not in provenance and path.is_file() and sha(path) == item["sha256"],
                "Changed or duplicate copied input: " + relative)
        provenance[relative] = item["sha256"]
    expected = {"inputs/transaction-status.source.json", "inputs/selected-device-detail.json"}
    for name, digest in manifest["frozen_control_hashes"].items():
        relative = "inputs/controls/" + name
        expected.add(relative)
        require(provenance.get(relative) == digest, "Frozen control mismatch: " + name)
    for label in EXPORTS:
        item = manifest["exports"][label]
        for kind, suffix in (("netlist", "net"), ("bom", "bom.csv")):
            relative = "inputs/exports/" + label + "/divider." + suffix
            require(item[kind] == relative and provenance.get(relative) == item[kind + "_sha256"],
                    "Export path or digest mismatch: " + label + "/" + kind)
            expected.add(relative)
    for label, (export_label, exit_status, contract) in CASES.items():
        case = manifest["cases"][label]
        relative = "inputs/original-reports/" + label + ".json"
        expected.add(relative)
        require(case == {"export": export_label, "expected_exit": exit_status,
                         "expected_status": "REJECT" if exit_status else "PASS", "contract": contract,
                         "original_report": relative}, "Fixed case definition changed: " + label)
    require(set(provenance) == expected, "The complete fixed input set is required")
    require(provenance["inputs/transaction-status.source.json"] == manifest["source_status_sha256"],
            "Source status digest mismatch")
    return manifest

class Execution:
    def __init__(self, output):
        self.output, self.events = output, []

    def run(self, label, argv, timeout=300):
        folder = self.output / "commands"
        folder.mkdir(exist_ok=True)
        prefix = folder / ("%02d-%s" % (len(self.events) + 1, label))
        event = {"event": "command_execution", "label": label, "argv": argv, "cwd": str(self.output),
                 "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        write(prefix.with_suffix(".started.json"), event)
        started = time.perf_counter()
        try:
            result = subprocess.run(argv, cwd=self.output, capture_output=True, timeout=timeout)
            stdout, stderr, exit_status = result.stdout, result.stderr, result.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            stdout = getattr(exc, "stdout", None) or b""
            stderr = getattr(exc, "stderr", None) or b""
            exit_status = None
            event["execution_error"] = {"type": type(exc).__name__, "message": str(exc)}
        event.update(exit_status=exit_status, wall_seconds=time.perf_counter() - started)
        for key, raw in (("stdout", stdout), ("stderr", stderr)):
            raw_path = prefix.with_suffix("." + key + ".bin")
            raw_path.write_bytes(raw)
            event[key] = raw.decode("utf-8", errors="backslashreplace")
            event[key + "_encoding"] = "utf-8; invalid bytes backslash-escaped; raw bytes retained"
            event[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
            event[key + "_raw"] = raw_path.relative_to(self.output).as_posix()
        path = prefix.with_suffix(".command.json")
        write(path, event)
        self.events.append({"path": path.relative_to(self.output).as_posix(), "sha256": sha(path),
                            "label": label, "exit_status": exit_status})
        print(json.dumps({"event": "command_finished", "label": label, "exit_status": exit_status}), flush=True)
        require("execution_error" not in event, label + ": execution error; evidence retained")
        return event

PROBE = r"""
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import site
import sys
import eda_guard
import eda_guard.formal_acceptance
distribution = metadata.distribution("eda-guard")
prefix = Path(sys.prefix).resolve()
module = Path(eda_guard.__file__).resolve()
assert sys.version_info >= (3, 10)
assert sys.flags.isolated == 1
assert sys.prefix != sys.base_prefix
assert site.ENABLE_USER_SITE is False
assert module.is_relative_to(prefix), (str(module), str(prefix))
assert not distribution.requires, distribution.requires
entry = [item for item in distribution.entry_points if item.group == "console_scripts" and item.name == "eda-guard"]
assert len(entry) == 1 and entry[0].value == "eda_guard.cli:main"
cfg = (prefix / "pyvenv.cfg").read_text(encoding="utf-8").lower()
assert "include-system-site-packages = false" in cfg
files = {"eda_guard/" + path.name: hashlib.sha256(path.read_bytes()).hexdigest()
         for path in sorted(module.parent.glob("*.py"))}
print(json.dumps({"python": sys.executable, "version": sys.version, "prefix": sys.prefix,
                  "base_prefix": sys.base_prefix, "module": str(module), "sys_path": sys.path,
                  "isolated": sys.flags.isolated, "user_site_enabled": site.ENABLE_USER_SITE,
                  "version_installed": distribution.version, "requires_dist": distribution.requires or [],
                  "console_entry": entry[0].value, "pyvenv_cfg": cfg, "module_sha256": files}, indent=2))
"""

def replay(bundle, output, manifest, execution):
    delivery = load(bundle / "delivery.json")
    probe = execution.run("probe-installed-package", [sys.executable, "-I", "-X", "utf8", "-c", PROBE])
    require(probe["exit_status"] == 0, "Use a separate venv with the bundled wheel already installed")
    isolation = json.loads(probe["stdout"])
    expected_source = {item["path"]: item["sha256"] for item in delivery["package_source"]["files"]
                       if item["path"].startswith("eda_guard/")}
    require(isolation["version_installed"] == delivery["version"] and isolation["module_sha256"] == expected_source,
            "Installed package differs from the verified bundled source")
    write(output / "installed-package.json", isolation)
    reports = output / "reports"
    reports.mkdir()
    controls = output / "inputs/controls"
    events = {}
    for label, (export_label, expected_exit, contract) in CASES.items():
        argv = [sys.executable, "-I", "-X", "utf8", "-m", "eda_guard", "--baseline",
                str(output / manifest["exports"]["BASELINE"]["netlist"]), "--candidate",
                str(output / manifest["exports"][export_label]["netlist"]), "--contract", str(controls / contract),
                "--baseline-contract", str(controls / "baseline-contract.json"),
                "--identity", str(controls / "identity.json"), "--pretty", "--output", str(reports / (label + ".json"))]
        if label != "CG-001":
            argv.extend(["--authorization", str(controls / "authorization.json")])
        event = execution.run(label, argv)
        report_path = reports / (label + ".json")
        events[label] = {"exit_status": event["exit_status"], "expected_exit": expected_exit,
                         "matches_expected": event["exit_status"] == expected_exit,
                         "report_sha256": sha(report_path) if report_path.is_file() else None}
    accepted = execution.run("installed-strict-bom-fingerprint",
                             [sys.executable, "-I", "-X", "utf8", str(output / "verify_installed.py"), str(output)])
    result = {"cases": events, "installed_acceptance_exit": accepted["exit_status"],
              "worker_sha256": sha(output / "verify_installed.py")}
    write(output / "replay-results.json", result)
    require(all(item["matches_expected"] for item in events.values()) and accepted["exit_status"] == 0,
            "Replay or strict acceptance failed; inspect preserved command evidence")
    strict = load(output / "installed-acceptance.json")
    require(strict["status"] == "PASS" and strict["errors"] == [] and set(strict["cases"]) == set(CASES)
            and set(strict["bom"]) == EXPORTS and set(strict["fingerprints"]) == EXPORTS,
            "Strict acceptance did not cover every fixed case/export")
    for label, (_, exit_status, _) in CASES.items():
        case = strict["cases"][label]
        require(case["strict_acceptance_passed"] is True and case["exit_code"] == exit_status
                and case["status"] == ("REJECT" if exit_status else "PASS"), "Strict case mismatch: " + label)
    return result

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new directory outside the bundle")
    args = parser.parse_args(argv)
    bundle = Path(__file__).resolve().parent
    output = args.output.resolve()
    try:
        require(not output.is_relative_to(bundle) and not bundle.is_relative_to(output),
                "The new replay output must be outside and separate from the bundle")
        integrity = verify_bundle(bundle)
        manifest = validate_inputs(bundle)
        output.mkdir(parents=True, exist_ok=False)
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": {"type": type(exc).__name__, "message": str(exc)}},
                         ensure_ascii=True), file=sys.stderr)
        return 1
    execution = Execution(output)
    started = time.perf_counter()
    summary = {"schema": "eda_guard.portable-replay/v1", "status": "RUNNING", "bundle": str(bundle),
               "output": str(output), "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
               "bundle_integrity": integrity, "runner_sha256": sha(Path(__file__)),
               "scope": {"installed_package_only": True, "native_eda_rerun": False, "network": False,
                         "spice": False, "physical_measurement": False, "release_signoff": False}}
    write(output / "summary.json", summary)
    try:
        shutil.copytree(bundle / "inputs", output / "inputs")
        shutil.copyfile(bundle / "replay-inputs.json", output / "replay-inputs.json")
        shutil.copyfile(bundle / "verify_installed.py", output / "verify_installed.py")
        validate_inputs(output)
        summary["replay"] = replay(bundle, output, manifest, execution)
        require(verify_bundle(bundle) == integrity, "Bundle changed while replaying")
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="FAIL", error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        summary.update(commands=execution.events, wall_seconds=time.perf_counter() - started,
                       ended_at=dt.datetime.now(dt.timezone.utc).isoformat())
        write(output / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(output / "summary.json")}, ensure_ascii=True), flush=True)
    return 0 if summary["status"] == "PASS" else 1

if __name__ == "__main__":
    raise SystemExit(main())
'''


README = r'''# EdaGuard 0.1.0 — AI 硬件修改的导出网表验收门禁

#嘉立创EDA AI生态热身赛

本包包含零运行依赖的 Python CLI、MIT 源码、回归用例、五个完整原生工程、
冻结的授权/身份/契约、原始网表与 BOM、正式报告和可搬移回放器。
它检查 AI 提出的 ECO 是否有明确授权、是否满足旧/新电气契约，以及是否保留受保护拓扑。

## 离线安装与真实回放

需要 Python 3.10 或更高版本，并由它创建**全新、不包含系统 site-packages** 的 venv。
已实际验证的解释器版本记录在 `evidence/clean-replay-reference/installation.json`；
最低版本声明与静态语法检查不等于已经实际测试所有 Python 版本。
以下命令在解压后的本包根目录运行。安装的是随包 wheel，无需联网或构建工具。

Windows PowerShell：

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -I -m pip install --isolated --disable-pip-version-check --no-index --no-deps '.\wheels\eda_guard-0.1.0-py3-none-any.whl'
& '.\.venv\Scripts\python.exe' -I -X utf8 '.\replay.py' --output '..\eda-guard-replay-new'
```

Linux/macOS：

```sh
python3 -m venv .venv
.venv/bin/python -I -m pip install --isolated --disable-pip-version-check --no-index --no-deps wheels/eda_guard-0.1.0-py3-none-any.whl
.venv/bin/python -I -X utf8 replay.py --output ../eda-guard-replay-new
```

`--output` 必须是包外尚不存在的新目录。回放首先验证 `MANIFEST.sha256.json` 的全部文件，
再把冻结输入复制到输出目录，核对已安装模块的 SHA，通过 `python -I -m eda_guard`
重新运行五个案例。它保留每次执行的 argv、cwd、时间、退出码、原始 stdout/stderr 字节和 SHA，
再调用随包原版 `verify_installed.py` 验证报告、BOM、显式身份映射与端点拓扑指纹。
历史证据内的原绝对路径仅说明出处，回放不会访问它们。回放不调用 EDA 或网络。

成功条件：新输出的 `summary.json` 为 `PASS`，`installed-acceptance.json` 为 `PASS` 且 `errors` 为空。
清单用于检测文件损坏；它本身不是外部签名或软件真实性认证。

| 案例 | 候选 | 契约 | 应有状态 / 退出码 |
|---|---|---|---|
| CG-001 | BASELINE | 原基线 | PASS / 0 |
| CG-002 | AUTHORIZED_ECO | 原基线 | REJECT / 2 |
| CG-003-CLEAN | AUTHORIZED_ECO | 授权新契约 | PASS / 0 |
| CG-003-MISWIRE | MISWIRE | 授权新契约 | REJECT / 2 |
| ROLLBACK | ROLLBACK | 原基线 | PASS / 0 |

退出码 2 表示门禁按预期拒绝候选；上述两个拒绝案例也是验收的一部分。
独立 `MATERIAL_REFERENCE` 为器件声明/BOM 约束提供来源，不充当新的验收契约。

## 内容与进一步检查

- `product_draft/`：已验证源码、`pyproject.toml`、MIT、`tests/` 与 `cases/`。
- `inputs/`、`replay-inputs.json`：22 个原始输入，含五组真实 netlist/BOM、冻结控制、独立物料详情与五个正式报告。
- `formal_cases/transaction-20261211-approved/`：五个完整原生工程、正式 patch、状态与成功操作证据。使用支持 `.eprj3` 的原工具打开工程；本包不声称已完成 KiCad 格式迁移。
- `transaction/ROLLBACK.sh` 与同级 `BASELINE.esch2`：逐字节恢复脚本与原始字节。先复制候选到包外，再执行 `sh transaction/ROLLBACK.sh /path/to/candidate-copy.esch2`。脚本的作用对象是传入的现有副本。
- [正式项目报告](formal_cases/transaction-20261211-approved/REPORT.zh-CN.md)：随包收录已存在的报告，并保留其相对证据链接。
- `evidence/clean-replay-reference/`：先前独立 venv 安装/回放的原始结果与命令记录；不包含 venv。
- `evidence/baseline-final/` 与 `transaction/{BASELINE,MODIFIED,ROLLBACK}/`：旧 Value-only 故障练习的**回归 fixture**，与正式物料 ECO 案例区分。
- `scripts/`：原生工作流/构建脚本的源码快照，供审阅；可搬移回放使用根目录 `replay.py`。

源码回归检查（会按测试自身设计读取随包源码与旧 fixture）：

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
& '.\.venv\Scripts\python.exe' -I -X utf8 -m unittest discover -s '.\product_draft\tests' -v
```

这两项环境设置让测试创建的子 Python 也输出 UTF-8，避免 Windows 默认编码与中文路径冲突。
运行测试后的缓存不会改变清单中已登记文件的 SHA。正式回放的导入只来自 venv 已安装 wheel。

## 结果范围与许可

电气计算针对 **3.3 V 理想源、空载、线性电阻分压器**；具体单位、容差和阈值以冻结契约为准。
原生 DRC 的历史结果与软件门禁分开记录：MISWIRE 的原生 DRC 即使为 0，端点拓扑门禁仍拒绝它。
BOM 结论属于导出声明与基线声明约束的一致性检查，不代表厂家规格、实物或采购真伪验证。
没有进行 SPICE 仿真、实物测量、制板制造签核。本包不表示已公开发布、已报名或已提交赛事。

本项目 Python 源码和自编文档采用根目录 `LICENSE` 的 MIT 许可。
原生工程中的第三方库/器件资源保留其来源与原有权利；此处不替它们重新授予 MIT 许可。
'''


def validate_replay(replay: Path) -> tuple[dict, dict, dict]:
    summary = load(replay / "summary.json")
    installation = load(replay / "installation.json")
    manifest = load(replay / "replay-inputs.json")
    strict = load(replay / "installed-acceptance.json")
    require(summary.get("schema") == "eda_guard.clean-replay/v1" and summary.get("status") == "PASS",
            "A completed PASS clean replay is required")
    require(strict.get("status") == "PASS" and strict.get("errors") == []
            and set(strict["cases"]) == set(CASES), "Clean strict acceptance is incomplete")
    require(set(manifest["cases"]) == set(CASES) and set(manifest["exports"]) == set(EXPORTS),
            "Wrong fixed case/export set")
    require(set(manifest["frozen_control_hashes"]) == CONTROLS, "Wrong control set")
    seen = set()
    for item in manifest["provenance"]:
        path = safe_path(replay, item["copy"])
        require(item["copy"] not in seen and sha(path) == item["sha256"], "Changed replay input")
        seen.add(item["copy"])
    require(len(seen) == 22, "Expected the complete 22-file fixed input set")
    for label, (export_label, expected_exit, contract) in CASES.items():
        case = manifest["cases"][label]
        require(case == {"export": export_label, "expected_exit": expected_exit,
                         "expected_status": "REJECT" if expected_exit else "PASS", "contract": contract,
                         "original_report": "inputs/original-reports/" + label + ".json"}, "Wrong case: " + label)
        require(summary["replay"]["cases"][label]["exit_status"] == expected_exit
                and strict["cases"][label]["strict_acceptance_passed"] is True
                and strict["cases"][label]["exit_code"] == expected_exit, "Unaccepted case: " + label)
    worker_hash = sha(replay / "verify_installed.py")
    require(worker_hash == summary["replay"]["worker_sha256"] == load(replay / "replay-results.json")["worker_sha256"],
            "Strict worker changed after clean acceptance")
    wheel = safe_path(replay, installation["wheel"].replace("\\", "/"))
    require(sha(wheel) == installation["wheel_sha256"], "Verified wheel bytes changed")
    package = load(replay / "package-source.json")
    require(package == installation["source"], "Conflicting source provenance")
    for item in package["files"]:
        require(sha(safe_path(replay / "source", item["path"])) == item["sha256"], "Frozen source changed")
    with zipfile.ZipFile(wheel) as archive:
        metadata_names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        require(len(metadata_names) == 1, "Invalid wheel metadata")
        metadata = email.parser.BytesParser().parsebytes(archive.read(metadata_names[0]))
        require(metadata["Name"] == "eda-guard" and metadata["Version"] == "0.1.0"
                and not metadata.get_all("Requires-Dist"), "Unexpected wheel identity/dependencies")
        for item in package["files"]:
            if item["path"].startswith("eda_guard/"):
                require(hashlib.sha256(archive.read(item["path"])).hexdigest() == item["sha256"],
                        "Wheel differs from verified source: " + item["path"])
    return manifest, installation, package


def snapshot(replay: Path, output: Path) -> dict:
    manifest, installation, package = validate_replay(replay)
    transaction = Path(manifest["source_transaction"]).resolve()
    require(transaction.is_relative_to(ROOT / "formal_cases"), "Unexpected native transaction location")
    state = load(transaction / "status.json")
    require(sha(transaction / "status.json") == manifest["source_status_sha256"], "Native status changed since replay")
    require(state["status"] == "PASS" and state["formal_cases_passed"] is True
            and state["authorization_precedes_candidate_changes"] is True, "Unaccepted native transaction")

    for item in package["files"]:
        copy_file(safe_path(replay / "source", item["path"]), safe_path(output / "product_draft", item["path"]), item["sha256"])
    copy_file(replay / "source/LICENSE", output / "LICENSE")
    for folder in ("tests", "cases"):
        source = ROOT / "product_draft" / folder
        for path in sorted(source.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                copy_file(path, output / "product_draft" / folder / path.relative_to(source))
    copy_file(ROOT / "product_draft/BOM_CHECKS.md", output / "product_draft/BOM_CHECKS.md")
    copy_tree(replay / "inputs", output / "inputs")
    copy_file(replay / "replay-inputs.json", output / "replay-inputs.json")
    copy_file(replay / "verify_installed.py", output / "verify_installed.py")
    wheel = safe_path(replay, installation["wheel"].replace("\\", "/"))
    wheel_relative = "wheels/" + wheel.name
    copy_file(wheel, output / wheel_relative, installation["wheel_sha256"])

    clean_evidence = output / "evidence/clean-replay-reference"
    for name in ("summary.json", "installation.json", "package-source.json", "replay-inputs.json",
                 "replay-results.json", "installed-acceptance.json"):
        copy_file(replay / name, clean_evidence / name)
    copy_tree(replay / "commands", clean_evidence / "commands")
    copy_tree(replay / "reports", clean_evidence / "reports")

    formal_relative = transaction.relative_to(ROOT)
    formal_destination = output / formal_relative
    copy_file(transaction / "status.json", formal_destination / "status.json", manifest["source_status_sha256"])
    native_projects = {}
    successful_runs = set()
    for label in EXPORTS:
        original = transaction / label
        copy_tree(original, formal_destination / label)
        exported = state["exports"][label]
        schematic = original / "sch/Schematic1/P1.esch2"
        require(sha(schematic) == exported["schematic_sha256_after_close"], "Native project changed: " + label)
        native_projects[label] = {"project": (formal_relative / label / Path(exported["copied_project"]).name).as_posix(),
                                  "schematic_sha256": sha(schematic), "netlist_sha256": exported["netlist_sha256"]}
        run_dir = Path(exported["netlist"]).parent.parent
        require(run_dir.is_relative_to(transaction / "runs"), "Unexpected native evidence run")
        successful_runs.add(run_dir)
        copy_tree(Path(exported["netlist"]).parent, output / Path(exported["netlist"]).parent.relative_to(ROOT))
    for case in state["cases"].values():
        report = Path(case["report"])
        require(sha(report) == case["report_sha256"], "Formal report changed after acceptance")
        successful_runs.add(report.parent)
    for run_dir in sorted(successful_runs):
        for path in sorted(run_dir.iterdir()):
            if path.is_file() and path.suffix in {".json", ".bin", ".py"}:
                copy_file(path, output / path.relative_to(ROOT))
    patch = state["patch_reconstruction"]
    copy_file(Path(patch["patch"]), formal_destination / "AUTHORIZED_ECO.patch", patch["patch_sha256"])
    copy_file(Path(patch["rebuilt_file"]), output / Path(patch["rebuilt_file"]).relative_to(ROOT), patch["rebuilt_file_sha256"])
    for name in ("formal_bom_checks", "protected_topology_fingerprints"):
        path = Path(state[name])
        destination = output / path.relative_to(ROOT)
        if not destination.exists():
            copy_file(path, destination)
    for name in CONTROLS:
        copy_file(transaction / "controls" / name, formal_destination / "controls" / name,
                  manifest["frozen_control_hashes"][name])

    for relative in ("evidence/baseline-final/divider.net", "transaction/BASELINE/divider.net",
                     "transaction/BASELINE/divider-bom.csv", "transaction/MODIFIED/divider.net",
                     "transaction/MODIFIED/divider-bom.csv", "transaction/ROLLBACK/divider.net",
                     "transaction/ROLLBACK/divider-bom.csv", "transaction/ROLLBACK.sh", "transaction/BASELINE.esch2"):
        copy_file(ROOT / relative, output / relative)
    require(sha(output / "transaction/BASELINE.esch2") == state["rollback_bytes_verified"]["sha256"]
            == native_projects["BASELINE"]["schematic_sha256"] == native_projects["ROLLBACK"]["schematic_sha256"],
            "Rollback sibling bytes do not restore the formal baseline")
    (output / "transaction/ROLLBACK.sh").chmod(0o755)
    for path in sorted((ROOT / "scripts").iterdir()):
        if path.is_file() and path.suffix in {".py", ".js"}:
            copy_file(path, output / "scripts" / path.name)
    report = transaction / "REPORT.zh-CN.md"
    if report.is_file():
        copy_file(report, output / report.relative_to(ROOT))
        # Retain the report's actual relative evidence links, including the two
        # historical clean-replay results and the observed dispatcher event.
        for relative in re.findall(r"\]\(([^)]+)\)", report.read_text(encoding="utf-8-sig")):
            require(":" not in relative and not relative.startswith("/"), "Unexpected report link")
            source = (report.parent / relative).resolve()
            require(source.is_relative_to(ROOT) and source.exists(), "Missing/out-of-project report evidence")
            destination = output / source.relative_to(ROOT)
            if source.is_file() and not destination.exists():
                copy_file(source, destination)
            require(destination.exists(), "Unbundled report link: " + relative)
            if source.name.endswith(".command.json"):
                for suffix in ("stdout.bin", "stderr.bin", "started.json"):
                    sibling = source.with_name(source.name.replace(".command.json", "." + suffix))
                    copied = output / sibling.relative_to(ROOT)
                    if sibling.is_file() and not copied.exists():
                        copy_file(sibling, copied)
    (output / "README.md").write_text(README, encoding="utf-8")
    (output / "replay.py").write_text(PORTABLE_REPLAY, encoding="utf-8")
    ast.parse(PORTABLE_REPLAY, filename="replay.py", feature_version=(3, 10))
    delivery = {"schema": "eda_guard.delivery/v1", "version": "0.1.0", "status": "PACKAGED",
                "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "reference_clean_replay": {"source": str(replay), "summary_sha256": sha(replay / "summary.json"),
                                           "copied_to": "evidence/clean-replay-reference"},
                "wheel": {"path": wheel_relative, "sha256": sha(wheel)}, "package_source": package,
                "strict_worker_sha256": sha(replay / "verify_installed.py"),
                "native_projects": native_projects, "formal_patch_sha256": patch["patch_sha256"],
                "report_included": report.is_file(), "report_path": report.relative_to(ROOT).as_posix() if report.is_file() else None,
                "legacy_fixtures": "Old Value-only regression; not the formal material ECO",
                "scope": {"native_eda_rerun": False, "network": False, "physical_measurement": False,
                          "spice": False, "manufacturing_signoff": False, "published": False, "contest_submitted": False}}
    write(output / "delivery.json", delivery)
    return {"installation": installation, "delivery": delivery}


def make_manifest(output: Path) -> dict:
    files = []
    for path in sorted(output.rglob("*")):
        if path.is_file():
            relative = path.relative_to(output).as_posix()
            safe_path(output, relative)
            files.append({"path": relative, "size": path.stat().st_size, "sha256": sha(path)})
    require(len({item["path"].casefold() for item in files}) == len(files), "Case-colliding delivery files")
    result = {"schema": "eda_guard.delivery-manifest/v1", "algorithm": "SHA-256", "files": files,
              "note": "Manifest excludes itself; external ZIP SHA is recorded by the build evidence"}
    write(output / "MANIFEST.sha256.json", result)
    for item in load(output / "MANIFEST.sha256.json")["files"]:
        path = safe_path(output, item["path"])
        require(path.stat().st_size == item["size"] and sha(path) == item["sha256"], "Manifest re-open mismatch")
    return result


def archive_bundle(output: Path, archive_path: Path) -> None:
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                relative = path.relative_to(output).as_posix()
                info = zipfile.ZipInfo.from_file(path, (Path(output.name) / relative).as_posix())
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | (0o755 if relative.endswith(".sh") else 0o644)) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def relocate(archive_path: Path, output: Path, evidence: Path, execution: Execution, installation: dict) -> dict:
    temporary = Path(tempfile.mkdtemp(prefix="eda-guard portable 中文 "))
    with zipfile.ZipFile(archive_path) as archive:
        require(archive.testzip() is None, "ZIP CRC verification failed")
        seen = set()
        for info in archive.infolist():
            safe_path(temporary, info.filename)
            require(info.filename.casefold() not in seen, "Duplicate ZIP entry")
            seen.add(info.filename.casefold())
            if info.filename.endswith("/transaction/ROLLBACK.sh"):
                require(((info.external_attr >> 16) & 0o777) == 0o755, "Rollback executable ZIP mode missing")
        archive.extractall(temporary)
    extracted = temporary / output.name
    registered = load(extracted / "MANIFEST.sha256.json")["files"]
    for item in registered:
        path = safe_path(extracted, item["path"])
        require(path.stat().st_size == item["size"] and sha(path) == item["sha256"], "Extracted file changed")
    require(sha(extracted / "MANIFEST.sha256.json") == sha(output / "MANIFEST.sha256.json"), "Extracted manifest changed")
    python = Path(installation["python"])
    require(python.is_file(), "The original clean replay venv is needed for the observed relocation check")
    replay_output = temporary / "独立回放 output"
    event = execution.run("extracted-portable-replay", [str(python), "-I", "-X", "utf8", str(extracted / "replay.py"),
                                                        "--output", str(replay_output)])
    require(event["exit_status"] == 0, "Extracted portable replay failed")
    summary = load(replay_output / "summary.json")
    acceptance = load(replay_output / "installed-acceptance.json")
    require(summary["status"] == "PASS" and acceptance["status"] == "PASS" and acceptance["errors"] == [],
            "Extracted portable replay did not pass strict acceptance")
    require([summary["replay"]["cases"][label]["exit_status"] for label in CASES] == [0, 2, 0, 2, 0],
            "Wrong relocated case exits")
    copied_evidence = evidence / "portable-replay"
    shutil.copytree(replay_output, copied_evidence)
    tests = execution.run("extracted-source-regression", [str(python), "-I", "-X", "utf8", "-m", "unittest", "discover",
                                                          "-s", str(extracted / "product_draft/tests"), "-v"],
                          env_updates={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    require(tests["exit_status"] == 0, "Extracted source regression failed; inspect the literal command evidence")
    for item in registered:
        require(sha(safe_path(extracted, item["path"])) == item["sha256"], "Registered extracted bytes changed after tests")
    return {"extracted_bundle": str(extracted), "original_replay_output": str(replay_output),
            "portable_replay_evidence": str(copied_evidence), "summary_sha256": sha(copied_evidence / "summary.json"),
            "acceptance_sha256": sha(copied_evidence / "installed-acceptance.json"), "case_exits": [0, 2, 0, 2, 0],
            "strict_status": acceptance["status"], "strict_errors": acceptance["errors"], "regression_exit": tests["exit_status"],
            "registered_files_unchanged_after_execution": True,
            "scope": "Actual ZIP extraction into a new Unicode/space path; installed venv module replay; no native EDA"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, required=True, help="completed PASS clean replay directory")
    parser.add_argument("--output", type=Path, required=True, help="new delivery directory; never overwritten")
    args = parser.parse_args(argv)
    replay, output = args.replay.resolve(), args.output.resolve()
    archive_path = output.with_name(output.name + ".zip")
    require(not output.exists() and not archive_path.exists(), "Delivery directory and sibling ZIP must both be new")
    require(output.is_relative_to(ROOT / "releases"), "Delivery output must stay in this project's releases directory")
    require(not output.is_relative_to(replay) and not replay.is_relative_to(output), "Replay source and delivery overlap")
    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    evidence = ROOT / "evidence" / ("delivery-build-" + run_id)
    evidence.mkdir(parents=True, exist_ok=False)
    execution = Execution(evidence)
    summary = {"schema": "eda_guard.delivery-build/v1", "status": "RUNNING", "source_replay": str(replay),
               "output": str(output), "zip": str(archive_path), "evidence": str(evidence),
               "started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "runner_sha256": sha(Path(__file__))}
    started = time.perf_counter()
    write(evidence / "summary.json", summary)
    try:
        output.mkdir(parents=True, exist_ok=False)
        snapshotted = snapshot(replay, output)
        manifest = make_manifest(output)
        summary.update(file_count=len(manifest["files"]), uncompressed_file_bytes=sum(item["size"] for item in manifest["files"]),
                       manifest_sha256=sha(output / "MANIFEST.sha256.json"),
                       report_included=snapshotted["delivery"]["report_included"])
        archive_bundle(output, archive_path)
        summary.update(zip_sha256=sha(archive_path), zip_size=archive_path.stat().st_size)
        summary["relocation"] = relocate(archive_path, output, evidence, execution, snapshotted["installation"])
        require(sha(archive_path) == summary["zip_sha256"], "Archive changed during relocation check")
        for item in load(output / "MANIFEST.sha256.json")["files"]:
            require(sha(safe_path(output, item["path"])) == item["sha256"], "Delivery file changed during verification")
        summary["status"] = "PASS"
    except Exception as exc:
        summary.update(status="FAIL", error={"type": type(exc).__name__, "message": str(exc)})
    finally:
        summary.update(commands=execution.events, wall_seconds=time.perf_counter() - started,
                       ended_at=dt.datetime.now(dt.timezone.utc).isoformat())
        write(evidence / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(evidence / "summary.json"),
                      "output": str(output), "zip": str(archive_path)}, ensure_ascii=True), flush=True)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
