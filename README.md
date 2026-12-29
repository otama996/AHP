# AHP · AI Human Profile

**简体中文**　|　[English](README.en.md)

AHP 帮你回顾自己如何与 AI 协作。打开六维评分中的「逻辑表现」，就能看到有多少次对话体现了因果推理、论证结构和批判性思维。成长积分不设上限，能力表现和证据可信度分别显示。

**[下载 Windows x64 安装包 · 0.2.6](https://github.com/otama996/AHP/releases/download/v0.2.6/AHP_0.2.6_x64-setup.exe)**　·　[更新说明](https://github.com/otama996/AHP/releases/tag/v0.2.6)　·　[历史版本](https://github.com/otama996/AHP/releases)

支持 Windows 10（19041 及以上）和 Windows 11。GitHub 独立安装包未签名，Windows 可能提示未知发布者。也可以使用[微软签名的在线安装器](https://get.microsoft.com/installer/download/9NW6ML0K9FF2)从 [Microsoft Store](https://apps.microsoft.com/detail/9NW6ML0K9FF2) 联网安装。两个版本分别保存本机记录。

**0.2.6 更新**　修复商店版执行评分、报告和名片同步指令时可能出现的「拒绝访问」。设置页现在分别显示程序目录和记录目录。升级后请重新复制指令。

![AHP 我的评分，使用虚构数据展示六维评分和各项证据](zh-score.png)

| [模型表现](zh-models.png) | [月报](zh-month.png) | [个人名片](zh-profile.png) |
| --- | --- | --- |
| 按模型和推理档位比较耗时、估计出错率和一次解决率 | 回顾每周和每月的活动，导出 Markdown 报告 | 记录个人偏好，逐条审核 AI 提炼的建议 |

## 第一次评分

1. 选择 ChatGPT 导出文件，或授权同步本机 Codex 记录。
2. 在「我的评分」核对样本范围，复制评分指令，粘贴到可用的 Codex 会话中发送。
3. 保持 AHP 打开。复核完成后，在「我的评分」查看结果和证据。

模型服务可能处理所选片段。报告保存在本机，参榜和 GitHub 同步由你决定。截图使用虚构数据，AI 评分仅供个人复盘。请勿公开提交聊天原文、数据库或凭证。

[产品主页](https://otama996.github.io/AHP/)　·　[隐私策略](https://otama996.github.io/AHP/privacy.html#zh)　·　[查看 0.2.6 源码](https://github.com/otama996/AHP/tree/source-0.2.6)　·　[源码 ZIP](https://github.com/otama996/AHP/archive/refs/tags/v0.2.6.zip)

应用源码在 `source-0.2.6` 分支，`main` 用于官网。源码采用 [MIT + NO CLAUDE (MITNC-1.0)](LICENSE) 受限许可，Anthropic、Claude 及相关主体和用途的排除范围见第 2 节。
