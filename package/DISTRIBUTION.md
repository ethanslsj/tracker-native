# Windows x64 在线安装

从 [GitHub Releases](https://github.com/ethanslsj/tracker-native/releases/latest) 下载 `Tracker-Enhanced-Windows-x64-Bootstrap.zip`。`SHA256SUMS.txt` 提供对应的校验值，PowerShell 可用 `Get-FileHash .\Tracker-Enhanced-Windows-x64-Bootstrap.zip -Algorithm SHA256` 核对。

将 ZIP 全部解压到可写目录，双击 `Start-Tracker.cmd`。首次启动会调用 `Bootstrap.cmd`，准备完成后按任意键继续。以后使用同一个启动文件。首次使用和 MCP 接入详见根目录 README.md。

首次准备需要联网下载固定版本的官方 Tracker、Python 3.13.11、Java 21 JDK、FFmpeg 9.1 和 Python 依赖。downloads.json 保存所有下载 URL 和 SHA-256。文件下载完成且哈希验证通过后才会使用，重复运行会复用已验证下载。下载失败后可重新运行。

如果机器尚未安装官方 Tracker 6.3.5，首次准备会打开官方安装器并出现 Windows 管理员确认。按官方步骤完成安装，保持默认安装目录，随后自动继续准备。已经安装到其他位置时，在 PowerShell 执行 Bootstrap.ps1 -TrackerHome 'D:/Apps/Tracker'。已有 Java 21 JDK 时可添加 -JdkHome 参数减少首次下载。

启动增强版后，Java、Python、FFmpeg 均使用解压目录内的运行时。可以移动整个目录。Tracker 偏好设置、MCP 本机连接和实验恢复数据仍按软件现有逻辑保存在当前 Windows 用户目录，移动软件目录不会移动这些用户数据。

Start-Tracker.ps1 -Project 'D:/Physics/example.trk' 可直接打开工程。添加 -Console 会在终端显示运行日志。

准备完成后，打开 demo/synthetic-motion.trk 即可试用。示例仅包含程序生成的小球视频和标记数据。

MCP 客户端使用 runtime/python/python.exe，参数为 -m tracker_mcp.server，并设置 TRACKER_MCP_ALLOWED_ROOTS 为实际允许访问的目录。Windows 多目录用分号分隔。请使用解压后 Python 的完整路径。无需自动修改客户端配置。

发布包提供增强源码、下载清单和安装脚本。安装成功后可以删除 `downloads` 缓存和 `runtime/build-jdk` 编译目录以节约空间。重新运行安装程序时会按需下载。许可证和来源见 THIRD-PARTY-NOTICES.md。
