# 92K 门店短剧制作

给 Codex 一组门店照片、所在城市和主打商品，先审剧情与分镜，再按需制作视频。可只写稿或单独修改一镜。首发采用本机智能体 + 92K CLI + 本机 FFmpeg。生成服务按所选模型计费。

## 2.3 新增功能

- 可逐步确认、只审文案和人物造型，或主动选择自动模式。上传和付款另行授权。按镜比较可用通道和当次报价，单改字幕无需重新生成。遇到存储保护请只查原单。
- 已有单人原声主片、带现场声的产品视频和一张门店照片时，先按实听台词分句，智能体定位停顿并试剪两种版本。交付两个剪法，每种均有带字和无后加字幕的视频，以及字幕文件和本地对比页。看 [分步制作方法](skill/references/studio.md) 和 [双版试剪说明](skill/references/finish.md)。
- 可选本机 OpenCV 与 NumPy 检查正脸、外观变化和口部运动。可用 Windows 中文 OCR 或其他系统已有的 Tesseract 初筛电话。可选项不会随安装器自动下载；缺项保留人工检查。音量边界不能识别台词，运动检测不能证明身份或口型准确，抽帧也可能漏掉联系方式。
- 交给智能体的示例指令　“用 $92k-store-drama 检查这条原声片，把产品切在停顿里，做自然表演和到店引导两种剪法。只在本机处理，先给我预览。”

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

> 主角和产品用我选的实拍。请做分镜和声音表，门头去电话，生成前给我报价。

## 维护与数据

从新版本解压目录重新安装即可升级。Windows 用 `powershell -NoProfile -File ./install.ps1 -Check` 体检，改为 -Repair 再提示配置或 -Uninstall 卸载。其他系统运行 `sh install.sh --check`、`--repair` 或 `--uninstall`。--offline 或 -Offline 跳过网络和 CLI 调用，需已安装 Python 才能执行完整复制检查。手动安装位于 ~/.agents/skills/92k-store-drama，未记录的修改请先备份。卸载保留 CLI、依赖和用户凭据。若曾跳过 Python 并手动安装，请核对目录内容后手动移除本技能目录。

CLI 不在 PATH 时，Windows 在 %LOCALAPPDATA%\92k\bin，其他系统在 ~/.local/bin。安装报告会显示路径。目录检索失败先检查网络和站点，重试 `92k --site cn catalog refresh`。系统中文字体和字幕渲染需在本机核验。客户选择的图片、声音或视频在调用外部模型时可能需要上传，先确认范围。请仅使用有权处理的素材。

仓库公开供安装和商业制片使用，具体范围见 LICENSE。
