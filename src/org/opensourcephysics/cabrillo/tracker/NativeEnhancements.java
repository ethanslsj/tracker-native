package org.opensourcephysics.cabrillo.tracker;

import com.formdev.flatlaf.FlatLightLaf;
import java.awt.*;
import java.util.Map;
import javax.swing.*;
import javax.swing.event.MenuEvent;
import javax.swing.event.MenuListener;
import org.opensourcephysics.display.OSPRuntime;

/** Desktop enhancements for the original Tracker window. */
final class NativeEnhancements {
    private static final String MENU_HINTS_INSTALLED = NativeEnhancements.class.getName() + ".menuHints";
    private static final String OPEN = "选择视频、图像或 Tracker 工程文件。若视频无法解码，可使用“增强工具 → 兼容导入视频”。";
    private static final String SAVE = "保存当前标签页的轨迹、坐标系和视频引用到 Tracker 工程。首次保存会选择文件位置，打包视频请使用原生菜单中的“项目”。";
    private static final String POINT = "新建并选中一个质点轨迹，再逐帧标记目标位置。勾选“单击打点”可直接单击未标记帧，已有标记可拖动修正。";
    private static final String PLOTS = "展开或收起图表与数据区。单击坐标轴名称可切换时间、位置、速度等变量，滚轮缩放，右上角“绘图”可直接输入坐标范围。";
    private static final String AXES = "显示或隐藏当前坐标轴。选中坐标轴后可调整原点和方向，坐标系锁定时请先在“坐标系”菜单解锁。";
    private static final String MARK = "只作用于当前选中的可编辑质点。开启后，未标记帧可直接单击目标打点，已有标记仍可拖动修正。关闭后使用 Tracker 原生的 Shift + 单击打点。";
    private static final String ADVANCE = "只作用于当前选中的可编辑质点。标记后跳到剪辑的下一个步长，步长由“片段设置”决定。关闭后可停留在当前帧继续检查。";
    private static final String PRECISION = "先打开视频或图像，在当前帧依次选择已知长度的两个端点。可局部放大、方向键微调或吸附边缘，输入长度与标准差后预览比例误差并应用。坐标系须解锁，可用 Ctrl+Z 撤销。";
    private static final String TRACKING = "先选择未锁定的质点并打开本地视频，关闭视频滤镜。标出起点，选择通用追踪或双臂转杆，按需启用人工修正锚点，后台运行后可逐行查看视频中的预览位置，再导入可用结果，可用 Tracker 撤销。";
    private static final String COMPATIBLE = "选择本地视频，后台生成 Tracker 可读取的 H.264 兼容副本并在新标签页打开。画面按需要缩放至最长边 1920 像素，校准与追踪使用导入后的画面像素。可取消转换或选择后台继续。";
    private static final String SNAPSHOT = "立即为当前窗口的全部实验标签页保存本地恢复快照，包括尚未保存的标记与视频引用。程序也会每分钟检查修改并自动保存快照。";
    private static final String RECOVER = "按时间选择本地恢复快照，再选择其中的实验恢复为标签页。快照包含视频引用，原视频需要仍可访问。恢复后请检查实验并保存。";
    private static final String AGENT = "选择实验目录并复制 Codex 或 JSON 配置，查看本机 MCP 连接状态和最近请求，可允许或关闭所有 Tracker 窗口的本机连接。助手可读取未保存的轨迹与片段信息，也可暂停播放、跳帧和选择轨迹，多个窗口使用最近激活的窗口。";
    private static final String CLIP = "设置视频片段的起始帧、结束帧、帧步长和时间间隔。自动进帧会遵循此处的帧步长，时间设置会影响速度和加速度。";
    private static final String RULER = "管理卷尺、量角器和圆拟合等测量工具。点击右侧箭头可新建或选择工具，左侧图标可显示或隐藏已有工具，尚无工具时会直接打开菜单。";
    private static final String CALIBRATION = "用已知长度或坐标建立像素与实际单位的对应。右侧箭头可新建校准棒、校准点或偏移原点，左侧可显示或隐藏已有校准工具。增强栏“精确校准”可放大调整两个端点。";
    private static final Map<String, String> ACTION_HINTS = Map.ofEntries(
            Map.entry("open", OPEN), Map.entry("save", SAVE), Map.entry("pointMass", POINT),
            Map.entry("axesVisible", AXES), Map.entry("saveAs", "为当前标签页选择新的工程文件位置并保存。"),
            Map.entry("saveZip", "将实验及关联资源打包为 Tracker 项目，便于一起移动或分享。"),
            Map.entry("saveTabsetAs", "保存当前窗口全部标签页的标签集合。"),
            Map.entry("openBrowser", "打开 Tracker 资料库浏览器，查找或打开示例与教学资源。"),
            Map.entry("import", "从已有 Tracker 工程导入轨迹或坐标等对象到当前实验。"),
            Map.entry("importData", "从外部数据文件建立数据轨迹。"),
            Map.entry("openVideo", "在当前实验中选择并打开视频。无法解码时可使用增强工具的兼容导入。"),
            Map.entry("closeVideo", "从当前实验移除视频。"),
            Map.entry("properties", "查看或编辑当前实验的文件信息和属性。"),
            Map.entry("tape", "新建卷尺，放置两个端点测量当前坐标系中的距离。"),
            Map.entry("protractor", "新建量角器，用顶点和两条边测量角度。"),
            Map.entry("circleFitter", "新建圆拟合工具，使用多个标记点拟合圆并测量圆心与半径。"));

