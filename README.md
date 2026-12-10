# 电路护航：改版电气验收工具

电路护航检查 AI 或人工改版是否遵守明确的 ECO 授权与电气要求。它读取嘉立创 EDA 原生工程导出的网表，比较器件属性、物理引脚与网络端点，再检查限定模型中的阻值、分压输出和容差。核心使用 Python 标准库，不依赖大模型。

截至 **2026-12-11（Asia/Shanghai）**，五项原生工程验收、独立安装和搬移复现均已通过。用户已确认立项审核通过；GitHub 公开仓库与 `v0.1.0` Release 已发布，ZIP/MP4 已通过匿名下载和 SHA-256 核对。赛事官网正式作品提交仍待在已通过立项的项目页面完成并取得页面回执。

`#嘉立创EDA AI生态热身赛`

本地成品现作为 [GitHub Release v0.1.0](https://github.com/Azathothex/eda-guard/releases/tag/v0.1.0) 附件提供： [ZIP](https://github.com/Azathothex/eda-guard/releases/download/v0.1.0/eda-guard-0.1.0.zip) 与 [120 秒演示视频](https://github.com/Azathothex/eda-guard/releases/download/v0.1.0/eda-guard-demo.zh-CN.mp4)。ZIP 已解压到新的中文及空格路径，在隔离环境复现五项结果；源码回归 74 项通过。视频为真实 CLI 命令记录的视觉回放，1920×1080、24 fps、无音轨，完整解码 exit 0。它包含原生导出图和结果字段节选，完整命令与原始输出保存在证据中；GitHub Release 附件已匿名下载并按 SHA-256 核对。

[目标验收表](application/ACCEPTANCE.zh-CN.md)、[作品提交正文草案](application/WORK_SUBMISSION.zh-CN.md)、[发布步骤](application/PUBLISH.md)已准备。公开链接已取得并写入 [作品提交正文](application/WORK_SUBMISSION.zh-CN.md)；赛事官网正式提交仍需实际页面回执。

## 已验证的行为

案例来自本项目自建的 `.eprj3` 工程，使用嘉立创 EDA 专业版 `4.1.78.34f5b8d9` 的真实 CLI 操作及导出。条件是精确 3.3 V 理想源、空载、两只线性电阻，各 ±1%。

| 案例 | 输入或变更 | 实际结果 | 退出码 |
| --- | --- | --- | --- |
| CG-001 | 10 kΩ / 10 kΩ，原输出要求 | PASS，理论输出 1.65 V | 0 |
| CG-002 | R2 换成真实 1 kΩ 物料，保留原输出要求 | REJECT，理论 0.3 V；仅两项电压范围规则拒绝 | 2 |
| CG-003-CLEAN | 同一 1 kΩ 候选，改用明确的新输出要求 | PASS，全部 11 项必要属性变化获精确授权 | 0 |
| CG-003-MISWIRE | 干净候选再桥接输出与 GND，授权及新要求不变 | REJECT，R1-2、R2-1 两项越权网络变化及拓扑不符 | 2 |
| ROLLBACK | 在另一份候选副本实际回滚，使用原要求 | PASS，1.65 V；原理图字节哈希恢复一致 | 0 |

真实换料为 `R2.Value: 10kΩ → 1kΩ`、MPN `0603WAF1002T5E → 0603WAF1001T5E`、供应商料号 `C25804 → C21190`，连同必要名称与物料属性精确授权，没有授权引脚变化。独立材料参考在正式候选变化前导出，避免用候选证明自身正确。

基线、真实换料、误接和回滚的 BOM 均与独立参考声明一致。正常换料保持原完整端点分区，误接改变分区，回滚恢复原分区。正常换料原生原理图 DRC 为 0 违规，但不满足原输出目标；本案例需要另外检查明确的电压要求。结论仅适用于所附有限案例。

详细值、授权字段、实际端点、原生 DRC、失败记录和证据路径见 [正式案例报告](formal_cases/transaction-20261211-approved/REPORT.zh-CN.md)及 [status.json](formal_cases/transaction-20261211-approved/status.json)。

## 安装与复现

包名 `eda-guard 0.1.0`，声明 Python ≥3.10；本次实际运行环境为 Python 3.12.9 / Windows。运行依赖为空，构建依赖为 setuptools 和 wheel。

在项目根目录可从源码安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\product_draft
.\.venv\Scripts\python.exe -X utf8 -m eda_guard --help
.\.venv\Scripts\eda-guard.exe --help
```

搬移后复现使用交付目录 `releases/eda-guard-0.1.0/` 中的中文 README、wheel 和 `replay.py`。它带有真实导出的固定案例及独立验收器，复现时无需启动 EDA。

在本机开发目录，也可重新建立干净安装环境并回放导出数据。`--output` 必须是新目录：

```powershell
python .\scripts\12_clean_replay.py `
  --transaction .\formal_cases\transaction-20261211-approved `
  --output .\evidence\my-clean-replay
```

已实际成功的一批为 [clean-replay summary](evidence/clean-replay-20261211-052507-095728/summary.json)，安装后严格验收见 [installed-acceptance.json](evidence/clean-replay-20261211-052507-095728/installed-acceptance.json)。五项门禁退出码为 `0,2,0,2,0`，报告、BOM 与完整端点指纹验收均通过。运行使用不继承系统 site-packages 的 venv，并核对安装后每个 Python 源文件的哈希。

首次离线构建因新 venv 缺少 setuptools 返回 2；脚本保留失败，随后只在该 venv 准备构建工具，再离线构建和安装成功。首次准备过程并非完全离线。

## 工具接口

```text
eda-guard --baseline baseline.net --candidate candidate.net
          --contract candidate-contract.json
          --baseline-contract baseline-contract.json
          --identity identity.json --authorization authorization.json
          --pretty --output report.json
```

`--baseline-contract` 可省略，默认两边使用 `--contract`。新输出目标不会扩大 ECO 权限，候选每项变化仍须精确授权。身份映射必须显式给定；数据缺失、格式不支持或基线不满足要求时阻断。退出码为 PASS=0、REJECT=2、BLOCKED=3、输入错误=4。

## 实现和验证

- 原生副本操作、换料、故障注入与导出：`scripts/08` 至 `scripts/11` 及 `formal_verification.py`。
- 网表解析、显式身份映射、ECO 差分、端点图、Decimal 数值与容差、BOM：`product_draft/eda_guard/`。
- 安装与复现：`scripts/12_clean_replay.py`；可搬移交付包：`scripts/13_build_delivery.py`。
- 最近一次完整单元测试为 **74 项通过**、exit 0，见 [tests.command.json](evidence/full-suite-formal-20261211-051643-723362/tests.command.json)。合成单元测试与原生案例分别留证。
- 修改、故障与回滚均在副本进行。原件 SHA-256 保持 `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`。

## 适用范围与历史

分压公式仅用于理想直流源、无负载和正线性电阻的声明模型。没有执行 SPICE 或硬件实测，未验证负载、温漂、瞬态、ADC 采样或量产额定值。误接报告中按阻值得到的 0.3 V 只是参数诊断，不能当作误接后的实际输出。

BOM 一致性是文件与独立库声明的一致性，不是实物鉴定或厂家全部规格验证。原生原理图 DRC、离线门禁、单元测试各有独立证据。

早期 Value-only 练习保留在 `exercise/` 和 `transaction/`：它故意只改 Value，仍保留旧 10 kΩ 料号，原生出现 `ATTRMATCHCODE` 且 BOM 冲突，不能充作本次真实换料案例。固定四角色及扩展记录见 [roles.json](transaction/roles.json)和 [VERIFICATION.txt](transaction/VERIFICATION.txt)。旧版说明按原字节保存在 `evidence/documentation-refresh-20261211-052729-958653/`。

## 参赛交付与来源

规则来源为 `research/` 中获取于 2026-12-08 的官方赛事页、FAQ 和接口资料快照，本轮没有重新核实赛制变化。原计划见 [acceptance-plan.md](application/acceptance-plan.md)，当前状态和下一步见 [STATUS.md](STATUS.md)及 `checkpoint.json`。

GitHub 源码与 v0.1.0 Release（含 ZIP/MP4）已公开并保留匿名下载核验记录；下一步仅剩赛事页面正式作品提交。各步骤仍有独立成功记录，不能用 GitHub 发布替代官网提交。本项目在已有实现和验收后才创建首个 Git 提交；此前过程依原始命令证据留存，未补造过去的 Commit 或日期。这与规则快照要求从启动阶段连续记录 Git 的做法存在差距，最终是否符合参赛要求由主办方认定。

代码采用 [MIT](product_draft/LICENSE)。原生库器件数据、官方网页及厂家资料的来源和权利独立于代码许可证，见 `research/source-register.json` 及正式事务中 `primary-sources/sources.json`。交付包不附厂家 PDF。

Windows 子进程回归及中文路径回放显式使用 UTF-8。PowerShell 中可先执行 `$env:PYTHONUTF8="1"`、`$env:PYTHONIOENCODING="utf-8"`；可搬移回放入口已对 Python 子进程使用 `-X utf8`。原始默认编码失败单独留存。
