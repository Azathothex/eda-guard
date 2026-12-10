# 电路护航：改版电气验收工具（开发中）

用户于2026年12月11日确认立项审核通过。当前代码仍在开发，最新执行结果与原始证据见上级目录的 `STATUS.md` 和 `checkpoint.json`。

`eda_guard` 比较基线与改版网表，把每项属性、引脚网络变化与显式 ECO 授权对应，再按合约检查分压器拓扑、名义电压及最坏容差。器件身份须逐一声明；纯网名变化按端点集合处理。阻值使用 Decimal，解析区分 milli 与 mega，并保留长小数的精确值。

结果为 `PASS`、`REJECT` 或 `BLOCKED`。JSON 报告记录源文件 SHA-256、实际差分、未授权变更和逐项拒绝原因。BOM 模块另外核对数量、重复位号、Value、封装、MPN 与供应商字段，详见 [BOM_CHECKS.md](BOM_CHECKS.md)。其物料依据是显式的“基线声明约束”，不能当作已核实的厂家规格或实物参数。

在项目根目录运行完整测试：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  -m unittest discover -s '.\product_draft\tests' -v
```

离线门禁示例（使用已保存的真实导出网表）：

```powershell
Set-Location 'D:\Apps\codex++\projects\eda-proof-preflight\product_draft'
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' -m eda_guard `
  --baseline '..\evidence\baseline-final\divider.net' `
  --candidate '..\evidence\baseline-final\divider.net' `
  --contract '.\cases\divider_contract.json' `
  --identity '.\cases\identity-baseline.json' `
  --authorization '.\cases\authorization-empty.json' `
  --pretty --output '.\cases\baseline-report.json'
```

`python -m eda_guard` 是本工具的离线入口。报告 schema 为 `eda_guard.report/v1`；退出码为 PASS=0、REJECT=2、BLOCKED=3、输入错误=4。

授权 ECO 如果同时改变输出目标，用 `--baseline-contract old-contract.json` 显式指定旧基线要求，
用 `--contract new-contract.json` 指定新候选要求。干净候选与误接候选须使用同一份新合约。
报告的 `contracts.baseline`、`contracts.candidate` 分别保存实际读取的文件名和 SHA-256。
省略 `--baseline-contract` 时，仍按同一份 `--contract` 检查两份网表。
基线的拓扑、模型、参数与输出要求仍必须通过；基线输入未知或拓扑不符时保持 `BLOCKED`。
双合约不增加任何属性、物料身份或引脚修改权限，实际变化仍须逐字段授权。

原生导出验证从项目根目录运行，`--output` 必须指定尚不存在的新目录：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\05_native_export_integration.py' --output '.\evidence\native-demo-new'
```

该脚本在完整工程副本中执行 BASELINE、MODIFIED、ROLLBACK，实际调用本机 `lceda-pro` 导出网表/BOM及运行原生原理图 DRC，然后调用本工具门禁。它轮询实际工程 UUID 和目标图页，命令桥已连接不等于文档已加载。加载失败会保留错误，退出为 BLOCKED。

在同一批输入上恢复未完成阶段，已完成结果先核对哈希并保留：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\06_resume_native_export_integration.py' --run '.\evidence\native-demo-new'
```

三态原生集成完成后，对这批真实导出另外执行 BOM 验收：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\07_check_native_bom.py' --run '.\evidence\native-demo-new' `
  --output '.\evidence\native-bom-demo-new'
```

当前原生练习只改 `R2.Value: 10kΩ → 1kΩ`，保留原10kΩ料号。原理图的 `Name` 仍是公式 `={Value}`，导出时也随 Value 变化。报告保留这项 Name 差异及其未授权原因；原生验收只接受明确记录的这些差异，并且必须同时存在名义电压与容差电压越界，不能仅凭任意一次 REJECT 算成功。旧料号冲突仍须被 BOM 检查拒绝，原生 `ATTRMATCHCODE` 警告也会保留。

这是字段故障练习，尚不能替代正式的真实1kΩ物料替换与 CG-003 干净/误接对照案例。数值结果限定为精确3.3V理想源、空载线性分压器的理论验收；SPICE、实测、量产签核、公开发布和正式作品提交尚未完成。故障注入与回滚均在副本进行，原件保留。
