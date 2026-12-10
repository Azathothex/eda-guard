# 电路护航：真实物料 ECO 与误接对照正式验收报告

本正式事务已完成。五项门禁运行的实际结果依次为 **PASS / 0、REJECT / 2、PASS / 0、REJECT / 2、PASS / 0**，全部通过严格报告验收；四组正式 BOM 检查通过，干净候选与回滚保持基线拓扑，误接候选出现精确的输出接地端点合并。补丁重建和独立副本回滚均已实际执行、核对字节哈希。随后从 wheel 安装到干净 venv 的五项离线回放也通过。

本报告只说明已执行的有限分压器案例。没有硬件实测、SPICE 或量产签核；本地验收完成不表示 GitHub 已公开、视频已发布或赛事作品已正式提交。

## 证据入口与核对范围

本目录为 `formal_cases/transaction-20261211-approved/`。主要入口如下；相对链接均从本报告所在目录解析。

| 证据 | 内容 |
| --- | --- |
| [status.json](status.json) | `status:PASS`、`formal_cases_passed:true`；五项 `strict_acceptance_passed:true`；冻结控制、导出、补丁及回滚记录 |
| [正式执行器事件](../../evidence/dispatch-formal-verification-20261211-052155-953646/runner.command.json) | 实际命令为 `10_formal_case_transaction.py --transaction … --stage verify`，exit 0、stderr 为空，保留复用已有成功导出的事件 |
| [最终正式运行目录](runs/20261211-052157-493198/) | 原生误接保存、网表/BOM/DRC 导出、误接门禁、回滚、补丁重建及其完整命令记录 |
| [BOM 检查](runs/20261211-052157-493198/bom-checks.json) | BASELINE、AUTHORIZED_ECO、MISWIRE、ROLLBACK 四组均 PASS |
| [受保护拓扑指纹](runs/20261211-052157-493198/protected-topology-fingerprints.json) | 完整端点分区、规范 UTF-8 JSON、SHA-256 |
| [干净安装回放总表](../../evidence/clean-replay-20261211-052507-095728/summary.json) | 14 条实际命令、五项退出码匹配、最终安装后验收 exit 0 |
| [安装后严格验收](../../evidence/clean-replay-20261211-052507-095728/installed-acceptance.json) | `status:PASS`、`errors:[]`；五项严格验收、五组含独立参考的 BOM/指纹检查 |

写本报告前已重新读取以上状态与结果、五份原始门禁报告、所有导出网表/BOM、五份冻结控制、当前源与候选原理图、补丁和重建文件，并逐项核对记录的 SHA-256。还核对了干净安装回放 14 条命令 JSON 及其 stdout/stderr 原始字节、wheel 和安装后验收 worker 的哈希。以独立读取的实际输入哈希再次调用 `validate_formal_report`，五份正式报告均被接受，没有启动新的 EDA 操作或覆盖完成结果。

本次读取时的状态文件 SHA-256 为 `019add16c9496cdbc0e5b296e24fa82f003df0ff0b2e709adfe3d9a3e3718ca1`。门禁报告 schema 为 `eda_guard.report/v1`。原生 CLI 的本次 doctor 记录 exit 0、`connected:true`、`versionMatch:true`，桥版本 `4.1.78.34f5b8d9`，见 [doctor.command.json](runs/20261211-052157-493198/doctor.command.json)。

## 输入、模型与两个明确要求

原生工程包含 R1、R2、J1。基线 R1=R2=10 kΩ，输入为精确的理想 3.3 V 直流源，输出空载；两电阻为正线性电阻，各有独立、对称、有界的 ±1% 容差。显式身份映射为 `J1→J1`、`R1→R1`、`R2→R2`；基线和候选均无未匹配器件。不会从 `Unique ID`、料号或坐标猜测跨快照身份。

原要求与 ECO 新要求分别保存在 [baseline-contract.json](controls/baseline-contract.json) 和 [eco-contract.json](controls/eco-contract.json)：

| 要求 | 名义输出允许范围 | 完整最坏容差区间必须落入 |
| --- | --- | --- |
| 原要求 | 1.64–1.66 V | 1.63–1.67 V |
| ECO 新要求 | 0.29–0.31 V | 0.29–0.31 V |

