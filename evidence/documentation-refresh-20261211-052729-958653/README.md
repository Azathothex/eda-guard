# 电路护航：改版电气验收工具——CLI预研与立项准备

截至2026年12月9日（Asia/Shanghai），本目录包含立项前后的嘉立创EDA CLI测试、可行性论证和报名材料。**用户已报告报名提交；官方审核通过尚未确认，未开始正式参赛产品开发，也未完成作品提交。** 这里的练习脚本不能当作已交付的通用电气验收工具。

拟选工具生态赛道。目标用户是集成电路学生、小型硬件团队和使用AI改原理图的开发者：当只允许改一个阻值时，核验候选工程是否同时出现错误参数或未经授权的网络变化。确定性核心不依赖大模型；具体范围与已有工作的区别见 [架构论证](research/architecture.md)。

## 从这里继续

- [STATUS.md](STATUS.md)：当前阶段、续接入口和未完成事项。
- [报名操作单](application/SUBMIT.md)：需要本人完成的账号与实名填写步骤。
- [立项表单草案](application/registration.md) 与 [结构化草案](application/registration.json)：供本人在官方页面核对填写，不是已提交记录。
- [目标验收计划](application/acceptance-plan.md)：正式开发后至少三个案例的输入、判定和量化标准。
- [来源登记](research/source-register.json)：官方规则、接口资料和同类工具的来源级别、获取日期及限制。
- [checkpoint.json](checkpoint.json)：CLI练习的工程身份与会话信息；[transaction/status.json](transaction/status.json) 记录已完成的事务。当前恢复以核对既有结果和生成报告为主，不重复创建工程或重做完成的三态。

## 已有CLI预研证据

本机帮助记录显示嘉立创EDA专业版 `4.1.78.34f5b8d9`，可执行文件为 `F:\嘉立创\lceda-pro\lceda-pro.exe`。首次 `doctor` 返回 `ok:true`、`connected:false`；这只是当时尚未连接编辑器，后续创建、填充及导出证据另存于下列路径，不把首次探测当作全流程通过。

| 证据 | 路径与观察范围 |
| --- | --- |
| CLI帮助与最初连接探测 | [cli-help.json](evidence/cli-help.json)、[cli-doctor.json](evidence/cli-doctor.json)，保留实际argv、stdout、stderr、退出码 |
| 原生原理图创建/导出过程 | [evidence/commands/](evidence/commands/)，逐命令JSON记录 |
| 最终练习基线导出 | [result.json](evidence/baseline-final/result.json)、[divider.net](evidence/baseline-final/divider.net)、[BOM](evidence/baseline-final/divider-bom.csv)、[原理图PNG](evidence/baseline-final/divider.png) |
| 练习输入条件 | [exercise-contract.json](exercise-contract.json)，精确3.3V理想输入、10kΩ/10kΩ、空载和显式端点 |
| 事务完成事件 | [transaction-finalize-20261208-231223.json](evidence/controller-runs/transaction-finalize-20261208-231223.json)，实际`exit_status:0`、`EXERCISE_TRANSACTION_COMPLETE`，stderr为空 |
| 三态原始命令 | [BASELINE](transaction/BASELINE-command.json)、[MODIFIED](transaction/MODIFIED-command.json)、[ROLLBACK](transaction/ROLLBACK-command.json)，含同合约检查命令、完整stdout/stderr及退出码 |
| 四角色与汇总证据 | [roles.json](transaction/roles.json)、[VERIFICATION.txt](transaction/VERIFICATION.txt)，角色已读回且哈希核对一致 |
| 早期失败记录 | [controller-launch.json](evidence/controller-launch.json)、[stdout](evidence/transaction-run.stdout.txt)、[stderr](evidence/transaction-run.stderr.txt)及`transaction-attempt-*-error.json`，作为历史失败保留，不替代后续完成事件 |

已读取的最终基线导出报告原理图DRC为0违规，网表包含R1、R2和J1。它不是PCB DRC、生产就绪、SPICE仿真或实板测试结论。理想空载分压模型给出名义1.65V；两电阻独立±1%容差的最坏范围为1.6335–1.6665V。计算假设与物理测量必须分开。

可在项目目录用已安装的独立Python重新检查这个**固定练习夹具**，该命令不是待开发产品的正式接口：

```powershell
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\check_divider_exercise.py' `
  --export '.\evidence\baseline-final\result.json' `
  --contract '.\exercise-contract.json'
```

准确输出、退出码和三态结论以实际命令事件为准；本次文档更新读回了已有记录和四角色并核对哈希，没有重新执行已完成的三态电路验收。

## 已完成的CLI练习事务

已有事务用于验证`R2.Value`从`10kΩ`改为`1kΩ`后能被原数值目标拒绝，并在另一个副本恢复。该故障只改显示值，故意保留原10kΩ器件身份/料号，不能称为真实1kΩ物料选型或可投产BOM改版。

实际三态结果如下，均使用同一`exercise-contract.json`；各阶段改变的是导出输入路径。

| 阶段 | 网表与理论计算结果 | 检查命令退出码 | 原生原理图DRC |
| --- | --- | --- | --- |
| BASELINE | `PASS`，R1=R2=10kΩ，1.65V，容差范围1.6335–1.6665V | 0 | 0违规，通过 |
| MODIFIED | `REJECT`，R2.Value=1kΩ，0.300V，容差范围约0.294590–0.305500V，原输出合约不满足 | 2 | 1个`ATTRMATCHCODE`、类型`warn`，`passed:false` |
| ROLLBACK | `PASS`，独立副本恢复10kΩ，1.65V，容差范围1.6335–1.6665V | 0 | 0违规，通过 |

