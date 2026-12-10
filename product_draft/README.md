# eda-guard 0.1.0

电路护航的确定性网表验收核心：Python ≥3.10、零运行依赖、MIT。已实际验证 Python 3.12.9 / Windows。它读取 Protel 网表、显式身份映射、JSON 合约和精确 ECO 授权，不调用大模型。

`#嘉立创EDA AI生态热身赛`

## 安装

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -X utf8 -m eda_guard --help
.\.venv\Scripts\eda-guard.exe --help
```

本目录是包源码。完整原生工程、正式案例报告和实际日志在上级项目目录；可搬移的离线案例及 wheel 在上级 `releases/eda-guard-0.1.0/`。

## CLI

```text
eda-guard --baseline baseline.net --candidate candidate.net
          --contract candidate-contract.json
          --baseline-contract baseline-contract.json
          --identity identity.json --authorization authorization.json
          --pretty --output report.json
```

`--baseline-contract` 默认沿用 `--contract`。需要改变候选输出目标时分别给旧/新合约；这不会授权额外的属性或引脚变化。退出码为 PASS=0、REJECT=2、BLOCKED=3、输入错误=4。

## 已验证案例

2026-12-11 的正式原生事务和独立 venv 安装回放均已完成。五项门禁为：基线 PASS/0；真实 1k 物料在原要求下 REJECT/2；同一候选在新要求下 PASS/0；同一授权及新要求下夹带接地误接 REJECT/2；回滚 PASS/0。准确报告见 `../formal_cases/transaction-20261211-approved/REPORT.zh-CN.md`。

CG-002 必须仅因名义与容差电压超限而拒绝；CG-003 误接必须包含 R1-2、R2-1 两条越权变化与完整端点分区不符。独立材料参考在候选变化前取得，BOM 不能用候选自身声明来证明自身正确。

最近完整单元测试 74 项通过，命令为在本目录运行 `python -m unittest discover -s tests -v`。实际原始输出保存在 `../evidence/full-suite-formal-20261211-051643-723362/`，不能用单元测试替代原生 EDA 接入。

## 范围

支持显式身份映射、属性/引脚网络 ECO 差分、网络端点分区、声明模型的数值/容差及 BOM 一致性。分压数值仅用于精确理想直流源、两只线性正电阻、空载和显式容差。未知数据或不支持输入应失败或阻断。

没有 SPICE、硬件实测或生产签核。误接候选显示的公式 0.3 V 只是参数诊断。BOM 一致性不等于实物或厂家全部规格验证。原生 DRC 是适配器另行运行的证据，离线 CLI 不冒充原生检查。

旧 Value-only 练习保留旧料号，有属性冲突，不能冒充真实物料改版。GitHub 公开、视频发布和赛事正式作品提交分别保留状态，目前未完成。

Windows 子进程回归及中文路径回放显式使用 UTF-8。PowerShell 中可先执行 `$env:PYTHONUTF8="1"`、`$env:PYTHONIOENCODING="utf-8"`；可搬移回放入口已对 Python 子进程使用 `-X utf8`。原始默认编码失败单独留存。
