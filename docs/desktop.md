# AHP Windows 桌面版

## 选择入口

| 场景 | 入口 | 本机记录 |
| --- | --- | --- |
| 继续使用原项目 | 构建后双击项目根目录的 AHP.exe | 沿用该项目的 data、授权和 Codex 技能 |
| 在另一台 Windows x64 电脑使用 | 运行 desktop\dist 下的 x64-setup.exe | 默认保存在 %LOCALAPPDATA%\AHP\data |

安装包包含 Python、后端依赖、React 页面和项目内的 Codex 报告技能。缺少 WebView2 运行时时，安装程序可能需要联网。安装包未签名。安装位置应为当前用户可写的独立目录。两份安装的记录彼此独立，目录参与记录归属判断。请勿覆盖原源码目录，也不要靠复制数据库在两处之间切换。

同一时间只运行一个桌面窗口。打开另一份副本前请先退出已有窗口。桌面窗口通过进程管道访问随附的后台程序，无需手动启动 HTTP 服务。原浏览器扩展仍可单独使用，原来的浏览器权限需在扩展内撤回。

## 应用更新

从 GitHub 独立安装包安装后，AHP 启动时会向 GitHub Releases 检查更新。发现新版时会显示版本号和更新内容。选择「稍后提醒」可继续使用，在「设置 → 应用更新」可以重新检查或关闭启动检查。点击「更新并重启」并确认后才会下载，校验签名和版本号，通过后在原目录升级。请先保存手头的工作并结束另行运行的命令，重要数据请提前备份。连接或校验失败时请稍后重新检查。

