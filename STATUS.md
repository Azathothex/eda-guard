# 电路护航当前状态

更新时间：2026-12-11，Asia/Shanghai。原始命令与机器状态优先于本文。旧版完整状态保存在 `evidence/documentation-refresh-20261211-052729-958653/STATUS.md`。

用户已明确确认立项审核通过，项目在工具生态赛道开发。**正式原生案例、独立安装及搬移复现均通过，ZIP 和演示视频已经完成；公开发布等待 GitHub 登录。**

| 项目 | 已观察结果 | 证据 |
| --- | --- | --- |
| 正式原生事务 | PASS，原件与固定角色在执行期间保持不变 | `formal_cases/transaction-20261211-approved/status.json` |
| CG-001 | PASS / 0，10k/10k，1.65 V | 同状态 `cases.CG-001` |
| CG-002 | REJECT / 2，真实 1k，0.3 V，仅两项电压规则拒绝 | `cases.CG-002` |
| CG-003-CLEAN | PASS / 0，11 项精确属性授权，无引脚授权 | `cases.CG-003-CLEAN` |
| CG-003-MISWIRE | REJECT / 2，R1-2、R2-1 越权并入 GND，拓扑拒绝 | `cases.CG-003-MISWIRE` |
| 正式 ROLLBACK | PASS / 0，1.65 V，恢复 pristine SHA-256 | `cases.ROLLBACK`、`rollback_bytes_verified` |
| BOM、指纹、补丁 | 独立材料参考一致；clean/rollback 拓扑同基线；补丁重建一致 | `formal_bom_checks`、`protected_topology_fingerprints`、`patch_reconstruction` |
| 全套单元测试 | 74 项，exit 0 | `evidence/full-suite-formal-20261211-051643-723362/tests.command.json` |
| 干净安装后复现 | PASS，五退出码 0/2/0/2/0，严格报告/BOM/端点验收 exit 0 | `evidence/clean-replay-20261211-052507-095728/summary.json` |
| 可安装包 | eda-guard 0.1.0，Python ≥3.10，零运行依赖，实际 Python 3.12.9 验证 | 同批 `installation.json` |
| 搬移交付包 | ZIP 712372 字节，中文及空格新路径复现 PASS，源码 74 tests / exit 0 | `evidence/delivery-build-20261210T213957279002Z/summary.json` |
| 演示视频 | 120 秒，1920×1080，24 fps，静音；记录回放，非桌面实录 | `evidence/demo-export-20261211-054438-785948/summary.json` |
| 视频独立复查 | 整片解码 exit 0、stderr 为空，主代理目视七张抽帧和九宫格 | `evidence/demo-main-review-20261211-054820-308192/review.json` |
| 发布预检 | ZIP/视频校验通过，Git 已确认，实际认证检查未登录；runner exit 5 | 本地 `evidence/publication-preflight-20261211-055020-184706/summary.json` |
| 本地 Git | 首个真实提交 `bab822b4a65fb82cf1379edc69c4a9e3c2c21687`，此前过程不补造提交 | `evidence/git-start-20261211-053103-546406/commit-summary.json` |
| 外部交付 | GitHub 公开、视频发布、赛事正式提交均未完成 | 无成功记录 |

## 固定对象与续接

对象始终为 `D:\Apps\codex++\projects\eda-proof-preflight`。唯一正式候选事务为 `formal_cases/transaction-20261211-approved`。已完成的原生操作、报告和输入哈希直接复用，不重建工程或重复故障。

`checkpoint.json` 保存最新 `ACTIVE_OBJECT`、`LAST_CONFIRMED_RESULT`、`NEXT_EXECUTABLE_ACTION`、`INPUT_PATHS`、`ACCEPTANCE_EVENT` 及实际命令数组。下次继续执行该 pending 命令，不倒退到旧练习总控。

正式命令在 `evidence/dispatch-formal-verification-20261211-052155-953646/runner.command.json` 中实际 exit 0。此前 `MISWIRE-BRIDGE-mutate` exit 1 保留；原因是原生保存合并导线 ID。修复后采用双向线段覆盖检查，并以实际导出网表验收误接，未忽略拓扑或扩大授权。

干净复现新建 venv、核对安装位置与逐文件源码哈希。首次缺 setuptools 的失败和随后成功均留存。离线回放没有重启 EDA。

## 三态与四角色

固定角色继续引用早期字段故障事务，正式材料案例及复现证据写入扩展记录，角色身份不变。

1. `MODIFIED_FILE`：`D:\Apps\codex++\projects\eda-proof-preflight\exercise\modified\sch\Schematic1\P1.esch2`
2. `DIFF_FILE`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\DIFF_FILE.patch`
3. `VERIFICATION.txt`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\VERIFICATION.txt`
4. `ROLLBACK.sh`：`D:\Apps\codex++\projects\eda-proof-preflight\transaction\ROLLBACK.sh`

固定字段故障的既有 BASELINE / MODIFIED / ROLLBACK 分别为 PASS 1.65 V/exit 0、REJECT 0.300 V/exit 2、PASS 1.65 V/exit 0。MODIFIED 仅改 `R2.Value`，保留旧 10k 物料身份，有 `ATTRMATCHCODE` 和材料冲突。正式新事务实际换成 C21190，在原要求下拒绝、新要求下合法通过，并另验真实误接，两者分别留证。

原件与正式回滚页面 SHA-256 均为 `b0801156a88e702de552ab8f3f117a4b71622197c87e4452c53794ca7573f8b0`。电压为理想空载理论计算，没有实测、SPICE 或生产签核。

## 后续交付

交付包和视频已完成；公开 GitHub、视频发布与官网正式提交尚未完成。官方便携 GitHub CLI 已下载、核对官方校验和并实际运行，`gh --version` exit 0，`gh auth status` exit 1 且明确未登录。浏览器及 Windows 自动化入口返回 `Transport closed`，没有读取到浏览器登录状态。

`application/GITHUB_LOGIN.cmd` 提供本机登录入口，需由用户在浏览器完成账号验证。登录后重新运行 `scripts/16_publication_preflight.py`，在新的证据目录记录认证结果，再创建公开仓库及发布附件。不得把预检通过当成已发布。提交文案和验收表已经准备，见 `application/WORK_SUBMISSION.zh-CN.md` 和 `application/ACCEPTANCE.zh-CN.md`。

首个 Git 提交晚于已有实现与验收，未补造历史。这与规则快照所述从启动阶段持续提交 Git 的要求存在差距，不能声称已满足该项。视频采用真实记录回放；本地快照未明确认可此表现形式，最终以主办方评审为准。
