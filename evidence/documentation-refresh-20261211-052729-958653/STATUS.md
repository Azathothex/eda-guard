# 电路护航预研状态与续接入口

记录日期：2026年12月8日（Asia/Shanghai）。本文是状态入口，不取代原始命令记录。

**当前阶段：用户于2026年12月11日明确确认“审核通过了”，项目进入开发。** 信息来源为用户确认；未另行读取官网账号。原生 CLI 集成尚在验证，本地已观察到29项测试通过。下文旧状态按记录日期保留，以本段及文末最新进展为准。

## 已确认与待确认

| 项目 | 状态及证据 |
| --- | --- |
| 题目与赛道方案 | 《电路护航：改版电气验收工具》，工具生态赛道；用户已确认提交，官方回执/审核状态待记录 |
| 规则与方案 | 已有官方网页快照、架构论证、来源登记和验收计划，见`research/`、`application/acceptance-plan.md` |
| CLI能力 | 本机帮助记录版本`4.1.78.34f5b8d9`，首次doctor未连接；后续有真实工程创建/填充/导出记录，见`evidence/commands/` |
| 原生练习基线 | 已有R1/R2/J1网表、BOM、图片及原理图0违规DRC导出，见`evidence/baseline-final/result.json` |
| 练习事务三态 | 已完成：BASELINE `PASS` 1.65V/exit 0；MODIFIED `REJECT` 0.300V/exit 2；ROLLBACK `PASS` 1.65V/exit 0；见`transaction/status.json`及各阶段命令JSON |
| 事务总控 | `evidence/controller-runs/transaction-finalize-20261208-231223.json`记录实际exit 0，stdout为`EXERCISE_TRANSACTION_COMPLETE`，stderr为空 |
| 文件恢复 | 原件前后及恢复副本SHA-256一致；候选最终保持R2.Value=1kΩ；四角色读回与哈希核对通过，见`transaction/roles.json` |
| 正式MVP | 未实现；目标是数值/容差合约、ECO授权差分与受保护网络指纹，三案例均见验收计划 |
| 外部状态 | 用户报告已提交报名；官方审核未确认；GitHub正式仓库/视频/赛事提交均未完成 |
| 报名状态 | 用户确认已提交；助手尚未取得官网回执或审核通过证据，不将用户报告包装为独立验证的官网状态 |
| 浏览器入口 | 主进程实际收到`Local browser access unavailable`，本轮无法核实官网状态 |

## 下一操作的绑定

- `ACTIVE_OBJECT`：`D:\Apps\codex++\projects\eda-proof-preflight`下的隔离CLI就绪测试与本地技术原型；既有练习工程及四角色保持不变。
- `LAST_CONFIRMED_RESULT`：既有练习事务已完成；本轮CLI doctor真实返回`connected:true`，目标编辑器版本匹配，原有练习案例未重跑。
- `NEXT_EXECUTABLE_ACTION`：延续用户明确要求的本地原型；用户报告的报名提交已登记，官方审核状态待提供回执/页面确认，公开交付及正式参赛声明保持未完成。
- `INPUT_PATHS`：`checkpoint.json`、`transaction/status.json`、`scripts/04_cli_readiness_probe.py`、`evidence/readiness-20261209/`与新增`product_draft/`。
- `ACCEPTANCE_EVENT`：原 CLI readiness probe 已观测成功；官方立项状态的凭据尚未观察到，不能声称审核通过。

完成态的恢复以核对与报告为主，不重建工程、不重复三态。确需重生成汇总报告时，沿用如下控制器；其`completed`检查会跳过已完成阶段，但仍会校验文件并写入报告：

```powershell
Set-Location -LiteralPath 'D:\Apps\codex++\projects\eda-proof-preflight'
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\run_exercise_transaction.py'
```

先确认没有同一事务仍在运行。`transaction/status.json`的`completed`已列`patch`、`BASELINE`、`MODIFIED`、`ROLLBACK`，其中`controller_command`保存既有命令数组；`checkpoint.json`记录`transaction_complete:true`。早期`evidence/controller-launch.json`及错误日志保留为历史失败，最终状态由`evidence/controller-runs/transaction-finalize-20261208-231223.json`的exit 0与实际阶段记录支持。不能回到创建工程阶段，也不能把当前完成态恢复理解为正式产品开发授权。