    private static final String[][] MENU_HINTS = {
            {"TMenuBar.Menu.File", "打开、导入、保存或导出实验。保存当前标签页与打包项目可在子菜单中选择。"},
            {"TMenuBar.Menu.Edit", "撤销或重做修改，复制数据、设置单位和数字显示格式。"},
            {"TMenuBar.Menu.Video", "设置片段范围、视频可见性和滤镜，也可定位帧或更换视频。"},
            {"TMenuBar.Menu.Coords", "管理坐标系锁定、原点、方向、比例和参考系。校准会使用这些设置。"},
            {"TMenuBar.Menu.Tracks", "新建、选择和管理轨迹与测量工具。"},
            {"TMenuBar.Menu.Window", "显示轨迹控制、备注和数据工具，调整右侧或底部视图。"},
            {"TMenuBar.Menu.Help", "查看 Tracker 使用帮助、示例与版本信息。"},
            {"TMenuBar.MenuItem.CoordsLocked", "锁定后禁止改变坐标系。需要拖动坐标轴或应用精确校准时先解除锁定。"},
            {"TMenuBar.MenuItem.CoordsFixedOrigin", "勾选后所有帧共用固定原点，取消后可按帧调整原点。"},
            {"TMenuBar.MenuItem.CoordsFixedAngle", "勾选后所有帧共用固定坐标轴方向，取消后可按帧调整方向。"},
            {"TMenuBar.MenuItem.CoordsFixedScale", "勾选后校准比例作用于全部帧，取消后可按帧设置比例关键帧。"},
            {"TMenuBar.MenuItem.CoordsRefFrame", "选择默认坐标系或以指定轨迹为参考系。"},
            {"TMenuBar.MenuItem.VideoFilters", "管理视频画面滤镜。增强智能追踪读取原视频，运行前需关闭滤镜。"},
            {"TMenuBar.MenuItem.TrackControl", "显示或隐藏轨迹控制窗口，可新建、选择或管理轨迹。"},
            {"TMenuBar.MenuItem.NewTrack", "选择要新建的轨迹或测量工具类型。"},
            {"TMenuBar.Menu.MeasuringTools", RULER},
            {"PointMass.Name", POINT}, {"TapeMeasure.Name", "新建卷尺，放置两个端点测量距离。"},
            {"Protractor.Name", "新建量角器，用顶点和两条边测量角度。"},
            {"CircleFitter.Name", "新建圆拟合工具，用多个标记点测量圆心和半径。"},
            {"Stick.Name", "在图像中放置校准棒两端，输入已知长度建立实际长度比例。"},
            {"Calibration.Name", "标记已知实际坐标的校准点，以确定坐标系的位置、方向或比例。"},
            {"OffsetOrigin.Name", "用已知坐标的点调整坐标原点。"},
            {"TTrack.MenuItem.MarkByDefault", MARK}, {"TTrack.MenuItem.Autostep", ADVANCE},
            {"Popup.MenuItem.Units", "设置长度或质量单位，相关数据与图表使用这里的单位。"}
    };
    private NativeEnhancements() {}

