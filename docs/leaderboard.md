# 搭建共享排行榜

所有人填写同一个榜单地址才能互相比较。项目不提供默认公共地址。独立服务提供 `/v1/leaderboard` 和 `/v1/models`，无需安装扩展、登录 Codex 或读取任何个人报告。**不要将本机报告服务 `backend/main.py` 或 18761 端口对外开放。**

## 共享模型统计

`GET /v1/models` 匿名查询最多 128 个型号的汇总。每次确认上传会用独立随机凭证执行 PUT，原子替换这份贡献；DELETE 撤回整份。Python 和 D1 只公开各型号的贡献份数与样本总和。服务端会看到单份贡献和连接 IP，小组内可能通过差分识别来源。不要把自报汇总当作基准测试结果。

- JSON 仅接受 rows 数组，1 至 16 个不同的标准格式型号，最多 4096 字节，不接受压缩。每行只含 model、first、solved、checked、errors、timed、ms。三类样本数各至多 10000，单轮平均至多一天。别名和越界记录留在本机，范围仅按型号格式检查，提交前须人工核对。
- 读写分别按来源限流，两个路径共用额度，每 60 秒 120 次读和 30 次写。429 返回 Retry-After。Python 采用进程内窗口，反代需在边缘另做限制。Worker 依赖 READ_LIMIT 和 WRITE_LIMIT，绑定异常时返回 503。[Cloudflare 限流](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/)按接入位置计数，允许短时偏差，不能作为全局精确配额。
- Worker 本测使用 Miniflare，按顺序加载 0001、0002 到临时 D1。仓库内 wrangler.json 是合成标识，禁止用它部署。测试命令为在 cloudflare 目录执行 npm ci 和 npm test，需先准备 backend 的虚拟环境。
- 本地自托管可用 http://127.0.0.1:18762，客户端只允许明确回环 HTTP 或 HTTPS 源，不跟随重定向。请勿上传真实数据测试。绑定失败可能表示响应丢失，重试会复用同一凭证。

## Cloudflare 免费版

使用 Workers Free 和 D1 可以省去自备服务器。确认账号使用免费计划，准备 Node.js 24 和项目 Python 环境，在项目目录运行以下命令。

```powershell
Set-Location cloudflare
npm.cmd ci
npm.cmd test
npx.cmd wrangler login --scopes account:read user:read workers_scripts:write d1:write
npm.cmd run deploy
```

首次使用时需要在账号中注册 workers.dev 子域名。部署脚本首次生成随机服务名，创建 D1 库，应用迁移并发布 Worker。请保留本机生成的 `cloudflare/wrangler.production.json`，下次在相同账号下执行部署命令可更新原榜单。把输出的 HTTPS 地址提供给参与者，无需附加接口路径。只有该 Worker 接口公开，个人报告服务仍在本机。

可在 `extension/.env.local` 写入 `VITE_AHP_BOARD=https://你的榜单域名` 并重新构建扩展以预填地址。预填不会自动参榜。地址会出现在扩展中，请勿放入凭证。

免费限额按账号共享。达到限额可能导致服务暂停，请关注 [Workers 配额](https://developers.cloudflare.com/workers/platform/pricing/) 和 [D1 配额](https://developers.cloudflare.com/d1/platform/pricing/)。公开接口接受自报分数，随机凭证不能证明真人唯一性，恶意提交也会消耗额度。

## 自行托管 Python 版

1. 在独立的服务目录准备源码与依赖，不复制个人的 `data`、`extension/dist` 或任何本机访问材料。Windows 下在该目录执行以下命令。

   ```powershell
   .\setup-ahp.ps1
   .\backend\.venv\Scripts\python.exe backend\leaderboard_server.py
   ```

2. 榜单进程监听 `127.0.0.1:18762`。在同一台电脑上可直接填写 `http://127.0.0.1:18762` 测试。用 `Invoke-RestMethod http://127.0.0.1:18762/v1/leaderboard` 可验证只读访问，空榜的 `counts` 全为 0。用 Ctrl+C 停止服务。
3. 跨设备使用时，在自己的 HTTPS 域名下将所需的榜单路径（`/v1/leaderboard`、`/v1/models`） 转发到该进程的同名路径。允许 GET、PUT、DELETE，传递 Authorization 请求头，禁用缓存，勿记录凭证或请求正文。向参与者提供形如 `https://rank.example.org` 的地址，不附带接口路径、参数或账号。客户端不跟随重定向。
4. 服务在自己的 `data/leaderboard.db` 保存凭证摘要和按 0.1 分为单位的整数（例如 825 表示 82.5 分）。请告知参与者数据保留与日志策略。该预览版适合可信小组，建议在入口限制访问范围和请求频率。凭证只保证同一凭证更新同一条记录，无法防止伪造分数或一人使用多个凭证。

## 参与者

在本机启动 AHP 并打开扩展的「排行榜」，填写组织者提供的地址。可以只看排名，或自愿提交本机的当前能力表现分。每个本机用户范围同时绑定一个榜单，切换前先退出。提交失败但可能已被服务器接收时，客户端会保留凭证供刷新、重试和退出。请在更换安装目录或清除记录前退出，详见[数据说明](../PRIVACY.md)。

地址填错或服务器永久关闭时，可在连接失败后选择「仅解除本机绑定」。这会遗失撤回凭证，不会请求服务器删除分数。临时断网时请保留凭证并稍后重试退出。

排行榜按分数降序列出前十名，同分合并显示。未进前十时自己的分数单独列在末行。能力表现分由具有重复证据的可计分维度平均得出。成长积分和可信度仅留在本机。旧版已上传的分数不会自动更新，样本、话题和维度覆盖可能不同。排名只适用于当前榜单。
