# Tracker Video MCP

一个面向 Open Source Physics Tracker 的本地 MCP 服务：让具备视觉能力的 AI 查看视频帧、按物理含义选择点位，再用光流或图像模板延续跟踪，复核结果并分析运动数据。

MCP 服务在本机读取完整视频和工程，也不会改写 Tracker 工程；轨迹可以另存 CSV。预览帧会作为图像结果交给 MCP 客户端，客户端是否把预览发送到远端模型取决于该客户端的设置。只有在模型客户端本身支持图像内容和 MCP 工具时，AI 才能直接看预览图并挑选语义点位。

## Motion Lab 0.4 使用流程

打开 Start-Tracker.cmd，选择本机视频。已有 .trk 时先载入同一原视频，再导入标点。画面坐标按原视频像素保存。可用左右键换帧、Ctrl+Z 撤销。勾选「标点后前进」并设为 3 或 5 帧，标出首帧、中间若干帧及末帧，选择增强追踪。每条轨迹都要在所选起始帧标点。切换疑点并补点后重新追踪。单点起追容易锁住背景。圆周运动需有至少 5 个方向一致的标点，跨越半圈以上，相邻点转角应小于半圈。

选择尺度线两端并输入已知长度，另选原点后保存标定。若镜头倾斜，用运动平面内已知宽高的矩形依次选左上、右上、右下、左下。镜头畸变需要相同分辨率、不同倾角的棋盘格照片，通过 MCP 标定后导入相机 JSON。时间按帧号和标称帧率换算。

计算当前轨迹后，滚轮缩放、拖动平移、点击数据点跳帧，可切换速度、加速度和残差。标点与标定存于当前浏览器和端口，重新选同一视频恢复。备份文件可跨浏览器导入。导出 .trk 请放在原视频旁，适合固定标定。多帧标定、透视和镜头校正的物理坐标使用 CSV。分析排除 review 和 lost，光流中有坐标的 review 点仍可写入 .trk，导出前请复核。

公开数据复测采用每 5 个工程标点及末点作为输入。在 1,356 个留出点中，增强追踪 985 个偏差不超过 5 px，2 个超过 20 px，326 个未定位或待复核。原光流对应 842、207、224 个。对本机落球的 14 个留出点，增强追踪输出 12 个，其中 8 个偏差不超过 5 px，光流输出 10 个，其中 0 个满足该标准。参考值来自工程标点，误差包含标注差异。

## 能做什么

- 读取 .trk 工程及 .trz 压缩工程；列出包内标签，读取 PointMass 的视频像素标记、片段帧序列和标定信息。固定标定完整时可选算出 Tracker 世界坐标；动态或缺失标定会明确返回不可用。
- 读取 Tracker 文本/CSV/TSV 导出，处理 UTF-8、UTF-16、GB18030、Tab、逗号、分号、空白分隔及小数逗号。
- 分析位置、位移、速度、速率和加速度；拟合 1–3 次多项式，并提供残差、RMSE、R² 及条件允许时的系数标准误。
- 读取本地视频元数据并向视觉模型展示关键帧；用 Shi–Tomasi 列出纹理角点候选。
- 跟踪最多 24 个点的 Lucas–Kanade 光流，或最多 12 个矩形区域的模板匹配；接受中途校正锚点，标记低质量、丢失和遮挡风险。
- 将带点位标记的帧图返给模型复核，完整轨迹另存 CSV。
- 用本机交互网页逐帧标点/拖动修正、多物体命名、光流追踪、质量原因复核、逐帧标定和误差传播；CSV 由浏览器直接下载。

## AI 辅助标点的典型步骤

1. 调用 inspect_video 查看帧数和分辨率；用 preview_video_frames 请求早、中、晚几帧。
2. 告诉模型要追踪的物体及物理点，例如“跟踪小球中心”。视觉模型在图上选择锚点，并根据工具返回的缩放信息换算成原视频像素坐标。
3. 用一个短片段调用 track_video_points。点锚示例：

       [{"track":"ball","frame":0,"x_px":412.5,"y_px":180.0},
        {"track":"ball","frame":30,"x_px":501.0,"y_px":360.0}]

   对有明显纹理的物体，也可以选择一个矩形区域调用 track_video_regions，并提供 width_px、height_px。
4. 检查 review、lost 及遮挡、运动模糊、外观变化和镜头切换；按需加锚点后复跑。用 review_video_track_frames 查看叠加轨迹的样本帧。
5. 保存完整 CSV，再读取表格做拟合或速度/加速度分析。物理量要先确认 Tracker 标定、单位、坐标方向及视频时间轴。

AI 可以理解“球心”之类语义，传统光流/模板匹配只延续局部图像纹理，不能保证一直跟住同一个物体。角点候选也不是物体识别结果。每次测量应复核轨迹，尤其是 review、lost 和间隔较长的插帧段。MCP 的 tracker_video_point_workflow prompt 可提示模型按这个过程执行。

## 工具