    static void appearance(String original) {
        OSPRuntime.setLookAndFeel(true, original);
        if (Boolean.getBoolean("tracker.enhanced.classic")) return;
        UIManager.put("Component.arc", 8);
        UIManager.put("Button.arc", 8);
        UIManager.put("TabbedPane.showTabSeparators", true);
        FlatLightLaf.setup();
        UIManager.put("defaultFont", new Font("Microsoft YaHei UI", Font.PLAIN, 13));
        UIManager.put("Table.rowHeight", 26);
        UIManager.put("Table.selectionBackground", new Color(0xCDEFE9));
        UIManager.put("Table.selectionForeground", new Color(0x173A3B));
        UIManager.put("Table.alternateRowColor", new Color(0xF5F8FA));
        UIManager.put("TableHeader.background", new Color(0xEDF3F5));
        UIManager.put("Panel.background", new Color(0xF7F9FA));
        UIManager.put("ToolBar.background", Color.WHITE);
        UIManager.put("MenuBar.background", Color.WHITE);
        UIManager.put("ToolTip.background", new Color(0xF4FBFB));
        UIManager.put("SplitPane.dividerSize", 7);
        UIManager.put("TabbedPane.underlineColor", new Color(0x087D77));
        UIManager.put("TabbedPane.selectedBackground", Color.WHITE);
        UIManager.put("Component.accentColor", new Color(0x087D77));
    }