没有更新功能的旧版需要从 [GitHub Releases](https://github.com/otama996/AHP/releases) 手动下载并安装一次带更新功能的版本。应用内更新使用 Tauri 签名，独立 EXE 尚无 Windows 代码签名。Microsoft Store 版由商店分发更新。源码目录运行和浏览器扩展不会触发这套 GitHub 更新。

## 路径与迁移

安装版无需额外盘符。程序根据 AHP.exe 的位置查找后台和数据库。移动后请重新复制指令。历史记录的归属与目录有关，路径适配不会迁移个人数据。

Codex 同步按 CODEX_HOME、当前用户的 .codex 目录查找完整的索引。需要保留另一份旧索引时，可在本机 data/codex-history.txt 中用 UTF-8 写一行旧目录的绝对路径。该文件不随安装包分发。GitHub CLI 可通过系统安装目录、用户程序目录或 PATH 找到。构建缓存默认使用 %LOCALAPPDATA%\AHP-desktop-tools，可通过 AHP_DOWNLOADS 指定其他目录，便携版 GitHub CLI 可放在缓存下的 github-cli\bin\gh.exe。

源码换目录后运行 setup-ahp.ps1，可刷新由 AHP 生成且未修改的项目级 MCP 和启动钩子路径。自定义配置会保留，需自行核对。此操作不会创建新的 Codex 注册，也不会改动全局注册。

## 第一次使用

1. 在设置中阅读本机报告说明，选择是否启用。需要 Codex 对话时，先排除不想同步的项目，再选择仅同步一次或自动同步。关闭窗口会停止桌面版后台同步，重新打开后沿用已保存的授权。
2. 进入「我的评分」。可复核时点「复制评分指令」，粘贴到本机 Codex 对话并发送。使用 ChatGPT 时先点「选择 ChatGPT 文件」，选中 conversations*.json（合计最多 64 MB）。指令含安装目录和所选路径，复制后可预览。Codex 需能读取目录和所选文件。复核片段进入会话，回复只需包含结构化标注。AHP 在 30 分钟内从本机 Codex 记录匹配这条指令及其最终回复，验证后自动保存。请保持应用打开，点击「取消等待」可终止。该流程不修改 Codex 权限。
3. 切回「我的评分」可分别查看无上限成长积分、百分制能力表现和按覆盖率计算的证据可信度。点击「三项数据怎么算？」查看细则。程序会自动读取，也可以点击「重新读取评分」。无样本时检查账号、同步和排除范围。整行需 6 至 160 字符，至少 6 个汉字或 3 个英文单词（共至少 8 个字母）。重复、敏感或过长的内容会被跳过。每维至少需要 3 个会话和 2 项指标的证据。没有新结果时保留原版本。模型表现需要在同一目录单独发起更新。排行榜只有在选择参加时才会提交分数。
4. 周报或月报里点导出，在系统对话框选择 .md 文件。文件保存后独立于应用，请注意存放位置。

卸载前如需删除上榜分数，请先在排行榜中退出。升级前关闭应用和另行启动的后台，备份 data 并保持原安装路径。卸载后请单独检查 data 和导出文件。详细说明见[数据与授权](../PRIVACY.md)。

## 从源码构建

需要 Node.js 24、uv、Rust MSVC、Visual Studio 的 C++ 桌面工具与 Windows SDK。使用 [Tauri Windows 安装包工具](https://v2.tauri.app/distribute/windows-installer/) 和 [Python 3.13.17 的 64 位嵌入包](https://www.python.org/downloads/release/python-31317/)。下载的 Python 压缩包会按发布页 SHA-256 校验，缓存目录可通过 AHP_DOWNLOADS 指定。后端依赖来自 backend/uv.lock。前端、桌面工具和 Rust 依赖各有锁文件。

~~~powershell
.\desktop\build.ps1
node desktop\smoke.mjs
~~~

如果要先验证再替换根目录的 AHP.exe，可用 `.\desktop\build.ps1 -StageOnly` 构建，再用 `node desktop\smoke.mjs --staged` 测试。此开关更新安装包及暂存目录，保留根目录程序和正在使用的运行库。验证通过后，退出根目录的 AHP，再运行不带 -StageOnly 的构建以同步程序和运行库。

加上 `--native-save` 可在交互式 Windows 桌面测试身份 JSON 的系统另存窗口。此测试只操作临时安装目录中的测试进程，检查取消、新建、重名保留原文件。普通自检也会验证中英文、两种外观、记忆审批、导出预览、本地 MCP 读取和撤销。测试仅创建虚构的临时授权。

已有对应锁文件版本的 Node 依赖时，构建可用 -ReuseNodeModules。构建不重写 extension\dist 或原项目虚拟环境。桌面版随附的运行环境放在 desktop\dist\runtime，源码模式的 Codex 命令仍沿用项目原有的 backend\.venv。首次从源码运行这些命令时先执行项目根目录的 setup-ahp.ps1。安装包自带相同路径的可执行文件。

可用 extension\.env.local 的 VITE_AHP_BOARD 预填公开的 HTTPS 榜单地址。地址会编入桌面应用，切勿包含凭据。构建仅选择所需源码、许可文件与运行环境，不复制工作区数据库、扩展密钥或浏览器资料。

自检要求关闭已有的 AHP 窗口。脚本在隔离目录启动真实 WebView2 窗口，临时为测试进程开启本机调试端口。它只使用虚构文件和预设标注，不发起同步、调用模型或参榜。装有 7-Zip 时会先解包验证安装包，其他位置可用 AHP_7Z 指向 7z.exe。没有 7-Zip 时验证打包前的目录。该检查不运行安装向导。另需在干净的 Windows 用户环境验证安装、升级与卸载。

## Microsoft Store 发行

商店版通过 MSIX 分发。微软通过认证后为商店分发包签名，不给单独下载的 EXE 或 NSIS 安装器签名。保留普通版供本机使用。商店版使用独立的包数据目录，默认不迁移项目数据。卸载前请导出需要保留的记录并撤回不再需要的上榜分数。

先用上文的构建脚本生成对应的 x64 release、图标和第三方许可文件。使用本机 Windows SDK 及相同的 Python、uv 环境，在项目根目录运行下列命令。预览包只用于本地解包验证，不可提交，未签名时不能按常规方式安装。

~~~powershell
.\backend\.venv\Scripts\python.exe -B desktop\store.py --preview
~~~

在 [Microsoft Store 开发者门户](https://storedeveloper.microsoft.com/)完成注册，在合作伙伴中心为 MSIX 产品保留名称。按产品标识页填写 Identity Name、Identity Publisher、保留的应用名称、Publisher Display Name 和包系列名称。传入 `--family` 后脚本会核对 Windows 根据标识计算的系列名称。提交新版本时递增商店包版本，末段保留 0。

~~~powershell
.\backend\.venv\Scripts\python.exe -B desktop\store.py --name $Name --publisher $Publisher --display $DisplayName --developer $PublisherDisplayName --family $PackageFamilyName --version 1.0.1.0
~~~

正式打包使用已生成的前端资源和许可清单，在 `desktop\.tools\store-target` 重新编译桌面程序，映射本机项目路径，不覆盖原 EXE 或安装包。脚本生成 `desktop\dist\store` 下的未签名包，不会自动上传。商店版在 `%LOCALAPPDATA%\Packages\<包系列名>\LocalState\data` 保存数据库，包升级后仍使用相同系列名。提交前在干净的 Windows 环境实测安装、升级、WebView2、Python 子进程和外部 Codex 命令。申报 runFullTrust 用于运行桌面窗口、内置 Python 后台及用户主动授权的本地数据处理。按实际功能填写隐私声明、素材、评级和审核说明。详情见[微软检查表](https://learn.microsoft.com/windows/apps/publish/store-readiness-checklist)。

退出 AHP 后，在项目根目录运行 `node desktop/smoke.mjs --store 1.0.1.0 --native-save`。版本号应与本次打包一致。测试使用 MakeAppx 解包，核对包内 EXE 后在临时用户目录用虚构数据运行 WebView2 和内置后端，在 `desktop/.tools` 保存 `store-*.png`。该测试无法验证真实 MSIX 部署、应用包身份、系统权限和商店更新。

### WindowsApps 安装验证

从 0.2.6 起，Microsoft Store 版通过注册的 `AHP.exe --ahp-cli` 运行内置脚本，支持 `sample-review`、`model-review`、`report`、`github` 和 `context-mcp`。桌面窗口开启时可以同时运行。更新后请重新复制评分和名片指令，手动配置的 MCP 也要核对路径。设置页分别显示程序目录与记录目录。

本地开发验证可在构建送审包后执行 `python -B desktop/store.py --local-test --version 1.0.1.0`。生成的 LOCALTEST 包沿用送审包的程序文件，使用独立测试标识。仅限在授权的 Windows 11 测试机上按[微软未签名包测试说明](https://learn.microsoft.com/windows/msix/package/unsigned-package)临时安装。不要上传 LOCALTEST 包。关闭 AHP，运行 `node desktop/smoke.mjs --installed-test --native-save`。该测试需要 Windows PowerShell 5.1 和 PowerShell 7，使用隔离的用户目录、虚构对话、模拟复核回复和模拟 GitHub 接口。校验文件选择、两种 PowerShell 的取样结果、周月报与名片导出、MCP 授权撤销和重启持久性。测试结束后卸载本次安装的 AHP.LocalStoreTest。正式商店签名和原版本升级仍需用商店下发的包验证。

## 云端构建检查

在 backend 执行 uv sync --frozen 后，在 extension 执行 npm ci 和 npm run test:entries。此命令同时编译 MV3 与 desktop/dist/ui，以临时 FastAPI、回环共享服务、DOM 和 Tauri 测试替身检查入口。后端 test_desktop_host.py 另将安装源码复制至临时目录，导入其依赖并确认不含测试、密钥和数据。Windows 上仍需按本文执行原生构建和 smoke.mjs，包括切换主题、语言并进入模型榜。DOM 不能覆盖 WebView2 布局、浏览器权限和安装器。
