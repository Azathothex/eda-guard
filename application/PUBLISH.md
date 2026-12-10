# 电路护航：本机发布步骤

目前本地交付 ZIP、演示视频、验收表和提交正文均已准备。GitHub CLI 已安装在本项目 `tools/github-cli/` 并核对官方校验和。实际 `auth status` 明确尚未登录；浏览器自动化入口连接失败，没有观察到浏览器登录状态。

## 账号登录

本机双击 [GITHUB_LOGIN.cmd](GITHUB_LOGIN.cmd)，按 GitHub CLI 及其打开的浏览器提示完成登录。一次性代码、密码或 Token 只在官方界面输入，不需要发送给助手。该入口仅执行官方 CLI 的登录及状态命令，不创建仓库或上传文件。

完成后重新运行 `scripts/16_publication_preflight.py`，给 `--output` 指定新的目录，`--bundle` 指向交付 ZIP，`--video` 指向实际 MP4，`--gh` 指向本机便携 gh.exe。只有真实认证命令 exit 0 才视为登录已确认。

## 发布与正式提交

1. 以实际登录账号创建 GitHub 公开仓库，推送当前真实 Git 历史，确认匿名可访问。
2. 创建版本发布，上传 `releases/eda-guard-0.1.0.zip` 及 `evidence/demo-export-20261211-054438-785948/eda-guard-demo.zh-CN.mp4`，核对下载文件的 SHA-256。若视频另用发布平台，保留评审期可访问的播放链接。
3. 在视频发布简介中完整保留 `#嘉立创EDA AI生态热身赛`，注明真实 CLI 记录回放、非桌面录屏及理论模型边界。当前成片未发布，不能以本地导出成功替代发布。
4. 将取得的仓库、版本及视频地址填入 `WORK_SUBMISSION.zh-CN.md`，核实官方现行要求后，在已通过立项审核的项目下提交作品并保存实际回执。

当前没有公开仓库、发布或官网作品提交的成功记录。账号及上传步骤完成后再更新状态。

本机成品校验值：

```text
eda-guard-0.1.0.zip
f5ef678ff1185e1bc843d4b05d38e7ff15cc68b348c7efba8cff7d71ef169d8d

eda-guard-demo.zh-CN.mp4
d64221178cdd08e15974c63a829ed0e7cd1447cfb34172a059883dc42f122ab6
```
