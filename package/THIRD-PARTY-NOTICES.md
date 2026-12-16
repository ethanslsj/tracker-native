# 许可证与来源

公开 Bootstrap ZIP 携带本项目 Java 增强源码、Python 后端源码、构建与下载脚本、下载清单和许可证文本。运行时与编译后的增强 JAR 在收件人机器本地生成。SOURCE-SHA256.json 记录所携带源码快照。

Java 增强代码按 GNU GPL v3 或更高版本分发，完整许可证见 LICENSE。Tracker.java 与 TrackPlottingPanel.java 来自 Open Source Physics Tracker 6.3.5 并包含本项目修改，其余增强类与构建脚本也随包提供。上游源码与版权声明可在 https://github.com/OpenSourcePhysics/tracker/tree/version_6.3.5 查阅。编译时引用接收者已安装的官方 Tracker JAR。

Python 后端按 MIT 分发，见 app/backend/LICENSE。bootstrap 和打包脚本与 Java 增强部分一同按 GNU GPL v3 或更高版本分发。

官方 Tracker 6.3.5 为 GPL v3 或更高版本，下载来源为 https://physlets.org/tracker/installers/download.php?file=Tracker-6.3.5-windows-x64-installer.exe 。其中还包含 OSP、Xuggle、SLF4J 与 Java 运行时。原始 JAR 内的许可与版权文件、Tracker_README.txt、JRE legal 目录会在本机 portable 文件夹中完整保留。复制范围排除 tracker.prefs、安装/运行日志、卸载器、用户视频和实验文件。

Python 3.13.11 Windows embeddable distribution 下载自 python.org，许可证保存在 runtime/python/LICENSE.txt，其中包含 PSF 和捆绑库的许可。Python wheel 直接从 PyPI 原始 wheel 解压，保留各包 dist-info 中的许可和元数据。精确版本、URL、SHA-256 与 PyPI 许可字段记录在 downloads.json。依赖包括 NumPy、OpenCV headless、MCP SDK、Pydantic、HTTPX、Starlette、Uvicorn 等，运行时不会读取打包者的 Python 配置。

FlatLaf 3.6.2 按 Apache License 2.0 分发，下载自 Maven Central，许可文本保存在 app/lib/flatlaf.jar 的 META-INF/LICENSE。

Bootstrap 编译用 Eclipse Temurin OpenJDK 21 下载自 adoptium/temurin21-binaries 官方 GitHub release。JDK 原始 legal 目录保留。Java 运行时复制官方 Tracker 自带 OpenJDK 21.0.5，许可保存在 runtime/tracker/OpenJDK-21.0.5.jre/legal。

Bootstrap 下载 FFmpeg 9.1 essentials build，来源为 https://www.gyan.dev/ffmpeg/builds/ 。此构建包含 GPL 组件，原始 LICENSE 和 README 随下载保留。

发布附件包含源码在线安装包和 SHA-256 校验文件。安装程序从各组件的上游服务下载依赖，并按 downloads.json 中的 SHA-256 逐项校验。