    static void install(TFrame frame) {
        frame.setTitle("Tracker 6.3.5 · 增强版");
        ToolTipManager.sharedInstance().setDismissDelay(30_000);
        ToolTipManager.sharedInstance().setInitialDelay(420);
        JPanel bar = new JPanel();
        bar.setLayout(new BoxLayout(bar, BoxLayout.X_AXIS));
        bar.setBackground(Color.WHITE);
        bar.setBorder(BorderFactory.createEmptyBorder(9, 14, 9, 14));
        JLabel brand = new JLabel("Tracker");
        brand.setFont(new Font("Segoe UI", Font.BOLD, 19));
        brand.setForeground(new Color(0x0A635F));
        brand.setBorder(BorderFactory.createEmptyBorder(0, 0, 0, 16));
        bar.add(brand);
        JButton open = button("打开", OPEN, () -> action(frame, "open"));
        JButton save = button("保存", SAVE, () -> action(frame, "save"));
        JButton axes = button("坐标轴", AXES, () -> action(frame, "axesVisible"));
        JButton precision = button("精确校准", PRECISION, () -> Precision.open(frame));
        JButton point = button("新建质点", POINT, () -> action(frame, "pointMass"));
        JButton plots = button("图表与数据", PLOTS, () -> togglePlots(frame));
        JButton tracking = button("智能追踪", TRACKING, () -> SmartTracking.open(frame));
        JButton agent = button("MCP 连接", AGENT, () -> AgentLink.open(frame));
        JCheckBox mark = new JCheckBox("单击打点");
        JCheckBox advance = new JCheckBox("自动进帧");
        mark.setOpaque(false);
        advance.setOpaque(false);
        JLabel status = new JLabel();
        status.setFont(status.getFont().deriveFont(12f));
        status.setBorder(BorderFactory.createEmptyBorder(0, 8, 0, 8));
        mark.addActionListener(e -> {
            PointMass mass = selectedMass(frame);
            if (mass != null) mass.setMarkByDefault(mark.isSelected());
            updateStatus(frame, status, mark, advance);
        });
        advance.addActionListener(e -> {
            PointMass mass = selectedMass(frame);
            if (mass != null) mass.setAutoAdvance(advance.isSelected());
            updateStatus(frame, status, mark, advance);
        });
        JPopupMenu tools = new JPopupMenu();
        add(tools, "兼容导入视频…", COMPATIBLE, () -> CompatibleVideo.open(frame));
        add(tools, "镜头与透视校正…", "固定相机拍摄时，可用不同倾角的棋盘格照片估计畸变，或标出平面矩形四角，另存校正视频。", () -> RectifyVideo.open(frame));
        add(tools, "精确校准…", PRECISION, () -> Precision.open(frame));
        add(tools, "显示或隐藏坐标轴", AXES, () -> action(frame, "axesVisible"));
        add(tools, "智能追踪…", TRACKING, () -> SmartTracking.open(frame));
        add(tools, "展开或收起图表与数据", PLOTS, () -> togglePlots(frame));
        add(tools, "绘图操作说明…", "滚轮缩放，按轴缩放或平移，在图表右上角设置范围或还原。",
                () -> JOptionPane.showMessageDialog(frame, PlotGestures.HINT, "绘图操作", JOptionPane.INFORMATION_MESSAGE));
        tools.addSeparator();
        add(tools, "保存恢复快照", SNAPSHOT, () -> Recovery.saveNow(frame));
        add(tools, "恢复实验…", RECOVER, () -> Recovery.open(frame));
        add(tools, "MCP Agent 连接…", AGENT, () -> AgentLink.open(frame));
        JCheckBoxMenuItem full = new JCheckBoxMenuItem("展开原生工具栏", Boolean.getBoolean("tracker.enhanced.classic"));
        describe(full, "原生工具栏", "展开完整的原生工具，包括片段设置、标尺、量角器、轨迹控制、缩放和原生自动追踪。");
        tools.add(full);
        JButton more = new JButton("增强工具…");
        describe(more, "增强工具菜单", "打开原生工具栏、兼容视频导入、镜头与透视校正、恢复快照和本机 MCP 连接。");
        more.addActionListener(e -> tools.show(more, 0, more.getHeight()));
        for (JButton control : new JButton[] {open, save, axes, precision, point, plots, agent, more, tracking}) {
            control.putClientProperty("FlatLaf.style", "arc: 10; borderWidth: 0; focusWidth: 1; background: #F0F4F7; foreground: #25374B; hoverBackground: #DFECEF; margin: 6,11,6,11");
        }
        tracking.putClientProperty("FlatLaf.style", "arc: 10; borderWidth: 0; focusWidth: 1; background: #00766F; foreground: #FFFFFF; hoverBackground: #005E58; margin: 6,15,6,15");
        for (JComponent item : new JComponent[] {open, save, precision, axes, point, mark, advance}) {
            bar.add(item);
            bar.add(Box.createHorizontalStrut(4));
        }
        bar.add(Box.createHorizontalGlue());
        status.setMinimumSize(new Dimension(104, 22));
        bar.add(status);
        bar.add(plots);
        bar.add(Box.createHorizontalStrut(5));
        bar.add(agent);
        bar.add(Box.createHorizontalStrut(5));
        bar.add(more);
        bar.add(Box.createHorizontalStrut(5));
        bar.add(tracking);
        bar.addComponentListener(new java.awt.event.ComponentAdapter() {
            @Override public void componentResized(java.awt.event.ComponentEvent event) {
                int width = bar.getWidth();
                status.setVisible(width >= 1200);
                brand.setVisible(width >= 1080);
                agent.setVisible(width >= 1000);
                plots.setVisible(width >= 915);
                axes.setVisible(width >= 825);
                precision.setVisible(width >= 750);
                mark.setVisible(width >= 645);
                advance.setVisible(width >= 645);
                save.setVisible(width >= 470);
            }
        });
        frame.getContentPane().add(bar, BorderLayout.NORTH);
        frame.tabbedPane.setTabPlacement(SwingConstants.TOP);
        Recovery.install(frame);
        AgentLink.install(frame);
        Runnable refresh = () -> {
            TrackerPanel panel = frame.getSelectedPanel();
            if (panel != null) {
                TToolBar nativeBar = panel.getToolBar(false);
                if (nativeBar != null) nativeBar.setVisible(full.isSelected());
                if (!Boolean.getBoolean("tracker.enhanced.classic")) panel.setBackground(new Color(0xE4EAF0));
                enhanceNativeControls(frame);
            }
        };
        full.addActionListener(e -> refresh.run());
        frame.tabbedPane.addChangeListener(e -> SwingUtilities.invokeLater(refresh));
        Timer sync = new Timer(250, e -> {
            updateStatus(frame, status, mark, advance);
            TrackerPanel panel = frame.getSelectedPanel();
            TToolBar nativeBar = panel == null ? null : panel.getToolBar(false);
            if (nativeBar != null && nativeBar.isVisible() != full.isSelected()) refresh.run();
        });
        updateStatus(frame, status, mark, advance);
        refresh.run();
        sync.start();
        frame.addWindowListener(new java.awt.event.WindowAdapter() {
            @Override public void windowClosed(java.awt.event.WindowEvent event) { sync.stop(); }
        });
    }

