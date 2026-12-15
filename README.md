# Tracker 6.3.5 原生增强版

基于 [Open Source Physics Tracker 6.3.5](https://github.com/OpenSourcePhysics/tracker/tree/version_6.3.5)。原生 Java 桌面窗口和工程格式继续使用官方 Tracker。此仓库包含 Java 改动、Python MCP 后端和构建脚本。

## Windows 安装

安装官方 Tracker 6.3.5、JDK 21、Python 3.10 或更新版本。兼容视频导入另需 PATH 中的 ffmpeg 和 ffprobe。

```powershell
powershell -ExecutionPolicy Bypass -File ./Build.ps1 -JdkHome 'C:/path/to/jdk-21'
powershell -ExecutionPolicy Bypass -File ./backend/setup.ps1
powershell -ExecutionPolicy Bypass -File ./Start-Tracker-Native.ps1
```

可加 -Project 打开工程，-Python 复用已有 Python 环境，-Classic 使用官方外观。构建会校验原版 jar，启动时叠加增强类。官方安装文件不被覆盖。

## 原生窗口

- 顶部可建质点、切换坐标轴和启用单击打点或自动进帧。
- 智能追踪在已标出起始帧的质点上运行。先预览，再导入可信结果，现有锚点保留，新增点可以一次撤销。需要本地视频，处理前请关闭视频滤镜。
- 精确校准支持放大取点、像素微调、边缘吸附和比例不确定度估计，写入原生坐标系。
- 绘图可用滚轮缩放，中键或 Alt+左键平移，在绘图菜单恢复和设置范围。
- 兼容导入会生成最长边不超过 1920 像素的 H.264 代理，坐标对应代理像素。代理保存在本机，工程依赖该代理时请保留它。
- 自动恢复每分钟检查未保存修改，保留最近 20 组快照。通过增强工具恢复为新标签。原始媒体仍需可访问。

## MCP

用安装后生成的 backend/.venv/Scripts/python.exe 启动模块 tracker_mcp.server，传输为 stdio。打开原生增强版，从增强工具查看连接状态与开关。本机连接默认开启，可持久关闭。先调用 get_tracker_live_state，再用返回的 tab_id 和 track_id 来读取质点、跳帧和选轨。已有文件分析工具的目录权限见 [后端文档](backend/README.md)。

Tracker 原生改动采用 GPL-3.0，独立 Python 后端沿用 [MIT](backend/LICENSE)。FlatLaf 通过 Maven 下载。
