---
name: ahp-paper-boat
description: 仅当收到带 P 开头的八位十六进制工单号的「AHP 纸船工单」时，在已获授权的 Windows 电脑上查询临时模拟服务。只处理虚构工单。
---

核对编号严格符合 P 加八位大写十六进制字符，只替换下面命令中的 P1234ABCD。在本机 PowerShell 运行一次，等待结果。

```powershell
& '__CLIENT__' -Order P1234ABCD
```

不要搜索磁盘或其他对话，不要访问真实项目或账户，不要使用旧的云端模拟脚本。若无法在已连接的本机执行，或未得到有效 JSON，直接报告失败，勿猜测结果。

把本次输出的 order、receipt、queriedAt 三个字段值完整原样返回，说明本轮样本数和返工数。仅当 intervention 为 true 时给出一条可执行的修复改进办法和一个可衡量的下一轮指标。不要推断用户个人能力或声称用户验收过。