    private static void togglePlots(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        if (panel == null) return;
        if (frame.maximizedView != TView.VIEW_UNSET) frame.restoreViews(panel);
        boolean portrait = TFrame.isPortraitLayout();
        int outer = portrait ? TFrame.SPLIT_MAIN_BOTTOM : TFrame.SPLIT_MAIN_RIGHT;
        int inner = portrait ? TFrame.SPLIT_WORLD_PAGE : TFrame.SPLIT_PLOT_TABLE;
        if (frame.areViewsVisible(TFrame.DEFAULT_VIEWS, panel)) {
            frame.setDividerLocation(panel, outer, 1.0);
        } else {
            frame.setDividerLocation(panel, outer, portrait ? .55 : .63);
            frame.validate();
            frame.setDividerLocation(panel, inner, portrait ? .5 : .60);
        }
    }

    private static void updateStatus(TFrame frame, JLabel status, JCheckBox mark, JCheckBox advance) {
        TrackerPanel panel = frame.getSelectedPanel();
        PointMass mass = selectedMass(frame);
        boolean editable = mass != null && !mass.isLocked() && !mass.isDependent();
        mark.setEnabled(editable);
        advance.setEnabled(editable);
        mark.setSelected(mass != null && mass.isMarkByDefault());
        advance.setSelected(mass != null && mass.isAutoAdvance());
        String reason = "";
        if (mass == null) reason = "请先新建或选中一个质点轨迹。";
        else if (mass.isDependent()) reason = "当前轨迹的位置由其他轨迹或模型计算，请选择可手动编辑的质点。";
        else if (mass.isLocked()) reason = "当前质点已锁定，请先解除轨迹锁定。";
        describe(mark, "单击打点", reason + MARK);
        describe(advance, "自动进帧", reason + ADVANCE);
        String text;
        if (panel == null) text = "打开视频或 Tracker 工程开始实验";
        else {
            String track = mass == null ? "未选中可编辑质点" : "质点 “" + mass.getName() + "”";
            String mode = editable ? (mark.isSelected() ? "单击打点已开启" : "Shift + 单击打点")
                    + "  ·  自动进帧" + (advance.isSelected() ? "已开启" : "已关闭") : reason;
            text = "帧 " + panel.getFrameNumber() + "  ·  " + track + "  ·  " + mode;
            if (panel.changed) text += "  ·  有未保存修改";
        }
        String brief = panel == null || panel.getVideo() == null ? "打开实验"
                : "帧 " + panel.getFrameNumber() + (panel.changed ? "  ·  未保存" : "");
        if (!brief.equals(status.getText())) status.setText(brief);
        status.setForeground(editable ? new Color(0x087D77) : new Color(0x8A5B16));
        describe(status, "当前实验与打点状态", text + "。打点设置随当前选中的质点同步，悬停工具按钮可查看操作说明。");
    }

    private static void enhanceNativeControls(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        if (panel == null) return;
        TToolBar toolbar = panel.getToolBar(false);
        if (toolbar != null) {
            describe(toolbar.openButton, "打开文件或资料库", "打开原生选择菜单，可选择本地文件或资料库浏览器。" + OPEN);
            describe(toolbar.saveButton, "保存标签页或项目", "打开原生保存菜单，可保存当前标签页或打包项目。" + SAVE);
            describe(toolbar.clipSettingsButton, "片段设置", CLIP);
            describe(toolbar.calibrationButton, "校准工具", CALIBRATION);
            describe(toolbar.rulerButton, "标尺与测量工具", RULER);
            describe(toolbar.axesButton, "坐标轴", AXES);
            describe(toolbar.trackControlButton, "轨迹控制", "显示或隐藏轨迹控制窗口，可新建、选择和管理轨迹。");
            describe(toolbar.autotrackerButton, "原生自动追踪", "显示或隐藏 Tracker 原生自动追踪向导，可设置模板与搜索区域并跟踪目标。增强智能追踪可从顶部增强工具菜单打开。");
            describe(toolbar.zoomButton, "视频缩放", "选择视频画面的显示倍率。双击按钮可适应窗口，显示倍率用于查看画面。");
            describe(toolbar.eyeButton, "轨迹显示选项", "设置位置点、速度、加速度、轨迹线、标签和尾迹的显示方式。");
            describe(toolbar.pVisButton, "显示位置点", "显示或隐藏已标记的位置点。");
            describe(toolbar.vVisButton, "显示速度矢量", "显示或隐藏由质点位置和帧时间计算的速度矢量。");
            describe(toolbar.aVisButton, "显示加速度矢量", "显示或隐藏由质点运动数据计算的加速度矢量。");
            describe(toolbar.traceVisButton, "显示轨迹线", "显示或隐藏连接位置标记的轨迹线。");
            describe(toolbar.trailButton, "尾迹长度", "选择显示当前帧附近的短尾迹、长尾迹或全部历史位置。");
            describe(toolbar.labelsButton, "显示标记标签", "显示或隐藏轨迹标记旁的标签。");
            describe(toolbar.stretchButton, "矢量显示倍率", "调整速度和加速度矢量的显示长度倍率，便于观察方向和变化。");
            describe(toolbar.fontSizeButton, "界面字体大小", "调整 Tracker 界面字体大小。");
            describe(toolbar.notesButton, "实验备注", "显示或隐藏当前实验的备注与说明。");
            describe(toolbar.drawingButton, "画面批注", "在视频上绘制和管理批注，可显示或隐藏已有绘画。");
            describe(toolbar.overflowButton, "更多原生工具", "窗口较窄时，在此打开被收起的原生工具。");
        }
        PointMass mass = selectedMass(frame);
        if (mass != null) {
            describe(mass.markByDefaultItem, "单击打点", MARK);
            describe(mass.autoAdvanceItem, "自动进帧", ADVANCE);
        }
        JMenuBar menu = frame.getJMenuBar();
        if (menu != null) enhanceMenus(menu, panel);
    }