## 已观察的三态与四角色

本次显示值故障注入的精确字段是`R2.Value`，`10kΩ → 1kΩ`。原10kΩ物料身份刻意保留，因此不是有效的真实1kΩ物料替换。输入假设为精确3.3V理想源、线性电阻、空载；结果属于网表与理论分析，不是SPICE仿真或实测。

| 阶段 | 实际行为与理论输出 | 退出状态及原生DRC |
| --- | --- | --- |
| BASELINE | 10kΩ/10kΩ，`PASS`，1.65V，最坏容差1.6335–1.6665V | exit 0；原理图DRC 0违规、passed=true |
| MODIFIED | R2.Value=1kΩ，`REJECT`，0.300V，最坏容差约0.294590–0.305500V；名义及容差目标均不满足 | exit 2；原理图DRC含1个`ATTRMATCHCODE`警告，type=warn、passed=false |
| ROLLBACK | 独立副本恢复10kΩ，`PASS`，1.65V，最坏容差1.6335–1.6665V | exit 0；原理图DRC 0违规、passed=true；恢复哈希与原件一致 |

三阶段stdout/stderr和准确命令分别保存在`transaction/BASELINE-command.json`、`MODIFIED-command.json`、`ROLLBACK-command.json`；三者stderr均为空。MODIFIED因Value-only故障保留10kΩ料号而触发原生`ATTRMATCHCODE`警告，同时数值规则也拒绝该输出。**本例不能证明原生DRC漏检，不能据此证明拟开发工具独特性，也不构成正式MVP三案例完成。**

原件修改前后、回滚前恢复字节以及回滚副本经原生打开/关闭后的SHA-256均为`b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`。最终候选仍为1kΩ故障状态，其SHA-256为`0f40ca82244cab3c1e6287ad5d936a5b3beadc38b431aa36159de1c42020dae4`。

哈希核对范围为原始`sch/Schematic1/P1.esch2`文件。

固定角色路径如下，补充证据只扩展这些角色，不重新创建另一套身份：

1. `MODIFIED_FILE`：`D:\Apps\codex++\projects\eda-proof-preflight\exercise\modified\sch\Schematic1\P1.esch2`
2. `DIFF_FILE`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\DIFF_FILE.patch`
3. `VERIFICATION.txt`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\VERIFICATION.txt`
4. `ROLLBACK.sh`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\ROLLBACK.sh`

上述四路径已实际读回，字节数与SHA-256匹配`transaction/roles.json`。`DIFF_FILE.patch`已重建候选，`ROLLBACK.sh`已在独立副本执行；`VERIFICATION.txt`保留输入、字面stdout/stderr、退出状态与哈希。此次状态更新再次只读核对了四角色和原件/恢复副本哈希，没有重跑已完成的电路验收。

## 浏览器访问限制

本轮主进程浏览器工具调用实际返回`Local browser access unavailable`；原生浏览器连接同时报告native pipe对应文件找不到。实际工具返回已登记在`evidence/browser-access-20261208.json`。它阻碍当前本机浏览器控制，不表明赛事网站拒绝申请。没有成功打开报名表、登录或取得官网回执/审批页面的证据。用户随后报告已提交；本地保留其来源标记，不将其表述为独立核验的官网状态。状态跟进见[报名操作单](application/SUBMIT.md)。

## 正式开发与发布门槛

1. 原CLI练习三态证据保持完成且不重跑；新增本地技术草稿只作迭代原型，和正式参赛产品/公开作品交付分开记录。
2. 本人已报告登录官方账号并提交立项；本地没有官方回执或审核页面证据，故不代写“已通过”。审核通过前只做CLI准备和测试设计，不建立正式产品提交历史。
3. 获批后建立正式项目和连续Git历史，实现CG-001正确分压、CG-002错误阻值拒绝、CG-003授权ECO夹带拓扑误接拒绝及干净对照通过。
4. 在清洁环境复现，补齐准确安装/命令、实际日志、目标验收表、限制和开源资料；正式GitHub公开交付、视频发布及赛事提交各自保留成功记录。

报名和提交截止日期为2027年2月12日。来源为已保存官方赛事页与FAQ（获取于2026年12月8日）；后续赛制变化须重新核实。统一话题为`#嘉立创EDA AI生态热身赛`。

## CLI readiness probe

