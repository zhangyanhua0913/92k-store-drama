# 92K 单人到店反转短剧

一个人开口，留一拍，再抖包袱。让顾客或店主出镜，店员可以在画外。这个 Skill 只做这一类门店短剧。旧项目仍能恢复和交付。

## 2.4 使用方法

1. 安装后让智能体新建门店项目，打开本地资料页。也可以在发行包中直接打开 `skill/assets/store.html`。选择剪法，按提示补素材。资料页只在本机打包原文件，含可能的拍摄信息，请勿上传至公开站点。
2. 填店名、产品、唯一主角、分句台词。已有原声视频可直接用；没有时提供授权照片，只规划一条主镜头。没有台词可先请智能体写。解压资料包，把 store.json 路径交给智能体。
3. 按需要提供产品照片或视频、门面和地址。地标引路才需要地标图及名称。单选或多选都可以，具体见 [参数与操作](skill/references/store.md)。

| 剪法 | 画面与节奏 |
|---|---|
| A 原声喜剧 | 完整表演，片尾产品特写 |
| B 门店引导 | 停顿切产品，片尾给出门面和地址 |
| C 产品开场 | 先看产品，再听顾客开口 |
| D 紧凑反转 | 缩短句间留白，保留完整对白 |
| E 地标引路 | 先交代周边地标，最后回到店门口 |
| F 竖屏双景 | 上方表演，下方产品，显示店名和地址 |

本地剪辑不调用模型。新的人物生成、补图和配音须按实际报价另行确认。照片按静态画面使用，缺少环境声时会注明静音区间。画面初筛不保证口型、身份或电话识别准确。Windows 可用本机中文 OCR，其他系统可选 Tesseract，面部运动检查可用 OpenCV 和 NumPy，安装器不自动下载这些组件。

## 快速安装

[下载最新发行版](https://github.com/zhangyanhua0913/92k-store-drama/releases/latest) 的发行 ZIP，核对发布页列出的 SHA-256，解压后运行。

- Windows 10/11 x64 双击 install.cmd。需要 PowerShell 5.1+ 和系统 tar。
- macOS 或 Linux 在解压目录终端运行 `sh install.sh`。需要 curl、tar 和标准校验工具。Linux 预置 Python 下载面向 glibc。
- 也可把下方指令交给能运行终端的智能体。其他宿主可直接导入 skill 目录，手动安装 CLI 后阅读 skill/references/92k.md。全局发现入口仅适用于支持的 Codex。

> 请从 https://github.com/zhangyanhua0913/92k-store-drama 的正式发行版安装门店短剧技能。先读安装说明和脚本，在我的电脑上运行安装器。令牌由我在本机终端隐藏输入。收费前先告诉我用途、单价和次数，只检索并加载当前任务所需能力。

安装前可阅读 [CLI 官方安装说明](https://api8.92k.fun/api/agent/v1/install.md)。安装器只为当前用户安装本技能和缺少的 92K CLI。首次下载的官方脚本与本版校验值不一致时请先核实新发行版。若缺 Python 3.10+ 或媒体工具，会询问是否从 Astral Python Build Standalone 和 npm 上的 ffmpeg-installer、ffprobe-installer 下载到 ~/.local/share/92k。优先使用系统已备工具。可跳过补齐，仅使用策划。Windows ARM64 请自备媒体工具。依赖按上游许可分别提供。

## 第一次使用

1. 没有令牌请到 [生成令牌](https://92k.fun/225)。只在本人本机运行 `92k --site cn auth login` 隐藏输入。不要把令牌粘贴进聊天、命令参数、文件或 Issue。
2. 需要独立配音时可到 [克隆本人音色](https://92k.fun/226)，安全提示页点击访问。使用同账号，令牌只用本人音色。回到本地运行 `92k --site cn speech voices --mine` 核对。
3. 可选启用全局发现。只注册一个用户级 92k-market 入口，供 Codex 在缺少能力时按需检索。不批量安装接口。关闭可执行 `92k --site cn agent remove --agent codex`。
4. 重新打开 Codex 会话，发送以下示例。每次付费前需确认用途、单价、次数和总额。安装自检只读，不试生成。

> 用 $92k-store-drama 给我的花店写一条短剧，有一个反转。先给我看剧本，别开始生成。

> 用 $92k-store-drama 读取我已解压的门店资料包。先告诉我每版还缺什么，已有主片只做离线剪辑。

## 维护与数据

从新版本解压目录重新安装即可升级。Windows 用 `powershell -NoProfile -File ./install.ps1 -Check` 体检，改为 -Repair 再提示配置或 -Uninstall 卸载。其他系统运行 `sh install.sh --check`、`--repair` 或 `--uninstall`。--offline 或 -Offline 跳过网络和 CLI 调用，需已安装 Python 才能执行完整复制检查。手动安装位于 ~/.agents/skills/92k-store-drama，未记录的修改请先备份。卸载保留 CLI、依赖和用户凭据。若曾跳过 Python 并手动安装，请核对目录内容后手动移除本技能目录。

CLI 不在 PATH 时，Windows 在 %LOCALAPPDATA%\92k\bin，其他系统在 ~/.local/bin。安装报告会显示路径。目录检索失败先检查网络和站点，重试 `92k --site cn catalog refresh`。系统中文字体和字幕渲染需在本机核验。客户选择的图片、声音或视频在调用外部模型时可能需要上传，先确认范围。请仅使用有权处理的素材。

仓库公开供安装和商业制片使用，具体范围见 LICENSE。