两要求的模型、输入和受保护拓扑相同。CG-002 与 CG-003-CLEAN 使用同一份真实候选导出，区别仅在明确选择的候选输出要求。所有案例的基线仍按原要求检查；新要求不会放宽器件属性或引脚网络的修改权限。

分压器的理论计算为：

```text
Vout = Vin × R2 / (R1 + R2)
Vmin = Vin × R2(1−t2) / [R1(1+t1) + R2(1−t2)]
Vmax = Vin × R2(1+t2) / [R1(1−t1) + R2(1+t2)]
```

电阻单位为 Ω，电压单位为 V，t1、t2 为无量纲容差，本次均取 0.01。规则以 Decimal 精度 50 计算：

| 合法分压拓扑下的阻值 | 名义输出 | 最坏容差下限 | 最坏容差上限 |
| --- | --- | --- | --- |
| R1=10 kΩ，R2=10 kΩ | 1.65 V | 1.6335 V | 1.6665 V |
| R1=10 kΩ，R2=1 kΩ | 0.3 V | 0.29458972046889089269612263300270513976555455365194 V | 0.30549954170485792850595783684692942254812098991751 V |

这些是明确假设下的理论值。显示位数和数值计算精度不等于硬件测量精度。负载、电源误差、温漂、功耗、瞬态及 ADC 采样行为不在本次模型内。

## 独立参考与精确的 11 项属性授权

本次把 R2 的真实库器件从 `0603WAF1002T5E` / `C25804` 更换为 `0603WAF1001T5E` / `C21190`，保留原引脚和连线。它不是旧练习中“仅改 Value、仍保留 10 kΩ 料号”的字段故障。

先在独立 `MATERIAL_REFERENCE` 工程中取得选定原生库器件的声明和导出，再冻结授权，随后才改变正式候选。状态中的 `authorization_precedes_candidate_changes:true` 与 [authorization-origin.json](controls/authorization-origin.json) 记录这项来源和顺序。独立参考原生网表 SHA-256 为 `5729f6e0eba2bf91d113ef44d8e8b4833e5847c675b2fefa660f0bedbe7ae933`，选定器件详情 SHA-256 为 `a08e1d5d03b6445f36d21b9b69d86eecbab52f0f9ac6c109f016e976542e516c`。参考与干净候选最终网表字节相同不表示从候选反推授权：它们分别由先前独立参考与之后正式候选原生导出，并保留各自工程和执行记录。

[authorization.json](controls/authorization.json) 仅授权 R2 下列 11 项逐字段、逐旧值/新值的属性变化；没有引脚或网络授权。字段大小写按真实导出保留，`DESCRIPTION` 与 `Description` 是两个独立字段。

| 字段 | 精确旧值 | 精确新值 |
| --- | --- | --- |
| `DESCRIPTION` | D10，逐字值见下方 | D1，逐字值见下方 |
| `Datasheet` | `https://item.szlcsc.com/datasheet/0603WAF1002T5E/26547.html` | `https://item.szlcsc.com/datasheet/0603WAF1001T5E/21904.html` |
| `Description` | D10，逐字值见下方 | D1，逐字值见下方 |
| `Device` | `0603WAF1002T5E` | `0603WAF1001T5E` |
| `LCSC Part Name` | `厚膜电阻 10kΩ ±1% 100mW` | `1kΩ ±1% 100mW 厚膜电阻` |
| `Manufacturer Part` | `0603WAF1002T5E` | `0603WAF1001T5E` |
| `Name` | `10kΩ` | `1kΩ` |
| `PARTTYPE` | `0603WAF1002T5E` | `0603WAF1001T5E` |
| `Supplier Part` | `C25804` | `C21190` |
| `Symbol` | `0603WAF1002T5E` | `0603WAF1001T5E` |
| `Value` | `10kΩ` | `1kΩ` |

以下两行分别是 D10 和 D1 的完整字段值，不含前缀标签：

```text
电阻类型:厚膜电阻;阻值:10kΩ;精度:±1%;功率:100mW;工作电压:75V;温度系数:±100ppm/℃;
电阻类型:厚膜电阻;阻值:1kΩ;精度:±1%;功率:100mW;工作电压:75V;温度系数:±100ppm/℃;
```

