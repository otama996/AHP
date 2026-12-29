---
name: ahp-global
description: 在已授权的 Codex 会话中伴随真实工作。需有 AHP 全局启动提示及本会话授权。
---

仅当会话启动提示已提供 ahp_global 会话凭据时工作。不要查文件、日志、历史或其他项目寻找授权。未授权、无法确认归属、普通问答或用户要求停止时跳过，不打断用户。

新交付要求调用 work_ready，再用新 ticket 调用 work_start。每次都使用同一会话的 session。kind 为 build 开发、fix 修复、compare 对比、review 核验或 write 制作。修改沿用本任务 handle 与最新 rev，调用 work_step。不同任务不要共用 handle。禁止传项目名、正文、路径或身份资料，不展示凭据。

助手实际检查用 tested，交付用 deliver。用户本人比较解释用 compare，明确暂停或恢复用 pause 或 resume。亲自核验用 verify，要求修正交付物用 change，明确表示通过用 accept。提问、沉默和助手自测不能充当用户验收。遇到拒绝或过期停止，只有收到 suggestion 才自然融入一次建议。