    private static PointMass selectedMass(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        return panel != null && panel.getSelectedTrack() instanceof PointMass mass ? mass : null;
    }

    private static void action(TFrame frame, String name) {
        TrackerPanel panel = frame.getSelectedPanel();
        if (panel == null) return;
        Action action = panel.getActions().get(name);
        if (action != null && action.isEnabled()) {
            action.actionPerformed(new java.awt.event.ActionEvent(panel, 0, name));
        }
    }

    private static JButton button(String label, String tooltip, Runnable action) {
        JButton button = new JButton(label);
        describe(button, label, tooltip);
        button.setMargin(new Insets(5, 9, 5, 9));
        button.addActionListener(e -> action.run());
        return button;
    }

    private static void add(JPopupMenu menu, String title, String tooltip, Runnable action) {
        JMenuItem item = new JMenuItem(title);
        describe(item, title, tooltip);
        item.addActionListener(e -> action.run());
        menu.add(item);
    }

    private static void describe(JComponent component, String name, String detail) {
        if (component == null) return;
        String html = "<html><div width='370'>" + escape(detail) + "</div></html>";
        if (!html.equals(component.getToolTipText())) component.setToolTipText(html);
        var accessible = component.getAccessibleContext();
        if (accessible != null) {
            if (!name.equals(accessible.getAccessibleName())) accessible.setAccessibleName(name);
            if (!detail.equals(accessible.getAccessibleDescription())) accessible.setAccessibleDescription(detail);
        }
    }

    private static String escape(String text) {
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }

    private static void enhanceMenus(MenuElement root, TrackerPanel panel) {
        for (MenuElement element : root.getSubElements()) {
            Component component = element.getComponent();
            if (component instanceof JMenuItem item) {
                String detail = null;
                for (var entry : ACTION_HINTS.entrySet()) {
                    if (item.getAction() != null && item.getAction() == panel.getActions().get(entry.getKey())) {
                        detail = entry.getValue();
                        break;
                    }
                }
                if (detail == null) {
                    String text = item.getText();
                    for (String[] hint : MENU_HINTS) {
                        if (text != null && menuLabel(text).equals(menuLabel(TrackerRes.getString(hint[0])))) {
                            detail = hint[1];
                            break;
                        }
                    }
                }
                if (detail != null) describe(item, item.getText(), detail);
                if (item instanceof JMenu menu && menu.getClientProperty(MENU_HINTS_INSTALLED) == null) {
                    menu.putClientProperty(MENU_HINTS_INSTALLED, Boolean.TRUE);
                    menu.addMenuListener(new MenuListener() {
                        @Override public void menuSelected(MenuEvent event) {
                            // Tracker populates some menus lazily from its own menu listener.
                            SwingUtilities.invokeLater(() -> enhanceMenus(menu, panel));
                        }
                        @Override public void menuDeselected(MenuEvent event) {}
                        @Override public void menuCanceled(MenuEvent event) {}
                    });
                }
            }
            enhanceMenus(element, panel);
        }
    }

    private static String menuLabel(String text) {
        String label = text.trim();
        if (label.endsWith("...")) return label.substring(0, label.length() - 3).trim();
        if (label.endsWith("…")) return label.substring(0, label.length() - 1).trim();
        return label;
    }
}