CG-002、CG-003-CLEAN、CG-003-MISWIRE 的属性差分恰好是这 11 项；没有漏项、额外属性差分或未使用授权。CG-001 和 ROLLBACK 无实际变更。允许更换 R2 的这些属性不等于允许其引脚或相邻网络变化。

## 五项实际结果

| 运行项 | 原生候选与要求 | 实际结果 / 退出码 | 严格验收核实的原因 |
| --- | --- | --- | --- |
| CG-001 | 基线对比自身，原要求 | PASS / 0 | 原完整拓扑、1.65 V、无实际差分、无 findings |
| CG-002 | 真实 R2=1 kΩ 候选，原要求 | REJECT / 2 | 仅 `NOMINAL_OUTPUT_OUT_OF_RANGE` 与 `WORST_CASE_OUT_OF_RANGE` 各一条；11 项授权属性变化，无未授权变化 |
| CG-003-CLEAN | 同一真实候选，ECO 新要求 | PASS / 0 | 原完整拓扑、0.3 V 满足新要求；11 项授权属性变化，无 findings |
| CG-003-MISWIRE | 干净候选副本桥接输出与 GND，同一 ECO 新要求 | REJECT / 2 | 两条精确 `UNAUTHORIZED_CHANGE` 加一条 `TOPOLOGY_MISMATCH`；候选规则仅因拓扑拒绝，没有旧电压范围拒绝 |
| ROLLBACK | 另一份正式候选副本回滚后，原要求 | PASS / 0 | 恢复原始字节与完整拓扑、1.65 V、无实际差分、无 findings |

五项都核对了两侧实际网表和两侧要求文件的四个独立 SHA-256、显式身份、完整端点分区、R1/R2 阻值及三项电压结果、变化集合和拒绝原因。这里的“验收通过”包括按预期拒绝错误候选，不能理解为误接电路通过安全验收。

门禁命令通过 `--output` 写报告，五次命令的字面 stdout、stderr 均为空；判定与诊断在各自 JSON 文件中。原始报告和匹配命令记录如下：

| 运行项 | 报告 | 实际命令 |
| --- | --- | --- |
| CG-001 | [报告](runs/20261211-050254-501844/CG-001.report.json) | [命令](runs/20261211-050254-501844/CG-001-gate.command.json) |
| CG-002 | [报告](runs/20261211-051619-561332/CG-002.report.json) | [命令](runs/20261211-051619-561332/CG-002-gate.command.json) |
| CG-003-CLEAN | [报告](runs/20261211-051619-561332/CG-003-CLEAN.report.json) | [命令](runs/20261211-051619-561332/CG-003-CLEAN-gate.command.json) |
| CG-003-MISWIRE | [报告](runs/20261211-052157-493198/CG-003-MISWIRE.report.json) | [命令](runs/20261211-052157-493198/CG-003-MISWIRE-gate.command.json) |
| ROLLBACK | [报告](runs/20261211-052157-493198/ROLLBACK.report.json) | [命令](runs/20261211-052157-493198/ROLLBACK-gate.command.json) |

CG-002 和干净对照的联合结果说明，工具区分“已获授权的物料变化”和“仍不满足当前输出要求”。CG-003 的联合结果说明，在新输出要求已满足的情况下，未授权的真实网络合并仍会单独被拒绝。

## 误接的两条引脚变化和结构指纹

原完整拓扑是三个端点分区：输入 `{J1-1,R1-1}`、输出 `{R1-2,R2-1}`、GND `{J1-2,R2-2}`。真实原生保存后的误接网表是输入分区与合并 GND 分区 `{J1-2,R1-2,R2-1,R2-2}`，原输出分区不再独立存在。

实际引脚差分恰有两条，均为 `pin_net_change`，且均未授权：

| 基线器件/字段 | 实际旧网名 → 新网名 | 旧成员集合 | 新成员集合 |
| --- | --- | --- | --- |
| `R1 / pin.2.net` | `$1N1 → GND` | `{R1-2,R2-1}` | `{J1-2,R1-2,R2-1,R2-2}` |
| `R2 / pin.1.net` | `$1N1 → GND` | `{R1-2,R2-1}` | `{J1-2,R1-2,R2-1,R2-2}` |

