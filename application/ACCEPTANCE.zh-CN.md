# 电路护航：目标与验收结果

记录日期：2026-12-11（Asia/Shanghai）。目标来自本项目已申报方案；用户确认立项审核通过，未另行读取官网回执。以下均为本地观察，不代表主办方审核或制造签核。

| 目标 | 实际完成情况 | 可复查证据 | 限制 |
| --- | --- | --- | --- |
| 读取真实 EDA 数据 | 在嘉立创 EDA 专业版副本运行 CLI，导出网表及 BOM | [正式事务](../formal_cases/transaction-20261211-approved/status.json) | 当前适配所附导出格式 |
| 明确正确基线 | CG-001 PASS / 0，10k/10k 理论 1.65 V | [正式报告](../formal_cases/transaction-20261211-approved/REPORT.zh-CN.md) | 理想 3.3 V、空载、±1% 电阻 |
| 拒绝不满足电压目标的换料 | CG-002 REJECT / 2，真实 1k 料，理论 0.3 V，仅两项电压规则拒绝 | 同报告 CG-002 | 非通用电路仿真 |
| 接受合法改版 | CG-003-CLEAN PASS / 0，新目标 0.29–0.31 V，11 项必要属性精确授权 | 同报告 CG-003-CLEAN | 授权由外部明确提供 |
| 拒绝夹带误接 | CG-003-MISWIRE REJECT / 2，R1-2、R2-1 越权并入 GND，拓扑不符 | 同报告 CG-003-MISWIRE | 误接后的公式诊断值不作实际输出 |
| 可恢复原始字节 | 另一副本执行 ROLLBACK.sh，PASS / 0、1.65 V、SHA-256 恢复一致 | 同报告 ROLLBACK | 干净候选保留 |
| 安装与独立复现 | 新 venv 安装 wheel，五项退出码 0/2/0/2/0，严格报告/BOM/指纹验收通过 | [安装回放](../evidence/clean-replay-20261211-052507-095728/summary.json) | 实测 Python 3.12.9 / Windows |
| 可搬移交付 | 实际 ZIP 解压至新中文及空格路径，独立回放通过，源码 74 tests / exit 0 | [打包验证](../evidence/delivery-build-20261210T213957279002Z/summary.json) | 离线回放不重启 EDA |
| 演示与解释 | 120 秒中文记录回放，原生图、输入、正常/异常/回滚、安装及边界说明；Release 附件已匿名下载核对 | [视频证据](../evidence/demo-export-20261211-054438-785948/summary.json)、[独立解码检查](../evidence/demo-main-review-20261211-054820-308192/review.json)、[发布回执](../evidence/publication-receipt-20261211.json) | 非桌面录屏，GitHub 提供下载附件，不声称在线播放 |
| GitHub 开源及参赛提交 | 公开仓库与 v0.1.0 Release 已发布；ZIP/MP4 匿名下载哈希一致，官网正式提交仍待页面回执 | [发布回执](../evidence/publication-receipt-20261211.json)、[发布说明](PUBLISH.md) | 首个 Git 提交晚于已有实现，未满足从启动阶段记录的理想流程；Release 不替代官网提交 |

核心为 Python 标准库中的确定性检查，运行不调用大模型。AI 参与开发及 EDA CLI 操作，原始命令记录与合成单元测试分别留证。未执行 SPICE、硬件实测或量产签核。

`#嘉立创EDA AI生态热身赛`