用户报告已提交立项，但助手未观察到官方回执或审核状态。本轮没有重跑已完成的三态事务，也未改动原生练习工程。新增只读探针 `scripts/04_cli_readiness_probe.py`，实际记录 `lceda-pro doctor` exit 0、`ok:true`、`connected:true`、`bridgeVersion: 4.1.78.34f5b8d9`、`versionMatch:true`。同时保存器件搜索、创建/删除元件及读取引脚等CLI接口查询记录，见 `evidence/readiness-20261209/`。用户要求继续开始项目，故本轮在 `product_draft/` 开始隔离的本地技术原型；它不是审核通过凭证，也不是正式公开交付。

## 本地原型 CLI 验收（2026-12-09）

新增 `product_draft/eda_guard/cli.py` 与 `__main__.py`：这是本项目自己的离线网表回放 CLI，不是 `lceda-pro` 命令。它接收已导出的 Protel 网表、显式 JSON 电气契约、身份映射与ECO授权，输出含输入SHA-256和门禁发现的 `eda_guard.report/v1` 报告。退出码为 PASS=0、REJECT=2、BLOCKED=3、输入错误=4。`README.md` 已记录运行方式与范围边界。

本轮复跑测试 **18项全通过，exit 0**；并通过同一 CLI 实际执行三项回放：

| 案例 | 实际输入/行为 | CLI结果 |
| --- | --- | --- |
| CG-001 | 保存的真实基线导出网表对比自身，契约分压1.65 V | `PASS` / exit 0 |
| CG-002 | 从基线生成的合成候选：授权 `R2.Value` 10kΩ→1kΩ | `REJECT` / exit 2；理论输出0.300 V，命中名义及容差范围规则 |
| CG-003 | 从基线生成的合成候选：明确授权 `R2-1` 从 `$1N2` 移至 `GND` | `REJECT` / exit 2；命中 `TOPOLOGY_MISMATCH` |

测试和三份报告、命令数组、stdout/stderr、输入输出哈希、合成候选与授权文件保存在 `evidence/product-cli-verified-20261209-234119/`。CG-002/CG-003候选是从既有导出网表派生的合成回放，不是新的EDA工程编辑或实测。该结果验证的是本地门禁CLI，不是原生ERC/DRC、SPICE、物料BOM或硬件测量。

回读检查确认 `exercise/baseline` 与 `exercise/rollback` 原理图 SHA-256均为 `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`；既有 `MODIFIED_FILE`、`DIFF_FILE.patch`、`VERIFICATION.txt`、`ROLLBACK.sh`哈希均匹配 `transaction/roles.json`，未改动。

下一步：在隔离副本上验证 `lceda-pro` 原生导出接口，并保存完整 `schematic → netlist/BOM → eda_guard report`端到端事件；导出接口未跑通前禁止把本地门禁报告说成完整集成验收。立项仍为用户报告已提交、官方审核待核实。


## 2026-12-11 续接：原生接入尝试与严格验收

- 新增 `scripts/05_native_export_integration.py`：仅在新的输出目录复制练习工程，复用已成功的真实 CLI 命令模板；保留原始 stdout/stderr 字节、解码编码、退出状态和哈希。旧事务控制器未重跑。
- 实际执行结果为 **BLOCKED / runner exit 3**：隐藏会话成功创建，但 BASELINE 工程身份核验返回 `EXECUTION_ERROR: Requested CLI path did not produce the expected project identity`（CLI exit 1）。本轮没有新的网表/BOM导出，不能宣称原生接入已跑通。
- 随后的只读诊断实际观察到 `project:null`、`paths:[]`；进一步 readiness 查询超时。三次本轮新建隐藏会话均已关闭；再次列举会话确认均为本轮CLI创建、已关闭后，停止了本轮启动的空闲服务。
- 新增严格报告验收器 `product_draft/eda_guard/native_acceptance.py`，避免把任何原因的 REJECT 都误算为预期故障检出；检查两侧网表 SHA-256、精确授权差分、数值/容差、拓扑和拒绝原因。其11项新增测试已接入全套测试。
- 首次全套测试遇到60秒超时，失败记录保留；清理本轮空闲服务后，同一完整测试集 **29项通过、exit 0**，实际耗时2.923秒。证据：`evidence/product-retest-20261211-035513/tests.command.json`。
- 新原生尝试与诊断分别见 `evidence/native-integration-20261211-034348/`、`evidence/native-diagnosis-20261211-034708/`、`evidence/native-readiness-20261211-035046/`。当前仅本地原型已验证；原生导出集成仍未完成。
- 原始 TARGET 原理图 SHA-256再次等于 `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`。四角色身份沿用；仅向既有 `VERIFICATION.txt` 追加本轮证据，并相应更新 `roles.json` 的字节数与哈希。原始/修改/回滚原理图、补丁与回滚脚本未修改。