原 GND 上的 J1-2 和 R2-2 没有迁移到其他网名，不额外伪造为两条 pin move。网名仅作别名：要求文件中的输出标签为 `$1N2`，本批原生导出标签为 `$1N1`，成员分区一致，因此正确拓扑不会被网名差异误报。

保护范围是本夹具的全部显式端点。端点与分区分别排序，用紧凑 UTF-8 JSON 计算 SHA-256，排除网名：

```text
BASELINE = AUTHORIZED_ECO = ROLLBACK
[["J1-1","R1-1"],["J1-2","R2-2"],["R1-2","R2-1"]]
c84427b84e0c37d385ee19b4886bd44d43580a0b49cb28dfc863455bbc803774

MISWIRE
[["J1-1","R1-1"],["J1-2","R1-2","R2-1","R2-2"]]
4cf71c399eb6e130fb8d214bd2bfed1e5d8b33562918b3aae5fcbb324d22220e
```

这里既核对了完整分区，也核对了摘要；不是仅凭“指纹不同”接受任意错误图。**误接报告中列出的 0.3 V 及相应容差区间只是按 R1/R2 参数计算的诊断，不能称为误接后电路的实际输出电压。** 对误接的正式判定依据是上述真实端点变化与拓扑不符。

## 原生 DRC 与 BOM 的独立结果

本次使用嘉立创 EDA 原生原理图导出，不是 PCB ERC/DRC 或仿真结果。已保存的原生 DRC 为：

| 原生工程/导出 | `passed` | `violationCount` |
| --- | --- | --- |
| BASELINE | true | 0 |
| MATERIAL_REFERENCE | true | 0 |
| AUTHORIZED_ECO | true | 0 |
| MISWIRE | true | 0 |
| ROLLBACK | true | 0 |

因此在这个有限案例中，CG-002 的输出要求不符、CG-003-MISWIRE 的未授权拓扑变化由本工具独立检出，原生 DRC 本身没有报告违规。这不证明其他工程的 DRC 行为，也不表示本工具已经覆盖所有电气问题。每份离线门禁报告仍把 `scope.native_eda_checks` 置为 false，原生 DRC 的执行证据由外层执行器分别保存。

BOM 文件虽名为 `.csv`，观察到的格式为 UTF-8、Tab 分隔。四组正式 BOM 均为 PASS、无 findings、检查位号恰为 J1/R1/R2。独立 MATERIAL_REFERENCE 的声明同时提供原 R1 的 10 kΩ 身份与新 R2 的 1 kΩ 身份，用于四组共同检查，没有从待验候选各自生成约束。后续干净安装 worker 另外复验了独立参考，五组 BOM 均 PASS。

检查覆盖数量与分组、位号唯一性和范围、Value、封装、厂家/供应商身份等导出一致性与参考声明一致性。结果中的 `material_constraint_source_sha256` 始终为参考网表的 `5729f6e0eba2bf91d113ef44d8e8b4833e5847c675b2fefa660f0bedbe7ae933`，依据名为“基线声明约束”。`manufacturer_spec_verified:false`、`physical_part_verified:false`。这不等于已经核实厂家规格、实物或生产物料；BOM PASS 也不能证明网络正确，MISWIRE 正是 BOM 仍一致而连接错误的对照。

## 字节恢复、补丁与保留的候选

原件保留；正式 AUTHORIZED_ECO 和 MISWIRE 均留作可检查候选。原理图哈希范围为各工程的 `sch/Schematic1/P1.esch2`，不是整个 `.eprj3` 项目容器。

| 对象 | 已核对 SHA-256 |
| --- | --- |
| 原始源、BASELINE、正式 ROLLBACK | `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0` |
| AUTHORIZED_ECO、补丁重建产物 | `81df47548c96c32cf5e3e6fc619ab3e898cad3e5caa330d77d788663c120312c` |
| MISWIRE | `bdf44eebd2bf8523707480e687214f721f847a66657dd2b4c8dadbada2e34e6c` |
| [AUTHORIZED_ECO.patch](AUTHORIZED_ECO.patch) | `c86643781ca5e05f7e42bb902e7e1b281c37fb2dacdfdbe29346591fde87b3b5` |

