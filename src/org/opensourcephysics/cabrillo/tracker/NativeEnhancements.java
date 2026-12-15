package org.opensourcephysics.cabrillo.tracker;

import com.formdev.flatlaf.FlatLightLaf;
import java.awt.*;
import javax.swing.*;
import org.opensourcephysics.display.OSPRuntime;

/** Desktop enhancements for the original Tracker window. */
final class NativeEnhancements {
    private NativeEnhancements() {}

    static void appearance(String original) {
        OSPRuntime.setLookAndFeel(true, original);
        if (Boolean.getBoolean("tracker.enhanced.classic")) return;
        UIManager.put("Component.arc", 8);
        UIManager.put("Button.arc", 8);
        UIManager.put("TabbedPane.showTabSeparators", true);
        FlatLightLaf.setup();
        UIManager.put("defaultFont", new Font("Microsoft YaHei UI", Font.PLAIN, 13));
        UIManager.put("Table.rowHeight", 24);
        UIManager.put("TabbedPane.underlineColor", new Color(0x087D77));
        UIManager.put("TabbedPane.selectedBackground", Color.WHITE);
        UIManager.put("Component.accentColor", new Color(0x087D77));
    }

    static void install(TFrame frame) {
        frame.setTitle("Tracker 6.3.5 · 增强版");
        JToolBar bar = new JToolBar();
        bar.setFloatable(false);
        bar.setBorder(BorderFactory.createCompoundBorder(
            BorderFactory.createMatteBorder(0, 0, 1, 0, UIManager.getColor("Separator.foreground")),
            BorderFactory.createEmptyBorder(4, 8, 4, 8)));
        bar.setBackground(new Color(0xF4F7FA));
        bar.add(button("打开", "打开视频或 Tracker 工程", () -> action(frame, "open")));
        bar.add(button("保存", "保存当前 Tracker 工程", () -> action(frame, "save")));
        bar.addSeparator();
        bar.add(button("建质点", "创建原生质点轨迹", () -> action(frame, "pointMass")));
        bar.add(button("坐标轴", "显示或隐藏当前坐标轴", () -> action(frame, "axesVisible")));
        JCheckBox mark = new JCheckBox("单击打点");
        mark.setToolTipText("在未标记帧直接单击。已标记帧仍可拖动修正。");
        JCheckBox advance = new JCheckBox("自动进帧");
        advance.setToolTipText("标记后跳到剪辑的下一个步长");
        mark.addActionListener(e -> {
            PointMass mass = selectedMass(frame);
            if (mass != null) mass.setMarkByDefault(mark.isSelected());
        });
        advance.addActionListener(e -> {
            PointMass mass = selectedMass(frame);
            if (mass != null) mass.setAutoAdvance(advance.isSelected());
        });
        bar.add(mark);
        bar.add(advance);
        bar.addSeparator();
        JPopupMenu tools = new JPopupMenu();
        add(tools, "兼容导入视频…", () -> CompatibleVideo.open(frame));
        add(tools, "精确校准…", () -> Precision.open(frame));
        add(tools, "智能追踪…", () -> SmartTracking.open(frame));
        tools.addSeparator();
        add(tools, "保存恢复快照", () -> Recovery.saveNow(frame));
        add(tools, "恢复实验…", () -> Recovery.open(frame));
        add(tools, "MCP Agent 连接…", () -> AgentLink.open(frame));
        JButton more = new JButton("增强工具…");
        more.addActionListener(e -> tools.show(more, 0, more.getHeight()));
        bar.add(more);
        JButton precision = button("精确校准", "双端点放大、边缘吸附和比例误差", () -> Precision.open(frame));
        JButton tracking = button("智能追踪", "使用已有质点标记作为锚点", () -> SmartTracking.open(frame));
        tracking.putClientProperty("FlatLaf.style", "background: #E1F3EF; foreground: #006B64; hoverBackground: #CDECE6; margin: 5,12,5,12");
        bar.add(Box.createHorizontalGlue());
        bar.add(precision);
        bar.add(Box.createHorizontalStrut(6));
        bar.add(tracking);
        bar.addComponentListener(new java.awt.event.ComponentAdapter() {
            @Override public void componentResized(java.awt.event.ComponentEvent event) {
                boolean fits = bar.getWidth() > 850;
                precision.setVisible(fits);
                tracking.setVisible(fits);
            }
        });
        frame.getContentPane().add(bar, BorderLayout.NORTH);
        frame.tabbedPane.setTabPlacement(SwingConstants.TOP);
        Recovery.install(frame);
        AgentLink.install(frame);
        Timer sync = new Timer(250, e -> {
            PointMass mass = selectedMass(frame);
            boolean editable = mass != null && !mass.isLocked() && !mass.isDependent();
            mark.setEnabled(editable);
            advance.setEnabled(editable);
            mark.setSelected(mass != null && mass.isMarkByDefault());
            advance.setSelected(mass != null && mass.isAutoAdvance());
        });
        sync.start();
        frame.addWindowListener(new java.awt.event.WindowAdapter() {
            @Override public void windowClosed(java.awt.event.WindowEvent event) { sync.stop(); }
        });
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
        button.setToolTipText(tooltip);
        button.setMargin(new Insets(5, 9, 5, 9));
        button.addActionListener(e -> action.run());
        return button;
    }

    private static void add(JPopupMenu menu, String title, Runnable action) {
        JMenuItem item = new JMenuItem(title);
        item.addActionListener(e -> action.run());
        menu.add(item);
    }
}