用户当前只需方便时反馈已提交申请在官网显示的状态及补充意见；本地开发继续由助手处理，不要求用户安装软件或手动执行命令。官方审核状态仍未取得新凭据。


## 2026-12-11 审核通过与续接

用户明确确认“审核通过了”，据此进入作品开发，无需重复确认。此次原生集成实际运行取得匹配的副本工程 UUID，但文档树返回 `schematic:null` / `pcb:null`，尚未取得新网表/BOM；runner exit 3 与成功关闭会话记录位于 `evidence/native-integration-resume-20261211-040011/`。初次调度遇到输出目录已存在错误（exit 1），证据保留于 `evidence/native-integration-resume-20261211-035934/dispatch.command.json`，修正调度后实际执行上述 runner。后续针对副本文档加载诊断，保留原件、四角色和已完成结果。


## 2026-12-11 本轮收束：审核通过，原生字段故障集成已验证

审核通过的信息来源为用户明确确认“审核通过了”，无需重复提供截图。本轮对同一项目继续开发，既有四角色继续使用。

- 新的原生导出三态已全部接受：BASELINE `PASS` / 1.65 V / exit 0；MODIFIED `REJECT` / 0.300 V / exit 2；ROLLBACK `PASS` / 1.65 V / exit 0。总控实际 exit 0，详见 `evidence/dispatch-resume-native-profile-20261211-042111/runner.command.json`；完整状态位于 `evidence/native-integration-page-polling-20261211-040556/status.json`。重试保留成功基线与实际新导出，不覆盖此前失败。
- 原生源只改 `R2.Value: 10kΩ → 1kΩ`，`Name` 保持 `={Value}`。真实导出包含 Name/Value 双差异，严格报告仍保留 Name 的 `UNAUTHORIZED_CHANGE`，同时必须存在两条独立电压越界原因。不是给 Name 自动授权，也不是任意 REJECT 都验收成功。
- 原生 MODIFIED 的 `ATTRMATCHCODE` 警告仍保留。BOM 数量、位号、Value、封装、厂家/供应商身份与基线声明约束的验收为 PASS / REJECT / PASS；MODIFIED 精确报告 R2 的 `MATERIAL_VALUE_CONFLICT`。新鲜导出验收证据位于 `evidence/native-finalize-20261211-042420/bom-acceptance/`。这不是厂家规格或实物验证。
- 修复阻值文本单位 `ohm` 被误当 milli，以及长小数解析的默认 Decimal 精度舍入。完整测试最新 **46项通过，exit 0，16.737秒**，证据 `evidence/full-suite-native-name-20261211-042212594/command.json`。此前首轮 BOM 单位测试失败和每一轮测试记录保留。
- 补丁首次用 Git 默认行尾设置执行虽 exit 0，产物被转换为CRLF、哈希不匹配；失败证据保留。用命令级 `core.autocrlf=false` / `core.eol=lf` 后补丁精确重建候选，既有回滚脚本实际执行并恢复原件哈希。未改变全局Git设置。
- 原始原理图哈希仍为 `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`；MODIFIED_FILE 保持故障值，哈希 `0f40ca82244cab3c1e6287ad5d936a5b3beadc38b431aa36159de1c42020dae4`。本轮5个隐藏会话均已关闭，仅停止本轮启动且无活动会话的服务。

所有电压为理想3.3 V源、空载线性分压器的理论验收。本轮完成的是旧字段故障夹具的原生集成与BOM检查，不是有效1kΩ物料替换，也不是正式CG-003干净/误接完整对照。下一步在已批准项目中创建正式候选事务，选取真实1kΩ库器件，完成显式ECO和同一新合约下的干净PASS/误接REJECT；公开仓库、打包、视频和作品提交仍待完成。续接命令已写入 `checkpoint.json`，不会重跑已完成旧事务。