补丁在独立重建目录实际应用，命令指定 `core.autocrlf=false` 和 `core.eol=lf`，避免行尾转换；exit 0，stdout/stderr 为空，重建原理图与正式 AUTHORIZED_ECO 字节哈希相同。证据见 [FORMAL-patch-rebuild.command.json](runs/20261211-052157-493198/FORMAL-patch-rebuild.command.json)。

正式回滚在另一份变更副本执行既有 `transaction/ROLLBACK.sh`。实际 exit 0，字面 stdout 为 `restored pristine schematic bytes\n`，stderr 为空；随后原生重新打开/导出并按原要求复验为 PASS / 0、1.65 V，关闭后的原理图哈希仍与原件一致。证据见 [FORMAL-rollback-bytes.command.json](runs/20261211-052157-493198/FORMAL-rollback-bytes.command.json) 与 ROLLBACK 门禁记录。旧练习三态和固定角色身份保留，本次正式材料候选和补丁是补充证据，不冒充旧 Value-only 故障文件。

## 干净 venv 从 wheel 安装后的复现

实际执行入口为项目根目录的 `scripts/12_clean_replay.py`，交易输入为本目录，输出为 `evidence/clean-replay-20261211-052507-095728/`。该批已完成，重新运行应指定不存在的新输出目录：

```powershell
Set-Location -LiteralPath 'D:\Apps\codex++\projects\eda-proof-preflight'
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\12_clean_replay.py' `
  --transaction '.\formal_cases\transaction-20261211-approved' `
  --output '.\evidence\clean-replay-new'
```

已观察的环境为 Windows、Python 3.12.9。包元数据版本 0.1.0、`Requires-Dist=[]`，运行时无第三方依赖；`requires-python >=3.10` 是声明的最低版本，本次没有宣称已在每个 Python 版本或其他平台运行通过。venv 不继承系统 site-packages，禁用 user site。探针确认实际导入位于新 venv 的 site-packages；五项命令使用该 venv 的 `python -I -m eda_guard`，没有从工作目录借用开发源码。

安装产物为 `eda_guard-0.1.0-py3-none-any.whl`，SHA-256：

```text
edaacd517a75fd714115063b0622f7b1ec31412e8f3b225723cb85e6229a5ccb
```

14 条命令保留完整字面输出、原始 stdout/stderr、退出码、命令与哈希：

- 创建 venv 成功；首次离线构建因缺少 setuptools 而 exit 2，失败证据保留。
- 仅向该一次性 venv 安装构建工具，exit 0；随后离线 wheel 构建和 `--no-index --no-deps` 安装均 exit 0。构建工具准备需要下载，不能将整个首次准备过程称为完全离线。
- 安装隔离探针、module help、console help 均 exit 0。
- CG-001、CG-002、CG-003-CLEAN、CG-003-MISWIRE、ROLLBACK 的实际退出码为 0、2、0、2、0，均匹配预期。
- 安装后严格报告/BOM/指纹 worker exit 0，`installed-acceptance.json` 为 PASS、`errors:[]`；除路径名称和集合序列化顺序外，回放报告与原始正式报告完整对应。

本批总耗时记录为约 70.30 秒，包含构建工具准备，不是门禁算法性能基准。此复现使用拷贝到输出目录的既有真实网表/BOM和冻结要求，是离线结果回放；没有重新启动 EDA、没有新硬件测量。

## 失败与修复没有被覆盖

原生误接的较早一次执行实际 exit 1，报错 `Added bridge or an original wire was lost.`，见 [原失败命令](runs/20261211-051619-561332/MISWIRE-BRIDGE-mutate.command.json)。旧断言假设保存后所有导线 ID 不变；实际原生保存会把相交的导线合并并重用或替换 ID，所以 ID 缺失不能单独证明几何连线丢失。

修复后按线段几何覆盖关系验证“保存后的几何等于原线段加精确预期桥接”，双向核对，没有简单删除原有连线检查。成功事件记录 `geometryVerified:true`、`wireIdsMayMergeOnSave:true`，随后实际原生重新导出，网表明确出现输出与 GND 的完整端点合并，才接受为真实误接输入。旧错误文件和失败退出码继续保留。成功保存事件见 [MISWIRE-BRIDGE-mutate.command.json](runs/20261211-052157-493198/MISWIRE-BRIDGE-mutate.command.json)。

