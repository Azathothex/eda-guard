# BOM 只读一致性检查

此模块复放已有嘉立创 EDA 原生导出的 BOM 与 Protel 网表，不启动 EDA。
文件虽以 `.csv` 命名，当前已观察到的格式是 UTF-8、Tab 分隔的 TSV。

```python
from pathlib import Path
from eda_guard import parse_netlist
from eda_guard.bom import baseline_material_constraints, check_bom

transaction = Path("../transaction")
baseline_path = transaction / "BASELINE/divider.net"
baseline = parse_netlist(baseline_path.read_bytes(), source_name=str(baseline_path))
constraints = baseline_material_constraints(baseline, resistor_refs={"R1", "R2"})

case = transaction / "MODIFIED"
candidate = parse_netlist((case / "divider.net").read_bytes())
result = check_bom((case / "divider-bom.csv").read_bytes(), candidate, constraints)
print(result.status)
print([finding.code for finding in result.findings])
```

从 `product_draft` 目录运行上例，旧 MODIFIED 输入的预期结果为
`REJECT`、`MATERIAL_VALUE_CONFLICT`。该输入中的 BOM 与网表都声明 R2
为 1kΩ，却继续使用基线中声明为 10kΩ 的同一 MPN 和供应商料号；仅核对两个
导出文件彼此相等不能发现这个矛盾。

校验内容包括逐行 Quantity 与显式位号个数、行内及跨行位号去重、完整位号集、
Value、封装、厂家和供应商身份字段。分组 BOM 与逐个列出的 BOM 均可解析。
连接器允许原网表缺少 Value、BOM 中 Value 为空；MPN 从
`Manufacturer Part` 读取，不能用库名称 `PARTTYPE` 替代。

`BaselineMaterialConstraints` 仅表示**基线声明约束**。它记录选定基线的源名称和
SHA-256，并由调用者明确指定哪些器件为电阻，不根据位号猜测器件类型。
它不证明厂家规格、真实物料参数、器件选型或物理样品已经验证。
新物料没有对应声明时为 `BLOCKED`；已知矛盾为 `REJECT`。
若必要证据同时缺失，`BLOCKED` 优先，并保留已观察到的冲突 findings。

结果中的 `material_constraint_source_sha256` 是声明来源网表的 SHA-256，
不是独立厂商资料或序列化约束文件的哈希。检查不修改任何输入。

测试从 `product_draft` 目录运行：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  -B -m unittest discover -s tests -p test_bom.py -v
```
