"""Render an honest, silent playback of verified CLI records, never a desktop capture.

Uses existing Pillow and FFmpeg. Source files are read-only; only a new --output
directory is written. All displayed engineering values come from verified records.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1920, 1080, 24
BG = "#0b1420"
PANEL = "#111f30"
TEXT = "#eef4fa"
MUTED = "#a1b3c8"
CYAN = "#5ae0df"
GREEN = "#76e5b5"
ORANGE = "#ffbe72"
RED = "#ff8c98"
CASES = {"CG-001": ("BASELINE", 0), "CG-002": ("AUTHORIZED_ECO", 2),
         "CG-003-CLEAN": ("AUTHORIZED_ECO", 0), "CG-003-MISWIRE": ("MISWIRE", 2),
         "ROLLBACK": ("ROLLBACK", 0)}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(value, message: str):
    if not value:
        raise ValueError(message)


def write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class Evidence:
    def __init__(self, output: Path):
        self.output = output
        self.files = []

    def copy(self, path: Path, relative: str, expected: str | None = None) -> Path:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        require(expected is None or digest == expected, "Source hash mismatch: " + str(path))
        destination = self.output / "sources" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        self.files.append({"source": str(path.resolve()), "copy": str(destination.relative_to(self.output)),
                           "sha256": digest, "bytes": len(raw)})
        return destination


def collect(transaction: Path, replay: Path, assets: Path, output: Path):
    evidence = Evidence(output)
    state = load(evidence.copy(transaction / "status.json", "transaction-status.json"))
    require(state.get("status") == "PASS" and state.get("formal_cases_passed") is True,
            "Formal transaction is not PASS")
    summary = load(evidence.copy(replay / "summary.json", "clean-summary.json"))
    require(summary.get("status") == "PASS", "Clean replay is not PASS")
    acceptance = load(evidence.copy(replay / "installed-acceptance.json", "installed-acceptance.json"))
    require(acceptance.get("status") == "PASS" and acceptance.get("errors") == [],
            "Installed strict acceptance did not pass")
    install = load(evidence.copy(replay / "installation.json", "installation.json"))
    require(sha(replay / install["wheel"]) == install["wheel_sha256"], "Wheel changed")
    require(install["isolation"]["user_site_enabled"] is False
            and "include-system-site-packages = false" in install["isolation"]["pyvenv_cfg"],
            "Installation is not isolated")
    evidence.copy(replay / "replay-inputs.json", "replay-inputs.json")
    reports = {}
    events = {}
    for label, (export_label, expected_exit) in CASES.items():
        record = state["cases"][label]
        require(record["exit_status"] == expected_exit and record.get("strict_acceptance_passed") is True,
                "Formal case was not accepted: " + label)
        report = load(evidence.copy(Path(record["report"]), "reports/" + label + ".json",
                                    record["report_sha256"]))
        require(report["sources"]["baseline"]["sha256"] == state["exports"]["BASELINE"]["netlist_sha256"]
                and report["sources"]["candidate"]["sha256"] == state["exports"][export_label]["netlist_sha256"],
                "Report source binding differs: " + label)
        require(report["exit_code"] == expected_exit, "Report exit differs: " + label)
        native_event = load(evidence.copy(Path(record["evidence"]), "commands/native-" + label + ".json"))
        require(native_event["exit_status"] == expected_exit, "Native report process differs: " + label)
        entry = next(item for item in summary["commands"] if item["label"] == label)
        event_path = replay / entry["path"]
        event = load(evidence.copy(event_path, "commands/installed-" + label + ".json", entry["sha256"]))
        require(event["exit_status"] == expected_exit
                and summary["replay"]["cases"][label]["matches_expected"] is True,
                "Installed command differs: " + label)
        reports[label], events[label] = report, event
    controls = {}
    for name, digest in state["frozen_control_hashes"].items():
        controls[name] = load(evidence.copy(transaction / "controls" / name, "controls/" + name, digest))
    require(controls["authorization-origin.json"]["pin_changes_authorized"] is False,
            "This demonstration must not authorize pin changes")
    auth = controls["authorization.json"]["authorizations"]
    require(all(not item["field"].startswith("pin.") for item in auth), "Pin change in authorization")
    require({item["code"] for item in reports["CG-002"]["findings"]}
            == {"NOMINAL_OUTPUT_OUT_OF_RANGE", "WORST_CASE_OUT_OF_RANGE"},
            "CG-002 is not the intended voltage-only rejection")
    require(len(reports["CG-003-MISWIRE"]["unauthorized_changes"]) == 2
            and {item["code"] for item in reports["CG-003-MISWIRE"]["findings"]}
            == {"UNAUTHORIZED_CHANGE", "TOPOLOGY_MISMATCH"}, "Wrong miswire rejection")
    topology = load(evidence.copy(Path(state["protected_topology_fingerprints"]), "topology.json"))
    evidence.copy(Path(state["formal_bom_checks"]), "bom-checks.json")
    rollback = load(evidence.copy(Path(state["rollback_bytes_verified"]["evidence"]), "commands/rollback-bytes.json"))
    require(rollback["exit_status"] == 0 and state["rollback_bytes_verified"]["sha256"]
            == state["source_schematic_sha256"], "Rollback bytes did not match baseline")
    for label in ("BASELINE", "AUTHORIZED_ECO", "MISWIRE", "ROLLBACK"):
        exported = state["exports"][label]
        evidence.copy(Path(exported["netlist"]), "exports/" + label + ".net", exported["netlist_sha256"])
        evidence.copy(Path(exported["bom"]), "exports/" + label + "-bom.csv", exported["bom_sha256"])
    detail = load(evidence.copy(Path(state["selected_device_detail"]), "selected-device-detail.json",
                                state["selected_device_detail_sha256"]))
    # The baseline PNG is checked against the actual successful native CLI response.
    baseline_path = ROOT / "evidence/baseline-final/divider.png"
    baseline_event_path = ROOT / "evidence/commands/baseline-final-export.json"
    baseline_event = load(evidence.copy(baseline_event_path, "commands/baseline-png-export.json"))
    native_value = json.loads(baseline_event["stdout"])["value"]
    require(baseline_event["exit_status"] == 0 and base64.b64decode(native_value["picture"]["base64"])
            == baseline_path.read_bytes(), "Baseline image differs from actual native response")
    image_netlist = output / "sources/images/BASELINE-image-event.net"
    image_netlist.parent.mkdir(parents=True, exist_ok=True)
    image_netlist.write_bytes(native_value["netlist"]["text"].encode("utf-8"))
    evidence.files.append({"source": str(baseline_event_path),
        "extraction": "json.loads(stdout)['value']['netlist']['text'].encode('utf-8')",
        "copy": str(image_netlist.relative_to(output)), "sha256": sha(image_netlist),
        "bytes": image_netlist.stat().st_size})
    # The early native PNG event emits the same attributes in a different order.
    # Preserve both raw hashes and compare complete parsed electrical content in
    # the verified installed package, rather than pretending the bytes match.
    compare_code = r'''
import hashlib,json,re,sys
from pathlib import Path
from eda_guard import parse_netlist
def normalized(path):
 p=parse_netlist(Path(path).read_bytes())
 return {"format_version":p.format_version,
         "components":{ref:{key:item.value for key,item in component.attributes.items()}
                       for ref,component in p.components.items()},
         "nets":sorted(("<generated-net>" if re.fullmatch(r"\$[0-9]+N[0-9]+",net.name) else net.name,
                        sorted((pin.designator,pin.physical_pin,pin.pin_type)
                                        for pin in net.connections)) for net in p.nets)}
a,b=normalized(sys.argv[1]),normalized(sys.argv[2])
assert a==b,"Native PNG-event electrical content differs from formal baseline"
raw=json.dumps(a,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")
print(json.dumps({"status":"PASS","normalization":"Complete component attribute maps and physical-pin/pin-type nets; explicit net names preserved; generated $1N2/$1N1 aliases, attribute order and line endings normalized", "normalized_sha256":hashlib.sha256(raw).hexdigest()}))
'''
    compared = execute(output, "baseline-png-electrical-content", [install["python"], "-I", "-X", "utf8", "-c",
                        compare_code, str(image_netlist), state["exports"]["BASELINE"]["netlist"]])
    write(output / "baseline-png-content-comparison.json", json.loads(compared["stdout"]))
    images = {"BASELINE": evidence.copy(baseline_path, "images/BASELINE.png")}
    asset_summary = load(evidence.copy(assets / "summary.json", "native-assets-summary.json"))
    require(asset_summary.get("status") == "PASS", "Native demonstration images are not ready")
    for label in ("AUTHORIZED_ECO", "MISWIRE"):
        item = asset_summary["images"][label]
        require(item["schematic_sha256_before"] == item["schematic_sha256_after"]
                == state["exports"][label]["source_schematic_sha256"], "Image export changed source bytes")
        images[label] = evidence.copy(Path(item["path"]), "images/" + label + ".png", item["sha256"])
        event = load(evidence.copy(assets / (label + "-png.command.json"),
                                   "commands/" + label + "-png-export.json"))
        require(event["exit_status"] == 0, "Native image export process failed")
    write(output / "source-manifest.json", {"schema": "eda_guard.demo-source-manifest/v1",
          "files": evidence.files, "display_policy": "Real CLI record playback; fields are excerpts, not complete stdout; image crops are documented; no desktop recording, synthetic typing, audio or physical measurement."})
    return {"state": state, "reports": reports, "events": events, "controls": controls,
            "authorization": auth, "topology": topology, "installation": install,
            "device": detail, "images": images}


FONTS = {}


def font(size: int, mono=False, bold=False):
    key = size, mono, bold
    if key not in FONTS:
        name = "consolab.ttf" if mono and bold else "consola.ttf" if mono else "msyhbd.ttc" if bold else "msyh.ttc"
        FONTS[key] = ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
    return FONTS[key]


class Canvas:
    def __init__(self, number, title, subtitle):
        self.image = Image.new("RGB", (W, H), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.bounds = []
        for x in range(0, W, 80):
            self.draw.line((x, 0, x, H), fill="#102033", width=1)
        for y in range(0, H, 80):
            self.draw.line((0, y, W, y), fill="#102033", width=1)
        self.draw.rectangle((0, 0, W, 10), fill=CYAN)
        self.text("电路护航  /  EDA GUARD", 96, 40, 1050, 28, CYAN, bold=True)
        self.text("真实 CLI 命令记录回放", 1340, 40, 490, 28, MUTED)
        self.text(title, 96, 102, 1730, 62, TEXT, bold=True, max_bottom=197)
        self.text(subtitle, 100, 198, 1724, 29, MUTED, max_bottom=252)
        self.draw.line((96, 964, 1824, 964), fill="#30435a", width=2)
        self.text("字段节选与解释排版  ·  完整 argv / stdout / stderr / 哈希见随附证据", 96, 983, 1530, 24, MUTED, max_bottom=1030)
        self.text(f"{number:02d} / 09", 1660, 980, 164, 27, CYAN, mono=True, max_bottom=1030)

    def text(self, value, x, y, width, size=34, fill=TEXT, mono=False, bold=False,
             gap=12, max_bottom=945):
        f = font(size, mono, bold)
        lines = []
        for paragraph in str(value).split("\n"):
            current = ""
            for character in paragraph:
                if current and self.draw.textlength(current + character, font=f) > width:
                    lines.append(current)
                    current = character
                else:
                    current += character
            lines.append(current)
        for line in lines:
            bbox = self.draw.textbbox((x, y), line, font=f)
            require(bbox[2] <= x + width + 3 and bbox[3] <= max_bottom,
                    f"Text would be cropped: {line!r} at {bbox}")
            self.draw.text((x, y), line, font=f, fill=fill)
            self.bounds.append({"text": line, "bbox": list(bbox), "size": size})
            y += size + gap
        return y

    def card(self, box, accent=None):
        self.draw.rounded_rectangle(box, 20, fill=PANEL, outline="#2a3e55", width=2)
        if accent:
            self.draw.rounded_rectangle((box[0], box[1], box[0] + 7, box[3]), 3, fill=accent)

    def badge(self, value, x, y, color, width=300):
        self.draw.rounded_rectangle((x, y, x + width, y + 66), 12, fill=color)
        self.text(value, x + 18, y + 10, width - 30, 32, BG, mono=True, bold=True)

    def native_image(self, path, box):
        source = Image.open(path).convert("RGB")
        # Exclude the sheet border/title block, retaining the saturated drawing.
        pixels = source.load()
        xs, ys = [], []
        for y in range(45, int(source.height * .70)):
            for x in range(45, source.width - 45):
                r, g, b = pixels[x, y]
                if max(r, g, b) - min(r, g, b) > 110 and min(r, g, b) < 120:
                    xs.append(x); ys.append(y)
        require(xs and ys, "Cannot find native drawing content")
        crop = (max(30, min(xs) - 45), max(30, min(ys) - 35),
                min(source.width - 30, max(xs) + 60), min(source.height - 30, max(ys) + 42))
        native = source.crop(crop)
        native.thumbnail((box[2] - box[0] - 40, box[3] - box[1] - 40), Image.Resampling.LANCZOS)
        # Upscale small screenshots so their drawing uses the intended view area.
        factor = min((box[2] - box[0] - 40) / native.width, (box[3] - box[1] - 40) / native.height)
        if factor > 1:
            native = native.resize((round(native.width * factor), round(native.height * factor)), Image.Resampling.LANCZOS)
        self.draw.rounded_rectangle(box, 16, fill="#f8f8f6")
        px = box[0] + (box[2] - box[0] - native.width) // 2
        py = box[1] + (box[3] - box[1] - native.height) // 2
        self.image.paste(native, (px, py))
        return {"source": str(path), "crop_pixels": list(crop), "display_box": list(box),
                "note": "Actual native PNG, cropped to drawing; original retained under sources/images."}


def shown_command(event, width=85):
    argv = event["argv"]
    lines = ["python -I -m eda_guard"]
    for flag in ("--baseline", "--candidate", "--contract", "--baseline-contract", "--authorization"):
        if flag in argv:
            path = Path(argv[argv.index(flag) + 1])
            name = path.parent.name + "/" + path.name if flag in ("--baseline", "--candidate") else path.name
            lines.append(flag + " " + name)
    return "\n".join(lines)


def storyboard(data, output):
    state, reports, controls = data["state"], data["reports"], data["controls"]
    old, new = controls["baseline-contract.json"], controls["eco-contract.json"]
    images = data["images"]
    scenes = []
    frame_dir = output / "frames"; frame_dir.mkdir()

    def finish(canvas, name, seconds, subtitle, sources, image_crops=None):
        number = len(scenes) + 1
        path = frame_dir / f"{number:02d}-{name}.png"
        canvas.image.save(path)
        scenes.append({"index": number, "id": name, "duration_seconds": seconds,
                       "start_seconds": sum(item["duration_seconds"] for item in scenes),
                       "subtitle": subtitle, "image": str(path.relative_to(output)),
                       "sha256": sha(path), "displayed_text_bounds": canvas.bounds,
                       "source_keys": sources, "native_image_crops": image_crops or []})

    c = Canvas(1, "电路护航：让每次改版可验收", "AI 或人工改原理图之后，逐项核对真实变化和明确要求。")
    c.text("只授权改一个阻值，\n也要检查输出要求与引脚连接。", 115, 300, 1650, 65, TEXT, bold=True, gap=22)
    for i, (title, detail, color) in enumerate([
            ("真实输入", "原生工程、网表与 BOM", CYAN),
            ("确定性验收", "属性授权 + 数值 + 拓扑", ORANGE),
            ("可复查证据", "命令、退出码与字节回滚", GREEN)]):
        x = 100 + i * 585
        c.card((x, 570, x + 550, 835), color)
        c.text(title, x + 28, 601, 488, 43, color, bold=True)
        c.text(detail, x + 28, 687, 485, 34)
    c.text("本片为真实 CLI 记录的视觉回放；非桌面实录，未进行硬件实测。", 108, 880, 1700, 29, MUTED)
    finish(c, "purpose", 10, "只改阻值也可能带来数值或连接问题。本片回放真实工程与命令记录。", ["transaction-status.json"])

    c = Canvas(2, "CG-001：先证明正确基线通过", "输入条件写进合约，端点拓扑与数值同时检查。")
    crop = c.native_image(images["BASELINE"], (98, 285, 1100, 875))
    c.card((1134, 285, 1824, 875), CYAN)
    c.badge("PASS  /  exit 0", 1165, 315, GREEN, 390)
    y = c.text(f"Vin = {old['input_voltage_v']} V\nR1 = R2 = 10 kΩ\n电阻容差：各 ±1%\n理想直流源 · 空载", 1168, 410, 610, 36, gap=14)
    r = reports["CG-001"]["candidate_rules"]
    c.text(f"理论输出 {r['nominal_output_v']} V\n最坏区间\n{r['worst_case_min_v']}–{r['worst_case_max_v']} V", 1168, y + 20, 610, 36, GREEN, gap=12)
    c.text("嘉立创 EDA 原生导出图（绘图区裁切）", 120, 895, 970, 28, MUTED)
    finish(c, "baseline", 14, "正确基线为10k/10k，精确3.3V输入，空载。理论输出1.65V，原要求通过。", ["reports/CG-001.json", "controls/baseline-contract.json"], [crop])

    c = Canvas(3, "真实换料：数值、MPN 与供应商身份一致", "独立材料参考先导出，再冻结逐字段授权，最后修改正式候选。")
    crop = c.native_image(images["AUTHORIZED_ECO"], (98, 285, 1020, 875))
    c.card((1052, 285, 1824, 875), ORANGE)
    old_component = state["mutations"]["CLEAN-REPLACE"]["result"]["before"]
    c.text("R2.Value", 1085, 316, 690, 37, CYAN, mono=True, bold=True)
    c.text(old_component["properties"]["Value"] + " → " + data["device"]["property"]["otherProperty"]["Value"], 1085, 374, 690, 55, ORANGE, bold=True)
    c.text("Manufacturer Part", 1085, 468, 690, 29, MUTED, mono=True)
    c.text(old_component["manufacturerId"] + "\n→ " + data["device"]["property"]["manufacturerId"], 1085, 516, 690, 32, TEXT, mono=True, gap=14)
    c.text("Supplier Part", 1085, 630, 690, 29, MUTED, mono=True)
    c.text(old_component["supplierId"] + " → " + data["device"]["property"]["supplierId"], 1085, 676, 690, 44, ORANGE, mono=True)
    c.text(f"精确授权 {len(data['authorization'])} 项属性\n没有授权任何引脚变化", 1085, 768, 690, 31, GREEN, gap=10)
    c.text("原生库与 BOM 声明一致；未验证实物。", 120, 895, 970, 28, MUTED)
    finish(c, "real-material", 12, "R2实际换成1k库器件C21190，身份与BOM同步。独立参考冻结11项属性授权，不授权引脚变化。", ["selected-device-detail.json", "controls/authorization.json", "commands/native-CG-002.json"], [crop])

    c = Canvas(4, "CG-002：真实换料仍要满足原电压要求", "同一份 1 kΩ 候选，继续使用原输出合约。")
    c.card((98, 285, 1035, 885), RED)
    c.badge("REJECT  /  exit 2", 133, 318, RED, 455)
    r = reports["CG-002"]["candidate_rules"]
    c.text(f"{r['nominal_output_v']} V", 140, 431, 840, 112, RED, bold=True)
    c.text(f"原名义要求：{old['nominal_min_v']}–{old['nominal_max_v']} V\n容差区间约 {float(r['worst_case_min_v']):.6f}–{float(r['worst_case_max_v']):.6f} V", 142, 596, 830, 33, TEXT, gap=18)
    c.text("仅两项电压规则拒绝\n属性变化均已精确授权", 142, 744, 830, 35, ORANGE, gap=14)
    c.card((1070, 285, 1824, 885), CYAN)
    c.text("真实命令参数节选", 1102, 320, 690, 35, CYAN, bold=True)
    c.text("路径仅显示末级目录 / 文件名", 1104, 380, 680, 24, MUTED)
    c.text(shown_command(data["events"]["CG-002"]), 1104, 434, 676, 27, TEXT, mono=True, gap=15)
    c.text("NOMINAL_OUTPUT_OUT_OF_RANGE\nWORST_CASE_OUT_OF_RANGE", 1104, 770, 676, 25, RED, mono=True, gap=15)
    finish(c, "voltage-reject", 14, "真实1k候选按原要求验收，0.3V超出原范围；精确命中名义与最坏容差两条电压规则。", ["reports/CG-002.json", "commands/installed-CG-002.json"])

    c = Canvas(5, "CG-003-CLEAN：新目标下，合法改版通过", "候选与换料授权不变，显式给出旧基线要求和新候选要求。")
    crop = c.native_image(images["AUTHORIZED_ECO"], (98, 285, 1055, 875))
    c.card((1088, 285, 1824, 875), GREEN)
    c.badge("PASS  /  exit 0", 1121, 317, GREEN, 400)
    c.text(f"候选新要求\n名义与最坏区间均在\n{new['nominal_min_v']}–{new['nominal_max_v']} V 内", 1122, 425, 650, 37, TEXT, gap=14)
    c.text(f"理论输出 {reports['CG-003-CLEAN']['candidate_rules']['nominal_output_v']} V\n{len(data['authorization'])} 项授权全部匹配\n越权变化：{len(reports['CG-003-CLEAN']['unauthorized_changes'])}", 1122, 630, 650, 35, GREEN, gap=15)
    c.text("没有把“发生变化”一律当作错误。", 116, 896, 1600, 30, MUTED)
    finish(c, "clean-eco", 14, "明确将候选要求改为0.29到0.31V，旧基线仍用原要求。同一1k候选通过，所有变化都在授权内。", ["reports/CG-003-CLEAN.json", "controls/eco-contract.json"], [crop])

    c = Canvas(6, "CG-003-MISWIRE：夹带输出接地，拒绝", "同一新要求、同一属性授权；实际新增跨接导线。")
    crop = c.native_image(images["MISWIRE"], (98, 285, 1045, 800))
    c.text("真实原生误接图（绘图区裁切）", 118, 817, 910, 28, MUTED)
    c.card((1078, 285, 1824, 920), RED)
    c.badge("REJECT  /  exit 2", 1110, 316, RED, 455)
    changes = reports["CG-003-MISWIRE"]["unauthorized_changes"]
    y = 422
    for change in sorted(changes, key=lambda item: item["component"]):
        y = c.text(change["component"] + " · " + change["field"], 1112, y, 660, 33, RED, mono=True)
        y = c.text(str(change["from_value"]) + " → " + str(change["to_value"]), 1112, y + 4, 660, 32, TEXT, mono=True)
        y += 18
    c.text("受保护输出端点并入 GND\n完整端点分区发生合并\nTOPOLOGY_MISMATCH", 1112, 681, 660, 31, ORANGE, gap=15)
    c.text("报告中的公式 0.3 V 仅是参数诊断，\n不是误接电路的实际输出。", 112, 869, 925, 28, ORANGE, gap=8)
    finish(c, "miswire-reject", 18, "实际导线把输出接到地。R1-2与R2-1越权并入GND，完整端点拓扑不符，因此拒绝。公式0.3V不是误接后的实际输出。", ["reports/CG-003-MISWIRE.json", "topology.json"], [crop])

    c = Canvas(7, "独立副本回滚：字节和电气行为同时恢复", "保留干净候选，另取副本执行已留存的 ROLLBACK.sh。")
    c.card((98, 285, 1824, 902), GREEN)
    c.badge("PASS  /  exit 0", 134, 318, GREEN, 410)
    c.text("restored pristine schematic bytes", 140, 433, 1630, 43, TEXT, mono=True)
    c.text("恢复后 SHA-256 = 原始页面 SHA-256", 140, 535, 1630, 38, GREEN, bold=True)
    digest = state["rollback_bytes_verified"]["sha256"]
    c.text(digest, 140, 606, 1625, 34, TEXT, mono=True)
    c.text(f"同原输出要求：{reports['ROLLBACK']['candidate_rules']['nominal_output_v']} V，PASS\n完整端点分区也恢复，与基线一致。", 140, 724, 1630, 38, GREEN, gap=19)
    finish(c, "rollback", 13, "回滚在独立副本执行。原理图字节SHA-256恢复一致，原合约下重新通过1.65V，完整端点分区也恢复。", ["commands/rollback-bytes.json", "reports/ROLLBACK.json", "topology.json"])

    c = Canvas(8, "安装后的包：独立 venv 复现五项结果", "安装位置、源文件哈希、报告、BOM 和端点指纹分别核对。")
    c.card((98, 285, 895, 915), CYAN)
    iso = data["installation"]["isolation"]
    c.text("eda-guard " + iso["version_installed"], 135, 322, 716, 48, CYAN, mono=True, bold=True)
    c.text("实际 Python " + iso["version"].split()[0] + "\n不继承系统 site-packages\nuser-site：关闭\n运行依赖：" + str(len(iso["requires_dist"])), 137, 420, 712, 34, TEXT, gap=20)
    c.text("wheel SHA-256（前 24 位）", 137, 675, 712, 27, MUTED)
    c.text(data["installation"]["wheel_sha256"][:24], 137, 722, 712, 34, CYAN, mono=True)
    c.text("首次构建缺依赖的失败亦保留。", 137, 827, 710, 29, ORANGE)
    c.card((929, 285, 1824, 915), GREEN)
    y = 322
    for label, (_, exit_code) in CASES.items():
        color = GREEN if exit_code == 0 else RED
        c.text(label, 967, y, 505, 31, TEXT, mono=True)
        c.text(reports[label]["status"] + " / " + str(exit_code), 1500, y, 290, 31, color, mono=True)
        y += 82
    c.text("严格报告 / BOM / 指纹：全部通过", 967, 794, 810, 33, GREEN, bold=True)
    c.text("离线回放使用真实导出，没有重启 EDA。", 967, 856, 810, 25, MUTED)
    finish(c, "installed-replay", 13, "在不继承系统包的新venv安装wheel，五项退出码为0、2、0、2、0；严格报告、BOM与拓扑指纹验收通过。", ["clean-summary.json", "installation.json", "installed-acceptance.json"])

    c = Canvas(9, "范围明确，交付可复查", "真实工程、确定性判断、失败保留与可逆改版。")
    c.card((98, 285, 1824, 920), CYAN)
    c.text("原生 EDA + 理论规则 + 证据链", 142, 330, 1620, 64, CYAN, bold=True)
    c.text("本次范围：理想直流源、空载、两只正线性电阻与显式容差。\n没有 SPICE、硬件实测或量产签核。\nBOM 一致性不等于厂家全部规格或实物鉴定。", 146, 473, 1600, 37, TEXT, gap=24)
    c.text("公开仓库、视频发布与赛事作品提交分别记录；本片尚未发布。", 146, 699, 1600, 32, ORANGE)
    c.text("#嘉立创EDA AI生态热身赛", 146, 807, 1600, 45, GREEN, bold=True)
    finish(c, "scope", 12, "所有结论限定于公开案例和声明模型，没有SPICE或实测。本地演示不等于已公开、已发布或赛事作品已提交。", ["transaction-status.json", "installed-acceptance.json"])
    require(sum(item["duration_seconds"] for item in scenes) == 120, "Storyboard duration differs")
    write(output / "storyboard.json", {"schema": "eda_guard.demo-storyboard/v1", "width": W, "height": H,
          "fps": FPS, "duration_seconds": 120, "scenes": scenes})
    return scenes


def srt_time(seconds):
    return f"{int(seconds)//3600:02d}:{int(seconds)//60%60:02d}:{int(seconds)%60:02d},000"


def execute(output, label, argv, timeout=600):
    started = time.perf_counter()
    event = {"event": "command_execution", "label": label, "argv": argv, "cwd": str(output),
             "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    write(output / (label + ".started.json"), event)
    process = subprocess.run(argv, cwd=output, capture_output=True, timeout=timeout,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    event.update(exit_status=process.returncode, wall_seconds=time.perf_counter() - started)
    for key, raw in (("stdout", process.stdout), ("stderr", process.stderr)):
        (output / (label + "." + key + ".bin")).write_bytes(raw)
        event[key] = raw.decode("utf-8", errors="backslashreplace")
        event[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
    write(output / (label + ".command.json"), event)
    require(process.returncode == 0, label + " failed; literal output retained")
    return event


def render(output, scenes):
    ffmpeg = shutil.which("ffmpeg") or "E:/DSH/tools/ffmpeg/bin/ffmpeg.exe"
    ffprobe = shutil.which("ffprobe") or "E:/DSH/tools/ffmpeg/bin/ffprobe.exe"
    concat = output / "frames.ffconcat"
    text = "ffconcat version 1.0\n"
    for scene in scenes:
        text += "file '" + scene["image"].replace("\\", "/") + "'\n"
        text += "duration " + str(scene["duration_seconds"]) + "\n"
    text += "file '" + scenes[-1]["image"].replace("\\", "/") + "'\n"
    concat.write_text(text, encoding="utf-8")
    srt = ""
    for index, scene in enumerate(scenes, 1):
        srt += f"{index}\n{srt_time(scene['start_seconds'])} --> {srt_time(scene['start_seconds'] + scene['duration_seconds'])}\n{scene['subtitle']}\n\n"
    (output / "demo.zh-CN.srt").write_text(srt, encoding="utf-8")
    video = output / "eda-guard-demo.zh-CN.mp4"
    execute(output, "render", [ffmpeg, "-hide_banner", "-nostdin", "-n", "-f", "concat", "-safe", "0",
            "-i", str(concat), "-vf", f"fps={FPS},format=yuv420p", "-t", "120", "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-movflags", "+faststart", str(video)])
    probe = execute(output, "ffprobe", [ffprobe, "-v", "error", "-show_streams", "-show_format",
                                       "-of", "json", str(video)])
    inspected = json.loads(probe["stdout"])
    write(output / "ffprobe.json", inspected)
    streams = [item for item in inspected["streams"] if item["codec_type"] == "video"]
    require(len(streams) == 1 and streams[0]["width"] == W and streams[0]["height"] == H
            and streams[0]["avg_frame_rate"] == f"{FPS}/1", "Encoded video dimensions or frame rate differ")
    require(abs(float(inspected["format"]["duration"]) - 120) < .05 and video.stat().st_size > 0,
            "Encoded video duration/size differs")
    require(not any(item["codec_type"] == "audio" for item in inspected["streams"]), "Unexpected audio")
    previews = output / "previews"; previews.mkdir()
    samples = [4, 17, 30, 43, 58, 72, 88, 101, 115]
    for index, timestamp in enumerate(samples, 1):
        destination = previews / f"{index:02d}-{timestamp:03d}s.jpg"
        execute(output, f"extract-{index:02d}", [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
                "-ss", str(timestamp), "-i", str(video), "-frames:v", "1", "-q:v", "2", str(destination)], timeout=60)
    return {"path": str(video), "sha256": sha(video), "bytes": video.stat().st_size,
            "duration_seconds": float(inspected["format"]["duration"]), "dimensions": [W, H],
            "fps": FPS, "audio": False, "previews": [str(path) for path in sorted(previews.glob("*.jpg"))]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transaction", required=True, type=Path)
    parser.add_argument("--replay", required=True, type=Path)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=False)
    summary = {"schema": "eda_guard.demo-export/v1", "status": "RUNNING", "output": str(output),
               "runner_sha256": sha(Path(__file__)), "mode": "Real CLI record playback; no desktop recording or physical measurement",
               "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    write(output / "summary.json", summary)
    try:
        data = collect(args.transaction.resolve(), args.replay.resolve(), args.assets.resolve(), output)
        scenes = storyboard(data, output)
        summary.update(video=render(output, scenes), status="PASS")
    except Exception as exc:
        summary.update(status="FAIL", error={"type": type(exc).__name__, "message": str(exc)})
    summary["ended_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    write(output / "summary.json", summary)
    print(json.dumps({"status": summary["status"], "summary": str(output / "summary.json"),
                      "video": summary.get("video"), "error": summary.get("error")}, ensure_ascii=False))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