干净安装的首次离线构建失败也保留，后续成功是补装一次性环境的构建工具后真实重跑取得。预期门禁 REJECT / 2 与执行器故障、安装故障分别处理，没有把任意错误退出当成目标故障检出。

## 输入与结果摘要

冻结控制文件的已核对摘要为：

| 文件 | SHA-256 |
| --- | --- |
| `controls/baseline-contract.json` | `bc3454b76808bb3145596893d10724a6a3ea2f37c3b529c95edf2c2ddc414b3b` |
| `controls/eco-contract.json` | `c8d077e68db74a1ec4864b681f5759df400624309f555fcedfa91dfb11ed8afe` |
| `controls/identity.json` | `3901b9b6a076a2aca7398c7c6a9c770787b88504e489cdc209e4694d0a996d3a` |
| `controls/authorization.json` | `738f1a019ab723d5df09a2aa84039db1d60302d212838f8a99d6bd5b941b613c` |
| `controls/authorization-origin.json` | `ebd41e3ea192d7fa078507a7ad87d30100e00ef4fbbad4c665e98d2ace8ccfcf` |

实际网表输入：

| 原生导出 | 网表 SHA-256 |
| --- | --- |
| BASELINE、ROLLBACK | `22cc6122ad73034602f6eff6bdf37af96d65c415ed415cba603524b8dc92e505` |
| MATERIAL_REFERENCE、AUTHORIZED_ECO | `5729f6e0eba2bf91d113ef44d8e8b4833e5847c675b2fefa660f0bedbe7ae933` |
| MISWIRE | `b3fd01a2accf0b219a06762f04d317b4574b501a9ed0d034d2a371f17d74c582` |

原始门禁报告：

| 运行项 | 报告 SHA-256 |
| --- | --- |
| CG-001 | `29af3a722f3bc0467f4254a9f207908d99091cc7130026e5291bc099416e466e` |
| CG-002 | `d8ef34afbd4fccc46bdc02aa638bd9249d403f3044f3d092ed6641270ddfe85b` |
| CG-003-CLEAN | `157d73588a604f9ebe05b25dae566b1afe3226c14823cd39b37a44f138863755` |
| CG-003-MISWIRE | `2a43ad51806b659dd99b9263a91683f7e8951941e3f9e94b3d7236397950048e` |
| ROLLBACK | `8aeb957824e7a0a4aa3220b5dc21e7a9d1564d4e218fa6f8ee59b7553fd6272d` |

交叉核对文件：

| 文件 | SHA-256 |
| --- | --- |
| 正式 `bom-checks.json` | `6e43472fcb3e33db132dbf73efab1c8b1601f8a53041b8f434c7144546b98ff7` |
| 正式 `protected-topology-fingerprints.json` | `98a63b3c940e134cead364c0ef27c2847b028c9004b6fefc0ef1d497b6190d64` |
| 干净回放 `summary.json` | `f121bad92345d5452348bf73407fc4ad54b7af4cab897968253dd6791d59f7f5` |
| 干净回放 `installed-acceptance.json` | `b6b2056f98f9397c5dd1c0005c6377c31ef60d701fdfecb37f13b874eb85473a` |

## 本次结论及交付状态

本地已观察的结论是：真实 1 kΩ 物料 ECO 在原输出要求下被数值拒绝，在明确的新要求下通过；同一授权和新要求下，额外真实输出接地误接因两条引脚越权与拓扑合并被拒绝；独立正式回滚恢复原始字节与基线行为；首次干净 venv 从 wheel 安装后的五项回放一致。

这证明本次公开有限案例的确定性验收闭环，不证明任意等效电路、通用电气安全、器件耐压、实物性能或生产就绪。核心不依赖大模型，合成报告单元测试与原生案例证据分别保留，不互相冒充。

本报告没有观察到 GitHub 公开仓库、已发布演示视频或赛事页面作品提交成功记录，三者仍须分别完成并留存证据；不能由本地 PASS 推定其完成。README 和视频话题/简介须保留 `#嘉立创EDA AI生态热身赛`。
