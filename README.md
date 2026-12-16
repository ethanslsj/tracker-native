# Tracker 6.3.5 原生增强版

基于 [Open Source Physics Tracker 6.3.5](https://github.com/OpenSourcePhysics/tracker/tree/version_6.3.5)，在 Java 原生桌面中增加智能追踪、精确校准、兼容视频导入、实验恢复和 MCP 接入。适合视频测量、课堂实验和 AI 辅助运动分析。仓库同时提供独立 Python MCP 服务和浏览器复核界面 Tracker Motion Lab。

## 下载与第一次实验

[下载 Windows x64 在线安装包](https://github.com/ethanslsj/tracker-native/releases/latest/download/Tracker-Enhanced-Windows-x64-Bootstrap.zip) · [发布页与 SHA-256](https://github.com/ethanslsj/tracker-native/releases/latest) · [MCP 接入指南](#mcp-接入指南) · [追踪测试明细](docs/benchmark.csv)

1. 将 `Tracker-Enhanced-Windows-x64-Bootstrap.zip` 解压到可写目录，双击 `Start-Tracker.cmd`。首次启动会联网校验并安装依赖，若提示安装官方 Tracker 6.3.5，请按向导完成安装并关闭官方窗口。准备完成后按任意键继续，以后双击同一文件即可启动。[Windows 安装说明](https://github.com/ethanslsj/tracker-native/blob/main/package/DISTRIBUTION.md)
2. 点 **打开**，选 `demo/synthetic-motion.trk`。可看到一个 40 帧、40 fps 的合成抛体实验，内含每米 250 像素的标定。点 **图表与数据** 查看 x–t、y–t 曲线和数值，单击轴名称切换变量。
3. 选中“小球”，点 **智能追踪**，用“仅用起始点”跑一遍。试验已有 40 个标记，默认保护旧点，可查看预览。勾选“允许更新旧点”后重新追踪才可替换。单击某行，右侧放大图的青色十字显示新位置。
4. 换成自己的视频，按需先用 **增强工具** 里的兼容导入或镜头校正，再定标、设置坐标轴和新建质点。悬停按钮可查看适用条件和操作结果。使用 **增强工具 → 展开原生工具栏** 可找回完整原生控件。小窗口时常用操作也可从增强工具或上方菜单进入。

![Tracker 原生主窗口，合成抛体视频与时间曲线、数据表联动](docs/desktop.png)

## 解决哪些问题

| 实验中的问题 | 对应功能 | 使用结果 |
| --- | --- | --- |
| 逐帧打点耗时，快速运动容易跟丢 | 人工锚点、智能追踪、疑点复核 | 预览质量后将可信点导入原生质点，新增点可一次撤销 |
| 转杆旋转时局部模板跑向背景 | 双臂转杆模式 | 根据圆心和两侧杆身共同估计位置、方向和尺度，遮挡时标出缺失帧 |
| 广角畸变或机位斜拍 | 棋盘格镜头校正、矩形四角透视校正 | 生成独立校正视频后重新定标 |
| 比例尺端点太小，校准难以重复 | 双端点放大、像素微调、边缘吸附 | 校准写入原生坐标系，并估计比例不确定度 |
| 部分视频无法直接导入 | ffmpeg 兼容导入 | 生成本机 H.264 代理，最长边不超过 1920 像素 |
| 打点和绘图需要重复菜单操作 | 快捷工具栏、单击打点、自动进帧、绘图手势 | 直接建质点、切换坐标轴、缩放和平移曲线 |
| 实验过程中忘记保存 | 自动恢复和手动快照 | 每分钟检查修改，保留最近 20 组快照，通过新标签恢复 |
| AI 难以知道当前实验和未保存数据 | MCP 实时状态与质点读取 | 读取标签页、标定后坐标和未保存标记，选轨并跳到疑点帧 |
| 追踪结果难以形成可检查的分析链 | MCP 预览、复核、标定、拟合、误差传播和导出 | 保存完整 CSV，报告质量状态与分析假设，生成新的 `.trk` 工程 |

```mermaid
flowchart LR
    A[本机视频与 Tracker 工程] --> B[原生增强版 Tracker]
    B --> C[打点 · 校准 · 智能追踪]
    C --> D[原生质点与实验工程]
    E[支持 MCP 的 Agent] <-->|stdio| F[Python MCP 服务]
    F <-->|当前窗口状态与质点| B
    F -->|授权目录内的文件| A
    F --> G[关键帧 · 复核图 · CSV · 分析结果]
    G --> E
    F --> H[本机 Motion Lab 复核网页]
```

## 从源码构建 Windows 版

已通过在线安装包完成安装的用户可直接阅读[原生窗口使用](#原生窗口使用)。

以下命令从本 README 所在的仓库根目录执行。先在 PowerShell 中进入该目录。

### 准备依赖

| 依赖 | 用途与要求 |
| --- | --- |
| 官方 Windows Tracker 6.3.5 | 提供原版 `tracker.jar`、视频库和运行时，默认目录为 `C:/Program Files/Tracker`。构建会核对原版 jar 的 SHA-256 |
| JDK 21 | 编译 Java 增强类，通过 `JAVA_HOME` 或 `-JdkHome` 指定 |
| Python 3.10 或更新版本 | 安装 MCP 后端与 OpenCV 视频依赖 |
| 网络连接 | 首次安装 Python 依赖和下载 FlatLaf 3.6.2 时使用 |
| ffmpeg 与 ffprobe | “兼容导入视频”需要，两个程序均须可从 PATH 找到 |
| 支持 MCP 的客户端 | 使用 AI 工具时需要，自动注册脚本面向 Codex CLI，其他客户端可使用下方 stdio 配置 |

### 构建并安装后端

将示例 JDK 路径替换为本机安装目录。`setup.ps1` 默认在 `backend/.venv` 创建独立环境，安装包含视频功能的后端。Python 包为 `tracker-video-mcp`，当前版本 0.4.0，使用 MCP SDK 1.x。

```powershell
powershell -ExecutionPolicy Bypass -File ./Build.ps1 -JdkHome 'C:/path/to/jdk-21'
powershell -ExecutionPolicy Bypass -File ./backend/setup.ps1
```

Tracker 安装在其他位置时，构建和启动均传入同一个 `-TrackerHome`。构建产物位于 `build/tracker-enhancements.jar`，启动脚本通过类路径加载增强类。

```powershell
powershell -ExecutionPolicy Bypass -File ./Build.ps1 -JdkHome 'C:/path/to/jdk-21' -TrackerHome 'D:/Apps/Tracker'
powershell -ExecutionPolicy Bypass -File ./Start-Tracker-Native.ps1 -TrackerHome 'D:/Apps/Tracker'
```

### 启动原生增强版

使用默认安装位置时执行下方命令。打开后应看到“Tracker 6.3.5 · 增强版”窗口和顶部增强工具栏。

```powershell
powershell -ExecutionPolicy Bypass -File ./Start-Tracker-Native.ps1
```

| 启动参数 | 用途 |
| --- | --- |
| `-Project 'D:/PhysicsLab/experiment.trk'` | 启动时打开已有工程 |
| `-Python 'D:/tracker-env/.venv/Scripts/python.exe'` | 为原生智能追踪指定已安装后端的 Python，也可设置 `TRACKER_ENHANCED_PYTHON` |
| `-Classic` | 使用官方外观 |
| `-Console` | 在终端运行 Java，便于查看启动错误 |

源码版默认依次查找 `backend/.venv` 和仓库根目录的 `.venv`。命令行指定的解释器优先，其次是环境变量 `TRACKER_ENHANCED_PYTHON`。原生启动脚本还支持系统 PATH 中的 `python`。若使用自定义环境，MCP 客户端也应指向该环境的 `python.exe`。

```powershell
./backend/setup.ps1 -EnvironmentPath 'D:/tracker-env/.venv' -PythonExecutable 'C:/path/to/python.exe'
./Start-Tracker-Native.ps1 -Python 'D:/tracker-env/.venv/Scripts/python.exe'
```

如果 PowerShell 提示脚本执行被禁用，可在当前终端执行 `Set-ExecutionPolicy -Scope Process Bypass` 后再直接调用脚本。

## 原生窗口使用

### 打点与智能追踪

1. 打开本地视频，点击“新建质点”，选中需要追踪的质点。
2. 勾选“单击打点”和需要的“自动进帧”，在所选起始帧标记物理点，例如小球中心。已有点可拖动修正。
3. 在中间帧和末帧为同一质点补充锚点。快速运动可每 3–5 帧标一次，覆盖转向、遮挡和外观变化处。
4. 点击“智能追踪”，选择“全部已有标记”让中间修正点参与计算，点击“开始追踪”。用“下一处疑点”检查遮挡和重捕获位置，再点“导入可信点”。整批修改可用 Ctrl+Z 撤销。

每条轨迹需要起始帧锚点。单点起追可能锁住背景，增加覆盖完整过程的锚点有助于发现漂移。圆周运动的辅助估计需要至少 5 个方向一致的锚点，覆盖半圈以上，相邻锚点转角小于半圈。原生智能追踪需要本地视频，运行前关闭视频滤镜，使锚点对应处理视频的像素位置。

![增强追踪的计算设置、逐帧状态和局部放大图](docs/tracking.png)

| 操作 | 适用情况 |
| --- | --- |
| 通用 · 旋转模板与光流 | 灰度旋转模板、局部多角点双向光流与相似变换核对运动。单点起追时还会检查高色差的小标记。背景纹理相似、物体太小或朝向突变时，补充人工锚点 |
| 仅用起始点 | 旧追踪已有误标时，从一个可靠点重算。默认只填空缺，勾选“允许更新旧点”才会更新可信帧上的旧点，确认框显示更新数量 |
| 全部已有标记 | 已确认旧点正确时，用前后锚点约束候选位置。遮挡后重新出现的第一帧建议手动补点 |
| 从当前帧开始 | 在主窗口跳到新的起点并补点，点击此按钮载入帧号。调整结束帧能限制处理区间 |
| 模板边长与搜索半径 | 边长用奇数像素，覆盖目标的可辨纹理。半径过小容易遗漏快速运动，过大会引入相似背景。双臂转杆模式自动确定范围 |

### 韦氏摆和双臂转杆

1. 适用于浅背景上的深色圆心和两根近似对称的共线杆。首帧在圆心附近选一个随杆一起转动的接合点。选中对应质点，点 **智能追踪 → 双臂转杆 · 韦氏摆**。
2. 如果之前只追了几帧且位置已偏离，选择 **仅用起始点**，按需要勾选 **允许更新旧点**。确认起止帧后开始。程序从深色区域估计圆心，用两臂共同支持的轴向和投影长度计算平移、旋转和尺度变化。
3. 检查转向、快速旋转和视频末段。两臂对称时，遮挡后端点身份可能互换，程序将暂停定位。等转杆清晰后在同一物理点补标，选择“从当前帧开始”继续。强透视、目标离开运动平面或明显弯曲时，请按画面复核。

### 公开实验复测

在 24 个 Open Source Physics 公开工程的 38 条轨迹上分别测试。每 5 个原工程标记取 1 点并补末点作输入，剩余标记作对照。误差为源视频中的欧氏距离。标点间隔可能跨越多个视频帧，人工标记本身也可能有误差。下表的光流来自本仓库 Lucas–Kanade 工具。逐轨结果含原工程链接和 SHA-256。[逐轨 CSV](docs/benchmark.csv)

| 输入与算法 | 留出点 | 偏差 ≤ 5 px | 偏差 > 20 px | 未定位或待复核 |
| --- | ---: | ---: | ---: | ---: |
| 每 5 点及末点 · 通用增强 | 1,483 | 1,104 | 2 | 327 |
| 每 5 点及末点 · 光流 | 1,483 | 930 | 211 | 246 |
| 仅首点 · 通用增强 | 1,873 | 180 | 29 | 1,621 |
| 仅首点 · 光流 | 1,873 | 220 | 374 | 1,193 |

仅首点在这组复杂视频上漏点较多。建议先试短片段，检查预览，再决定是否补锚点。双臂转杆使用单独的几何模型，上表统计通用算法。

### 校准、绘图与恢复

- 点击“精确校准”，选择已知长度的两端点，通过放大、像素微调和边缘吸附调整，确认后写入原生坐标系。
- 在“增强工具 → 镜头与透视校正”中，按左上、右上、右下、左下点击同一运动平面的矩形，输入相同单位下的宽、高，右键退一点。镜头畸变可单独或同时校正，选择至少 3 张相同机位参数、分辨率一致、棋盘倾角不同的照片，填写每列与每行的内角点数。输出为独立无声 H.264 视频，四角模式裁出矩形区域。在新视频上重新定标、打点。
- 点击“图表与数据”，滚轮围绕光标缩放。按 Shift 只缩放横轴，按 Ctrl 只缩放纵轴。中键或 Alt+左键拖动平移，中键双击还原。图表右上角“绘图”可输入坐标范围。
- 从“增强工具…”进入“兼容导入视频…”。测量坐标对应代理像素，工程引用代理时需要保留该媒体文件。
- 从“增强工具…”保存恢复快照或“恢复实验…”。自动恢复每分钟检查未保存修改，保留最近 20 组快照。恢复打开新标签，媒体仍需可访问。
- 从“增强工具…”打开“MCP Agent 连接…”，查看状态和最近调用，并切换“允许本机助手连接 Tracker（所有窗口）”。开关会持久保存。

## MCP 接入指南

MCP 服务使用 **stdio**，由客户端启动 `python -m tracker_mcp.server`。安装后也提供 `tracker-mcp` 可执行入口。服务名在客户端可自定，本文使用 `tracker-video`。

实时工具通过当前 Windows 用户的本机连接读取原生窗口，文件工具访问配置允许的实验目录。读取工程、视频和表格可独立运行 Python 后端，实时工具需要打开原生增强版。

### 在原生窗口生成本机配置

1. 启动增强版并点击 **MCP 连接**。窗口较窄时从 **增强工具 → MCP Agent 连接** 进入。点 **选择实验文件夹**，选择放有视频的目录，子目录也在范围内。初次验证可直接选软件包内的 `demo`。
2. 选择 **Codex · TOML** 或 **Claude Desktop · JSON**，点击 **复制配置**。在线安装后会填入 `runtime/python/python.exe` 的绝对路径。整体移动软件后重新生成配置。
3. Codex 打开 `%USERPROFILE%/.codex/config.toml`，追加生成的服务段。Claude Desktop 在“设置 → 开发者 → 编辑配置”打开 `claude_desktop_config.json`，Windows 常见路径是 `%APPDATA%/Claude/claude_desktop_config.json`。合并到现有 `mcpServers` 中，同名服务更新原条目。保留其他服务和客户端设置。
4. 完全退出并重启客户端，检查工具列表中的 `tracker-video`。打开示例工程后，把以下话发给助手。

> 调用 list_tracker_roots 和 list_tracker_files，确认可以看到 synthetic-motion.trk。用 get_tracker_live_state 读取当前实验名、帧号和轨迹。选择“小球”，读取前 5 个标点，跳到第 24 帧，告诉我它的时间和标定后的位置。

示例的第 24 帧应为 **0.600 s，x 约 1.530 m，y 约 1.114 m**。如果可以列文件却无法读实时状态，检查面板中的连接开关和最近调用。多窗口时先激活目标窗口。

![MCP 面板可选实验目录和配置格式，查看连接状态和最近调用](docs/agent.png)

### 从源码自动注册到 Codex

先确认 `codex` 命令可用，准备一个或多个已经存在的实验目录。替换下面的示例路径后，在仓库根目录执行。

```powershell
./backend/setup.ps1 -Register -AllowedFolder 'C:/Videos','D:/PhysicsLab'
codex mcp list
```

注册使用本次安装环境的 `python.exe`，同时设置 `TRACKER_MCP_ALLOWED_ROOTS`。自定义环境可用下方命令。

```powershell
./backend/setup.ps1 -Register -EnvironmentPath 'D:/tracker-env/.venv' -PythonExecutable 'C:/path/to/python.exe' -AllowedFolder 'D:/PhysicsLab'
```

注册完成后重启或刷新 Codex。已有同名配置导致注册失败时，可先备份原配置，再执行 `codex mcp remove tracker-video` 并重新注册。

### 手动配置 Codex

把以下条目加入 Codex 的 MCP 配置，通常为 `%USERPROFILE%/.codex/config.toml`，将 `command` 替换为虚拟环境中 Python 的绝对路径。Windows 下多个允许目录用分号分隔。

```toml
[mcp_servers.tracker-video]
command = 'C:/path/to/tracker/backend/.venv/Scripts/python.exe'
args = ['-m', 'tracker_mcp.server']
env = { TRACKER_MCP_ALLOWED_ROOTS = 'C:/Videos;D:/PhysicsLab' }
```

仓库另附配置样例，配置变更后刷新客户端连接。[配置样例](backend/examples/codex_mcp_config.toml)

### 其他 MCP 客户端

添加本地 stdio 服务，填写 Python 绝对路径、两个启动参数和环境变量。下面是常见的 `mcpServers` JSON 结构，具体放置位置以客户端为准。

```json
{
  "mcpServers": {
    "tracker-video": {
      "command": "C:/path/to/tracker/backend/.venv/Scripts/python.exe",
      "args": ["-m", "tracker_mcp.server"],
      "env": { "TRACKER_MCP_ALLOWED_ROOTS": "C:/Videos;D:/PhysicsLab" }
    }
  }
}
```

### 验证安装与连接

1. 在终端确认安装环境能导入依赖，自定义环境应替换 Python 路径。

   ```powershell
   & './backend/.venv/Scripts/python.exe' -c 'import tracker_mcp.server, cv2; print("Tracker MCP imports OK")'
   ```

2. 在 MCP 客户端调用 `list_tracker_roots` 核对目录。再用返回的一个绝对路径调用 `list_tracker_files`，确认能找到视频或工程。
3. 用真实视频调用 `inspect_video`，检查 `fps`、`frame_count`、`width_px`、`height_px`。视觉客户端再用 `preview_video_frames` 请求一帧，确认能显示图像。
4. 启动原生增强版并打开工程，在“增强工具…” → “MCP Agent 连接…”启用连接。调用 `get_tracker_live_state`，应返回当前帧、片段范围与轨迹列表。
5. 用返回的 `tab_id` 和 `has_positions=true` 的 `track_id` 调用 `read_tracker_live_track`。有标点的片段应返回像素坐标、世界坐标和秒单位时间。再用 `seek_tracker_live_frame` 跳到有效片段帧，在原生窗口确认。

手动在终端运行 `python -m tracker_mcp.server` 时，进程会等待客户端的 MCP 握手和请求。实际连接验证应在 MCP 客户端中完成。

### 访问范围与数据流

- `TRACKER_MCP_ALLOWED_ROOTS` 指定可读取的实验目录和可创建输出的目录。Windows 用分号连接多个路径，目录须已存在。缺少变量时文件工具拒绝访问。
- CSV 和 `.trk` 输出应使用允许目录内的新文件名，父文件夹须已存在。已有同名输出会报错。
- 本机窗口连接默认开启，可在连接面板关闭。多个窗口同时打开时使用最近激活的窗口。切换标签后，Agent 应重新读取状态和 ID。
- MCP 在本机处理视频，向客户端返回请求的预览图和数据。客户端如何将结果交给模型取决于客户端设置。观看预览并选择语义点位需要模型和客户端支持图像内容。

## MCP 工具与功能

当前服务提供 26 个工具和 1 个工作流 prompt。工具名以 `backend/src/tracker_mcp/server.py` 实际注册为准。

### 当前原生窗口

| 工具 | 参数与结果 |
| --- | --- |
| `get_tracker_live_state` | 无参数，读取当前标签、图像尺寸、帧号、秒时间、片段起止帧与步长、选中轨迹和用户轨迹。包含未保存状态 |
| `read_tracker_live_track` | `tab_id`、`track_id`、`start_step`、`limit`，分页读取 PointMass 的 `x_px/y_px`、`x_world/y_world`、`t_s` 和关键帧标记。每页扫描 1–500 个片段步序，缺失点省略，用 `next_step` 续读 |
| `seek_tracker_live_frame` | `tab_id`、`frame`，暂停播放并跳到当前片段内的帧，目标须符合 `start_frame + step * step_size` |
| `select_tracker_live_track` | `tab_id`、`track_id`，选中当前标签中的用户轨迹 |

### 文件、工程与表格

| 工具 | 功能与适用输入 |
| --- | --- |
| `list_tracker_roots` | 返回授权目录列表 |
| `list_tracker_files` | 给定 `path`，分页列出一层子目录、视频、图像、工程和测量表，使用 `next_offset` 续读 |
| `list_tracker_project_tabs` | 列出 `.trz` 包内 `.trk` 标签，为后续 `tab_member` 选择成员 |
| `inspect_tracker_project` | 读取 `.trk/.trz` 的视频引用、片段、标定和 PointMass 清单 |
| `read_tracker_project_points` | 使用 `track_index` 分页读取工程像素点，`world_coordinates=true` 可请求有效固定标定下的世界坐标 |
| `read_tracker_table` | 分页读取 `.txt/.csv/.tsv`，支持 UTF-8、UTF-16、GB18030，自动或指定分隔符，以及 `decimal_comma` |

### 视频与追踪

| 工具 | 功能与参数重点 |
| --- | --- |
| `inspect_video` | 读取分辨率、标称 FPS、帧数和时长 |
| `preview_video_frames` | 输入 `path` 与 `frame_indices`，返回 1–6 张图及源图/预览尺寸和 `preview_to_source` 缩放系数 |
| `suggest_video_points` | 在指定帧标注 Shi–Tomasi 纹理角点，辅助选择可追踪纹理 |
| `track_video_adaptive` | 增强追踪，直接接收 `anchors` 数组，支持中途锚点与遮挡后重捕获，返回逐轨质量统计、疑点帧和最多 100 行。用 `output_csv` 保存完整序列 |
| `track_video_rotor` | 同一根转杆上的多点追踪，使用源像素 `hub=[x,y]` 指定圆心附近位置。每个点都要给起始帧锚点，遮挡后重新标记所有待恢复点。最多 20,000 帧，可输出完整 CSV |
| `track_video_points` | Lucas–Kanade 多点光流，`anchors_json` 为 JSON 字符串，含往返误差、光流误差和质量原因，可保存完整 CSV |
| `track_video_regions` | 矩形模板匹配，`anchors_json` 中包含 `width_px/height_px`，可设置相似度阈值与模板更新率 |
| `review_video_track_frames` | 指定视频、CSV、轨迹名和 1–6 个帧号，返回叠加当前点与邻近点的复核图 |
| `open_tracker_review_app` | 启动仅监听 loopback 的 Motion Lab 并返回 URL，默认自动选择空闲端口 |

### 标定、分析与导出

| 工具 | 功能与参数重点 |
| --- | --- |
| `create_tracker_calibration_keyframe` | 输入帧号、原点、已知尺度两端点、长度和单位，生成原点/轴向/每单位像素数的单帧标定 |
| `calibrate_tracker_camera` | 从至少 3 张相同分辨率、不同倾角的棋盘格图像估计镜头参数，`columns/rows` 为内角点数 |
| `analyze_tracker_csv` | 对轨迹 CSV 的一个 `track_name` 分析，排除 `review/lost`，支持标定关键帧或平面矩形矫正，输出运动量、1–3 次拟合及不确定度。可用 start_frame、end_frame 选闭区间，用 summary_only=true 只取统计摘要 |
| `analyze_tracker_uncertainty` | 对传入的 `rows_json` 和 `calibration_json` 做蒙特卡洛传播，支持标点、原点、尺度、角度和 FPS 的误差假设 |
| `analyze_tracker_motion` | 指定表格的时间、x、可选 y 列，计算位移、速度、速率和加速度 |
| `fit_tracker_motion` | 对表格列作 1–3 次位置多项式拟合，给出系数、残差、RMSE、R² 和条件允许时的系数标准误 |
| `export_tracker_trk` | 从视频和轨迹 CSV 创建新的 `.trk`，引用原视频并保存原像素标记，可附固定标定 |

客户端支持 MCP prompts 时，可使用 `tracker_video_point_workflow(target, analysis_goal)` 获取定位视频、看帧、选点、追踪、复核、分析和导出的步骤指引。

## 典型 Agent 调用流程

### 读取正在操作的原生实验

可向 Agent 提出“读取当前 Tracker 中小球的未保存标点，找出可疑跳点，并跳到对应帧让我复核”。

1. 调用 `get_tracker_live_state()` 获取 `tab_id`、片段范围和轨迹列表，从 `type=PointMass`、`has_positions=true` 的条目中确定目标 `track_id`。
2. 调用 `read_tracker_live_track`，使用返回的 ID，设置 `start_step=0, limit=250`。重复使用 `next_step`，直到其为 `null`。
3. 结合 `t_s` 和当前长度单位检查位移、速度变化，记录可疑帧。`start_step` 是片段步序，`frame` 是源视频帧号，两者通过片段步长换算。
4. 调用 `select_tracker_live_track` 选中目标，再用 `seek_tracker_live_frame` 跳到可疑帧。目标帧须位于当前片段并符合步长。
5. 切换标签、关闭工程或重新打开窗口后，重新调用 `get_tracker_live_state` 取得有效 ID。

实时世界坐标来自当前 Tracker 坐标系，时间来自当前片段设置。对另存的表格做数值分析时，继续使用表格分析工具。

### 从视频测量并生成工程

可向视觉 Agent 提出“分析允许目录中 drop.mp4 的小球中心运动，先让我复核关键帧，再输出带误差假设的加速度拟合和新的 Tracker 工程”。

1. 调用 `list_tracker_roots` → `list_tracker_files` 找到视频，用 `inspect_video` 确认帧数。
2. 用 `preview_video_frames` 看起始、中间、末尾及遮挡处，选定始终一致的物理点。帧号从 0 开始，像素 x 向右、y 向下。
3. 预览中选点为 `(u,v)` 时，用返回的 `preview_to_source=[sx,sy]` 换算为源视频像素 `(u*sx,v*sy)`。
4. 先对短片段调用 `track_video_adaptive`。每条轨迹在 `start_frame` 必须有锚点，中途和末帧补充锚点。下方仅演示参数结构，帧号与坐标须替换为实际观察值，输出目录须已经存在且获授权。

   ```json
   {
     "path": "D:/PhysicsLab/drop.mp4",
     "anchors": [
       {"track": "ball", "frame": 0, "x_px": 412.5, "y_px": 180.0},
       {"track": "ball", "frame": 15, "x_px": 455.0, "y_px": 240.0},
       {"track": "ball", "frame": 30, "x_px": 501.0, "y_px": 360.0}
     ],
     "start_frame": 0,
     "end_frame": 30,
     "output_csv": "D:/PhysicsLab/drop-track-01.csv"
   }
   ```

5. 检查 `quality_counts`、逐轨 `review_frames`、原因统计和 `decode_failed_at_frame`。用 `review_video_track_frames` 与完整 CSV 叠加起中末帧和疑点，每次最多 6 帧。补充锚点后用新的输出文件名重跑。
6. 用 `create_tracker_calibration_keyframe` 输入已知长度和原点，组成 `calibration={unit, keyframes:[返回的关键帧]}`。传给 `analyze_tracker_csv`，指定 `track_name='ball'`、多项式次数和测量误差。
7. 镜头倾斜时，可用 `geometry={corners:[[x,y],...], width, height, unit}` 代替尺度标定。四角按左上、右上、右下、左下排序，矩形须在运动平面。镜头畸变可先用 `calibrate_tracker_camera`，把返回的 `camera` 放入 `geometry.camera`。
8. 用 `export_tracker_trk` 给出原视频、完整 CSV 和新的工程路径，固定标定可一同导出。在 Tracker 打开新工程，复核标记和标定。

使用光流或区域工具时，锚点参数名为 `anchors_json`，填写 JSON 数组的字符串。区域锚点还须提供 `width_px/height_px`，`x_px/y_px` 表示矩形左上角。

| 质量状态 | 含义与后续处理 |
| --- | --- |
| `anchor` | 人工或 AI 提供的点，应确认标在目标物理点上 |
| `tracked` | 达到当前算法阈值，仍需抽样复核目标身份和漂移 |
| `review` | 有歧义，需要看帧和补点 |
| `lost` | 未定位或无法继续，需要添加锚点或缩小追踪区间 |

`analyze_tracker_csv` 与不确定度分析默认排除 `review/lost`。`.trk` 导出会跳过丢失或无效坐标，但可能保留有坐标的 `review` 点，导出前需要完成复核。纹理角点、光流和模板匹配会受遮挡、模糊、反光、相似物体及场景切换影响。

### 用 MCP 追踪同一转杆上的多个点

向 `track_video_rotor` 传入以下结构。先预览源视频，替换路径、时间范围、圆心和每一个实际标志点的源像素。遇到遮挡时，在重新看清方向的第一帧为各点追加修正锚点。检查 `tracks` 中的疑点并用 `review_video_track_frames` 叠图复核。摆动速度、周期宜按实际运动分段分析，长序列可给 `analyze_tracker_csv` 传入 `summary_only=true`。

```json
{
  "path": "D:/PhysicsLab/rotor.mp4",
  "start_frame": 0, "end_frame": 899, "hub": [320, 240],
  "anchors": [
    {"track": "joint", "frame": 0, "x_px": 320, "y_px": 205},
    {"track": "nut", "frame": 0, "x_px": 320, "y_px": 300}
  ],
  "output_csv": "D:/PhysicsLab/rotor-01.csv"
}
```

## Motion Lab 浏览器复核

从仓库根目录运行下方命令，或双击 `backend/Start-Tracker.cmd`。启动器会复用正在运行的服务，默认查找 `backend/.venv`，其次查找根目录的 `.venv`。使用其他环境时可传 `-PythonExecutable` 或设置 `TRACKER_ENHANCED_PYTHON`。

```powershell
./backend/Start-Tracker.ps1
```

默认地址为 `http://127.0.0.1:8765/`，可用 `-Port 8766` 换端口，`-NoBrowser` 只启动服务。也可在终端运行下方命令，按 Ctrl+C 关闭。

```powershell
& './backend/.venv/Scripts/python.exe' -m tracker_mcp.webapp --port 8765
```

1. 载入本机视频。已有 `.trk` 标点时，先载入同一原视频，再导入工程标点。
2. 输入轨迹名称，在起始、中间、末尾帧打点。左右键换帧，Ctrl+Z 撤销，可设置标点后前进 3 或 5 帧。
3. 增强追踪后查看疑点，拖动或补点后重新计算。多个物体使用不同轨迹名称。
4. 选择尺度线两端、输入已知长度并设置原点。支持多帧标定、运动平面矩形矫正和导入相机 JSON。
5. 计算后切换速度、加速度和残差，滚轮缩放、拖动平移、点击数据点跳帧。导出 CSV、备份文件或固定标定的 `.trk`。

像素点对应载入的源视频。标点和标定保存在当前浏览器与端口，重新选择同一视频可恢复，备份文件可跨浏览器导入。网页上传媒体存于本机临时目录，关闭会话或过期后清理。多帧标定、透视和镜头校正后的物理坐标应使用分析结果与 CSV，`.trk` 导出使用固定标定和原始像素点。

## 常见问题

| 现象 | 检查与处理 |
| --- | --- |
| 构建提示原版 jar 不匹配 | 使用官方 Windows Tracker 6.3.5 的原始 `tracker.jar`，核对 `-TrackerHome` |
| 找不到 JDK 或编译器 | `-JdkHome` 指向含 `bin/javac.exe` 的 JDK 21 目录 |
| 缺少 `tracker_mcp` 或 `cv2` | 运行 `backend/setup.ps1`，确认 MCP 配置和原生 `-Python` 使用已安装后端的环境 |
| 注册后工具未出现 | 用 `codex mcp list` 检查条目，重启或刷新客户端，核对 Python 绝对路径 |
| `outside TRACKER_MCP_ALLOWED_ROOTS` | 把实际媒体与输出目录配置到允许目录，再重连 MCP。输出父目录须存在 |
| `Refusing to overwrite` | 给本次 CSV 或工程换新文件名 |
| 提示启动增强版或连接已关闭 | 打开增强版与标签页，在“MCP Agent 连接…”启用连接 |
| 提示标签页变化或轨迹 ID 无效 | 重新调用 `get_tracker_live_state`，使用本次返回的 ID |
| 请求跳帧不在片段内 | 检查 `start_frame/end_frame/step_size`，选择符合当前步长的帧 |
| 实时请求超时 | 等待窗口结束当前操作，重新读取状态再重试。单次请求期限约 5 秒 |
| 视频无法解码 | 核对本机文件和编码。原生窗口可用兼容导入，检查 PATH 中的 ffmpeg、ffprobe |
| Motion Lab 找不到 Python | 先运行 `backend/setup.ps1`，或用 `-PythonExecutable` 传入其他环境的 `pythonw.exe` 或 `python.exe` |
| 8765 端口启动失败 | 用 `-Port` 更换端口，或通过 `open_tracker_review_app` 自动选择端口 |

## 测量与功能边界

- 通用、光流和区域追踪每次覆盖最多 5,001 帧，双臂转杆最多 20,000 帧，`frame_step` 为 1–100。点追踪最多 24 条，区域追踪最多 12 条。一次预览或复核最多 6 帧。
- 增强追踪响应最多返回 100 行，光流和区域追踪最多返回 3,000 行。需要完整序列时指定 `output_csv`，后续分析读取该文件。
- 单个表格和每个 Tracker XML 标签最大 32 MiB。不确定度分析最多 20,000 个有效样本，蒙特卡洛模拟为 100–5,000 次。
- 文件工程的世界坐标转换需要有效固定标定，动态或缺失标定返回不可用。实时工具读取当前 Tracker 实际坐标系。
- 视频文件分析的时间按帧号除以标称 FPS。可变帧率视频需要准确时间戳另行校准。
- `analyze_tracker_csv` 未提供标定时使用像素，x 向右、y 向上。物理单位需要已知长度或运动平面的真实尺寸。
- 数值微分会放大点位噪声。不确定度区间反映输入的随机误差假设，系统误差需要另外评估。高 R² 需要结合残差和实验条件解释。
- `.trk` 导出引用源视频并使用固定标定，移动工程时应保持视频引用可解析。透视或镜头矫正后的物理坐标保留在分析结果中。

## 开发、检查与卸载

| 路径 | 内容 |
| --- | --- |
| `src/` | Java 原生窗口与增强功能 |
| `bridge/` | 原生智能追踪与 Python 后端之间的桥接 |
| `backend/src/tracker_mcp/` | MCP、视频追踪、项目解析、标定、分析和 Motion Lab |
| `backend/tests/`、`tests/` | Python 和原生增强功能检查 |
| `backend/examples/` | MCP 配置与测量表样例 |
| `Build.ps1`、`Start-Tracker-Native.ps1` | Windows 构建与原生启动 |

从仓库根目录运行后端测试，可替换为自定义环境的 Python。

```powershell
& './backend/.venv/Scripts/python.exe' -m unittest discover -s backend/tests -v
```

移除 Codex 中的 MCP 注册可运行 `codex mcp remove tracker-video`。依赖保存在安装时指定的虚拟环境，删除该环境可移除依赖。浏览器界面与后端模块的更多说明见后端文档。[后端 README](backend/README.md)

Tracker 原生改动采用 GPL-3.0，独立 Python 后端采用 MIT。FlatLaf 通过 Maven 下载并在构建时核对校验值。[原生许可证](LICENSE) · [后端许可证](backend/LICENSE)