**该MODIFIED样例同时被原生DRC与数值检查识别。** `ATTRMATCHCODE`警告与只改Value、保留10kΩ器件/料号的故障一致。因此本练习不能证明DRC漏检，也不能证明拟开发工具的独特性；它只验证真实CLI导出、固定夹具计算、失败记录和可逆修改的流程。

原件修改前后与恢复副本的SHA-256均为`b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`。候选最终保持1kΩ故障状态，SHA-256为`0f40ca82244cab3c1e6287ad5d936a5b3beadc38b431aa36159de1c42020dae4`。补丁重建与独立回滚已执行；四角色已按`roles.json`逐一读回并核对字节数和哈希。

哈希核对范围为原始`sch/Schematic1/P1.esch2`文件。

| 角色 | 固定路径 | 本文状态 |
| --- | --- | --- |
| MODIFIED_FILE | `D:\Apps\codex++\projects\eda-proof-preflight\exercise\modified\sch\Schematic1\P1.esch2` | 已读回；最终保留1kΩ故障 |
| DIFF_FILE | `D:\Apps\codex++\projects\eda-proof-preflight\transaction\DIFF_FILE.patch` | 已重建候选并核对；已读回 |
| VERIFICATION.txt | `D:\Apps\codex++\projects\eda-proof-preflight\transaction\VERIFICATION.txt` | 已生成且读回 |
| ROLLBACK.sh | `D:\Apps\codex++\projects\eda-proof-preflight\transaction\ROLLBACK.sh` | 已在独立副本执行，恢复哈希一致；已读回 |

`transaction/status.json`的`completed`已包含`patch`、`BASELINE`、`MODIFIED`、`ROLLBACK`，该事务没有待执行的三态。恢复工作先核对状态、实际命令和哈希，再汇总报告；不重复故障注入、回滚或原理图创建。若只需重新汇总证据，可使用以下既有控制器，它按完成记录跳过已完成阶段并保留结果；它会校验文件并写报告，应避免与另一运行中的同一控制器并发：

```powershell
Set-Location -LiteralPath 'D:\Apps\codex++\projects\eda-proof-preflight'
& 'C:\Users\Lenovo\.codex\tools\ic-student\python\Scripts\python.exe' `
  '.\scripts\run_exercise_transaction.py'
```

若核对失败，应保留原日志与当前文件，查明差异后再决定是否另做有记录的检查，不能覆盖完成记录或用预设输出替代真实导出。原件位于嘉立创本地项目目录，其实际绝对路径从`transaction/status.json`的`TARGET`读取。不要重新覆盖或初始化原件。CLI练习完成只解除预研的技术检查项，正式产品开发仍须等待立项通过。

## 正式MVP的三个案例

以下是**待立项通过后实现**的产品验收目标，当前CLI练习不等同于三案例已交付：

| 案例 | 目标结果 |
| --- | --- |
| CG-001 正确分压 | 真实网表中的10kΩ/10kΩ、精确3.3V、空载拓扑通过数值与容差合约 |
| CG-002 错误阻值 | R2改为1kΩ但仍要求原输出，约0.300V被数值规则拒绝，定位到元件/引脚/输出节点 |
| CG-003 授权ECO夹带误接 | 对授权参数改动设新的合法目标；干净候选通过，夹带受保护网络误接的候选因端点变化被拒绝 |

项目需实现的实质算法是端点关联图、网络结构指纹、实际变更集与逐字段授权集比较，以及带量纲的参数/容差验收。已有官方原理图审查Skill和社区合约工具，项目不声称首创语义审查，也不以CLI包装或报告排版作为创新证明。跨电压域上拉审查不计入本次MVP。

## 参赛规则与外部门槛

官方FAQ要求立项审核通过后正式开发，等待期间可以测试CLI。报名及提交窗口为2026年12月3日至2027年2月12日；具体变化以官方最新公告为准。

主进程尝试访问本机浏览器时，工具实际返回`Local browser access unavailable`，另一次原生连接报native pipe对应文件找不到。当前未能借此打开报名表或完成登录；这属于工具访问限制，不是主办方拒绝报名，也不表示已提交申请。尚无浏览器报名成功证据。

1. 本人使用真实嘉立创账号，填写姓名、联系方式并阅读同意官方规则；草案内身份和同意字段保持未填写，不代填、不虚构。
2. 正式提交立项后取得官方审核通过记录；赛道一经提交不可修改。没有真实页面记录就不能声明报名或获批。
3. 获批后正式启动开发，保留真实连续Git Commit/PR记录；本预研目录当前未建立正式产品Git历史。
4. 完成至少三个可运行案例、中文README与目标验收表；提供安装步骤、准确命令、预期和真实结果及限制。
5. 正式交付须在GitHub公开源码并在评审期间保持可访问；另发布展示真实输入、过程、异常与结果的演示视频，再通过赛事页提交。公开展示不能代替正式提交。

规则快照见[赛事页](research/contest.txt)与[FAQ](research/faq.txt)。这里不承诺获奖，不把理论计算、AI叙述、截图或文档草案当作硬件实测/项目完成证据。

统一参赛话题（正式GitHub README与视频话题/简介均须保留）：

`#嘉立创EDA AI生态热身赛`

## 立项提交后的技术启动

用户已确认提交立项申请；本地尚未观察到官网回执或审核通过状态。按用户要求，本目录在 `product_draft/` 推进隔离的本地技术原型。该草稿不是官方审核结果、正式交付仓库或获奖结论。

CLI 就绪探针 `lceda-pro doctor` 实际返回 `ok:true`、`connected:true`、版本匹配；新增原始记录位于 `evidence/readiness-20261209/`。原练习工程和 CLI 三态事务保持不变。

