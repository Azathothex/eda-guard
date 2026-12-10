# 电路护航：改版电气验收工具

状态：**公开交付已完成，待官网正式作品提交**。以下链接均为已实际访问并核验的公开地址；它们不是赛事官网提交回执。

- GitHub 公开源码：[https://github.com/Azathothex/eda-guard](https://github.com/Azathothex/eda-guard)
- v0.1.0 Release：[https://github.com/Azathothex/eda-guard/releases/tag/v0.1.0](https://github.com/Azathothex/eda-guard/releases/tag/v0.1.0)
- ZIP 交付包：[下载](https://github.com/Azathothex/eda-guard/releases/download/v0.1.0/eda-guard-0.1.0.zip)
- 演示视频下载：[下载](https://github.com/Azathothex/eda-guard/releases/download/v0.1.0/eda-guard-demo.zh-CN.mp4)

## 解决的问题

面向使用 AI 或脚本改原理图的硬件开发者。器件换对了，不代表输出目标仍满足；授权更改一个阻值，也不代表允许顺便改变引脚连接。电路护航在 EDA 改版后读取原生导出的网表，以显式身份、精确 ECO 授权、电气要求和完整端点分区验收候选，输出可供程序处理的 JSON 与退出码。

## 已实现内容

嘉立创 EDA 专业版的真实 CLI 用于副本操作、真实换料、误接注入、DRC、网表及 BOM 导出。确定性 Python 核心比较器件属性与物理引脚网络，逐项核验授权，并在声明的两电阻空载模型中计算名义输出与最坏容差。输入缺失、不支持或基线不满足要求时阻断。代码采用 MIT 许可证。

三个目标案例加干净对照与回滚共五项：

| 案例 | 输入与观察 | 结果 |
| --- | --- | --- |
| CG-001 | 10k/10k、3.3 V 理想源，理论 1.65 V | PASS / 0 |
| CG-002 | R2 从 C25804 / 10k 换成 C21190 / 1k；仍用旧输出要求，理论 0.3 V | REJECT / 2，仅两项电压范围拒绝 |
| CG-003-CLEAN | 同一候选与 11 项精确属性授权，新输出目标 0.29–0.31 V | PASS / 0 |
| CG-003-MISWIRE | 同一新要求、同一授权，再桥接输出到 GND | REJECT / 2，两个越权引脚变化及拓扑不符 |
| ROLLBACK | 另一候选副本运行回滚，再用原输入要求 | PASS / 0，1.65 V，恢复原始页面 SHA-256 |

正常换料保持完整端点分区；误接改变分区；回滚恢复。独立材料参考先于候选变化取得并冻结授权，BOM 与参考声明一致。五例原生原理图 DRC 均为零违规，另由本工具检查电压目标与授权。

## 如何复现

从 Release 下载 `eda-guard-0.1.0.zip`，按包内中文 README 安装 wheel 并运行 `replay.py`。该入口使用固定的真实导出案例，不需要启动 EDA；完整的原生工程、命令、报告与回滚也在包内。解压到新的中文及空格路径后已实际复现五项结果，严格验收通过；源码回归 74 项通过。

开发者也可从仓库安装 `product_draft`。具体命令、五例预期退出码、[目标验收表](ACCEPTANCE.zh-CN.md)和[正式案例报告](../formal_cases/transaction-20261211-approved/REPORT.zh-CN.md)均已提供。

## 演示与边界

视频长 120 秒，展示真实 CLI 命令记录、原生导出图、字段节选、正常换料、目标变化、误接拒绝与回滚。它是记录的视觉回放，无音轨，非桌面实时录屏；完整 argv、stdout、stderr 与哈希另存。视频已整片解码并抽帧检查。公开链接是 GitHub Release 下载附件，不将其描述为在线播放页。

电压属于理想直流源、空载与正线性电阻的理论分析，未做 SPICE 或硬件实测。误接报告中的公式诊断 0.3 V 不能视为误接电路的实际输出。BOM 一致性不代表实物鉴定或厂家全部规格验证。核心运行不调用大模型，不虚构模型适配或实测记录。

本项目在已有实现与验收后才创建首个真实 Git 提交，此前过程由原始命令证据保留，未补造过去的提交与日期；这与从启动阶段持续记录 Git 的规则要求存在差距，请主办方据实判定。立项审核通过与最终作品提交分别记录。

`#嘉立创EDA AI生态热身赛`