| 工具 | 用途 |
|---|---|
| list_tracker_roots | 查看允许的实验目录 |
| list_tracker_files | 分页查找视频、工程、图像和数据 |
| track_video_rotor | 圆心和双臂联合定位，支持同一转杆多点跟踪 |
| track_video_adaptive | 增强追踪、逐轨质量统计及复核帧 |
| analyze_tracker_csv | 按轨迹拟合，支持标定、平面矫正和不确定度 |
| calibrate_tracker_camera | 由至少三张不同角度的棋盘格照片估计相机参数 |
| export_tracker_trk | 将轨迹 CSV 另存为引用原视频的 .trk 工程 |
| list_tracker_project_tabs | 列出 .trz 中可选的 .trk 标签 |
| inspect_tracker_project | 查看 Tracker 项目、视频引用、标定及轨迹清单 |
| read_tracker_project_points | 读取像素标点，可选固定标定的世界坐标 |
| read_tracker_table | 分页读取测量表 |
| analyze_tracker_motion | 计算位移、速度、速率和加速度 |
| fit_tracker_motion | 拟合位置多项式并检查残差 |
| inspect_video | 查看本地视频属性 |
| preview_video_frames | 把 1–6 帧图像交给视觉模型 |
| suggest_video_points | 显示纹理角点候选（不是语义检测） |
| track_video_points | 多点光流跟踪、锚点校正和 CSV 导出 |
| track_video_regions | 矩形模板跟踪、锚点校正和 CSV 导出 |
| review_video_track_frames | 将 CSV 轨迹叠在指定视频帧上复核 |
| create_tracker_calibration_keyframe | 创建单帧原点、轴向和已知尺度标定 |
| analyze_tracker_uncertainty | 对标点、标定和 FPS 误差做蒙特卡洛传播 |
| open_tracker_review_app | 启动仅监听本机的交互式复核网页 |

所有路径都必须落在 TRACKER_MCP_ALLOWED_ROOTS 允许的目录。写出的 CSV 必须放在允许目录中，且不会覆盖现有文件。

## Windows 安装与 Codex 连接

### 打开交互界面

安装完成后，双击本目录的 **Start-Tracker.cmd** 启动本机服务并打开浏览器。脚本先查找本目录的 `.venv`，再查找仓库根目录的 `.venv`。可设置 `TRACKER_ENHANCED_PYTHON` 或传入优先级更高的 `-PythonExecutable` 指定解释器。

默认地址是 http://127.0.0.1:8765/ 。点击「载入视频」选择视频，拖动时间轴找到目标，填写「轨迹名称」并在画面上点击，然后点击「开始追踪」。可用相同轨迹名称在后续帧补点校正，结果通过「CSV」下载。右侧可以设置原点、尺度线以及不确定度参数。

也可从终端运行 `python -m tracker_mcp.webapp --port 8765`，按 Ctrl+C 关闭服务。

需要 Python 3.10+、Codex CLI 和网络连接以安装依赖。项目固定使用 MCP SDK 1.x 以兼容当前实现，并支持 Python 3.10。打开 PowerShell，进入本项目目录并先仅安装服务：

    .\setup.ps1

若要把依赖放在其他位置，可以指定虚拟环境目录和用于创建它的 Python。下例中的路径请换成实际安装位置。

    .\setup.ps1 -EnvironmentPath 'D:/tracker-env/.venv' -PythonExecutable 'C:/path/to/python.exe'
    .\Start-Tracker.ps1 -PythonExecutable 'D:/tracker-env/.venv/Scripts/pythonw.exe'

要注册进 Codex，明确传入装有视频和 Tracker 工程的现有文件夹：

    .\setup.ps1 -Register -EnvironmentPath 'D:/tracker-env/.venv' -AllowedFolder 'C:/Videos','D:/PhysicsLab'

请只选择需要分析的目录。注册后重启或刷新 Codex，使新 MCP 服务载入。examples/codex_mcp_config.toml 提供手动配置样例。启动时若没有配置 TRACKER_MCP_ALLOWED_ROOTS，服务会拒绝文件访问。

卸载 Codex 配置：

    codex mcp remove tracker-video

默认环境位于本目录的 `.venv`。移除 MCP 注册后，可删除本项目专用的虚拟环境。

## 限制与注意事项

- 通用追踪最多 5,001 帧，双臂转杆最多 20,000 帧；光流最多 24 个点，模板匹配最多 12 个区域；一次预览或复核最多 6 帧。
- 增强追踪的 MCP 响应最多返回 100 行，光流和区域追踪最多返回 3,000 行，完整结果可写 CSV。表格和每个 Tracker XML 标签最大 32 MiB。
- 交互网页仅绑定 loopback；上传视频保存在系统临时目录。光流对全帧平均亮度差较大的帧标为疑似场景切换，并暂停自动续跟，需添加人工锚点恢复。
- 不确定度分析最多 20,000 个样本、5,000 次模拟；其区间只反映输入的随机误差假设，不涵盖系统误差。
- 世界坐标只在工程声明原点、角度和比例尺固定且标定有效时计算。缺少标定或存在动态标定时返回 null，不猜测单位或变换。
- 时间使用帧号除以文件标称 FPS。可变帧率视频需使用准确时间戳另行校准。
- 数值微分会放大点位噪声；拟合不涵盖标定和测量误差。高 R² 不等于物理模型正确。

## 项目结构

- src/tracker_mcp/：MCP 服务、Tracker 项目解析、视频跟踪、表格和运动分析。
- tests/：格式、安全边界、合成运动视频与复核测试。
- examples/：Codex MCP 配置和示例测量表。
- setup.ps1：Windows 安装及可选 Codex 注册。
- LICENSE：MIT License。

运行测试：

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
