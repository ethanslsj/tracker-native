/*
 * Tracker native plot navigation. Licensed under GPL version 3 or later,
 * as is TrackPlottingPanel.
 */
package org.opensourcephysics.cabrillo.tracker;

import java.awt.Color;
import java.awt.Cursor;
import java.awt.GridLayout;
import java.awt.Insets;
import java.awt.Point;
import java.awt.event.ComponentAdapter;
import java.awt.event.ComponentEvent;
import java.awt.event.MouseEvent;
import java.awt.event.MouseWheelEvent;

import javax.swing.BorderFactory;
import javax.swing.JButton;
import javax.swing.JCheckBoxMenuItem;
import javax.swing.JLabel;
import javax.swing.JMenu;
import javax.swing.JMenuItem;
import javax.swing.JOptionPane;
import javax.swing.JPanel;
import javax.swing.JPopupMenu;
import javax.swing.JTextField;
import javax.swing.SwingUtilities;

/** Adds navigation without replacing the original plot or its data interactions. */
final class PlotGestures {
    static final String HINT = "<html>滚轮：以光标为中心缩放 · Shift：仅横轴 · Ctrl：仅纵轴<br>"
            + "中键拖动 / Alt+左键拖动：平移 · 中键双击：还原<br>"
            + "右键拖框：局部放大 · 右上角“绘图”：范围、还原与操作说明</html>";

    private final TrackPlottingPanel panel;
    private final JButton menuButton = new JButton("绘图…");
    private final JMenu navigation = new JMenu("绘图操作");
    private Point dragStart;
    private double[] dragX, dragY;
    private boolean panMode;

    PlotGestures(TrackPlottingPanel panel) {
        this.panel = panel;
        panel.setAntialiasTextOn(true);
        panel.setAntialiasShapeOn(true);
        if (!Boolean.getBoolean("tracker.enhanced.classic")) panel.setBackground(new Color(0xFAFCFE));
        panel.setToolTipText(HINT);
        // A listener enables wheel event delivery to the panel's process method.
        panel.addMouseWheelListener(event -> {});
        menuButton.setFocusable(false);
        menuButton.setMargin(new Insets(1, 8, 1, 8));
        menuButton.setBackground(new Color(0xECF7F5));
        menuButton.setForeground(new Color(0x12675D));
        menuButton.setBorder(BorderFactory.createCompoundBorder(
                BorderFactory.createLineBorder(new Color(197, 213, 234)),
                BorderFactory.createEmptyBorder(2, 7, 2, 7)));
        menuButton.setToolTipText(HINT);
        menuButton.getAccessibleContext().setAccessibleName("绘图操作：还原、设置范围和操作说明");
        menuButton.addActionListener(event -> {
            JPopupMenu menu = new JPopupMenu();
            addActions(menu);
            menu.show(menuButton, 0, menuButton.getHeight());
        });
        panel.add(menuButton);
        panel.addComponentListener(new ComponentAdapter() {
            @Override
            public void componentResized(ComponentEvent event) {
                positionButton();
            }
        });
        positionButton();
    }

    private void positionButton() {
        int width = menuButton.getPreferredSize().width;
        int height = menuButton.getPreferredSize().height;
        menuButton.setBounds(Math.max(2, panel.getWidth() - width - 5), 3, width, height);
    }

    void updateMenu(JPopupMenu menu) {
        navigation.removeAll();
        JPopupMenu actions = new JPopupMenu();
        addActions(actions);
        while (actions.getComponentCount() > 0)
            navigation.add(actions.getComponent(0));
        if (navigation.getParent() != menu) {
            menu.insert(navigation, 0);
        }
    }

    private void addActions(JPopupMenu menu) {
        JMenuItem reset = new JMenuItem("还原视图（自动适应全部数据）");
        reset.addActionListener(event -> reset());
        menu.add(reset);
        JMenuItem range = new JMenuItem("设置横轴 / 纵轴范围…");
        range.addActionListener(event -> editRange());
        menu.add(range);
        JCheckBoxMenuItem pan = new JCheckBoxMenuItem("左键拖动平移", panMode);
        pan.addActionListener(event -> {
            panMode = pan.isSelected();
            panel.setMouseCursor(Cursor.getPredefinedCursor(
                    panMode ? Cursor.MOVE_CURSOR : Cursor.DEFAULT_CURSOR));
        });
        menu.add(pan);
        menu.addSeparator();
        JMenuItem help = new JMenuItem("鼠标操作说明…");
        help.addActionListener(event -> JOptionPane.showMessageDialog(panel,
                "滚轮：以鼠标所在位置为中心缩放\n"
                + "Shift + 滚轮：仅缩放横轴\nCtrl + 滚轮：仅缩放纵轴\n"
                + "中键拖动或 Alt + 左键拖动：平移\n"
                + "也可勾选“左键拖动平移”，取消后恢复点选\n"
                + "双击中键或菜单“还原视图”：自动适应全部数据\n"
                + "右键拖框：保留原版的局部放大与选择菜单\n"
                + "双击空白：保留原版的数据分析工具",
                "绘图操作", JOptionPane.INFORMATION_MESSAGE));
        menu.add(help);
    }

    private boolean inside(Point point) {
        return point.x >= panel.getLeftGutter()
                && point.x < panel.getWidth() - panel.getRightGutter()
                && point.y >= panel.getTopGutter()
                && point.y < panel.getHeight() - panel.getBottomGutter();
    }

    boolean handleWheel(MouseWheelEvent event) {
        if (event.isConsumed() || panel.isFixedScale() || !inside(event.getPoint())
                || dragStart != null || event.getPreciseWheelRotation() == 0)
            return false;
        double factor = Math.pow(1.15, Math.max(-20, Math.min(20, event.getPreciseWheelRotation())));
        boolean zoomX = !event.isControlDown();
        boolean zoomY = !event.isShiftDown();
        if (!zoomX && !zoomY)
            return false;
        double[] viewX = visibleRange(true), viewY = visibleRange(false);
        double[] x = zoomRange(viewX[0], viewX[1], panel.pixToX(event.getX()),
                factor, panel.isLogScaleX());
        double[] y = zoomRange(viewY[0], viewY[1], panel.pixToY(event.getY()),
                factor, panel.isLogScaleY());
        apply(zoomX ? x : null, zoomY ? y : null);
        event.consume();
        return true;
    }

    boolean handleMouse(MouseEvent event) {
        if (event.getID() == MouseEvent.MOUSE_PRESSED && inside(event.getPoint())
                && !panel.isFixedScale() && (SwingUtilities.isMiddleMouseButton(event)
                || SwingUtilities.isLeftMouseButton(event) && (event.isAltDown() || panMode))) {
            if (SwingUtilities.isMiddleMouseButton(event) && event.getClickCount() == 2) {
                reset();
            } else {
                dragStart = event.getPoint();
                dragX = visibleRange(true);
                dragY = visibleRange(false);
                panel.plotAxes.hideScaleSetter();
                panel.requestFocusInWindow();
                panel.setMouseCursor(Cursor.getPredefinedCursor(Cursor.MOVE_CURSOR));
            }
            event.consume();
            return true;
        }
        if (event.getID() == MouseEvent.MOUSE_RELEASED && dragStart != null) {
            dragStart = null;
            panel.setMouseCursor(Cursor.getPredefinedCursor(
                    panMode ? Cursor.MOVE_CURSOR : Cursor.DEFAULT_CURSOR));
            event.consume();
            return true;
        }
        // Do not let synthetic click events after panning open the data tool.
        if (event.getID() == MouseEvent.MOUSE_CLICKED && inside(event.getPoint())
                && (SwingUtilities.isMiddleMouseButton(event)
                || SwingUtilities.isLeftMouseButton(event) && (event.isAltDown() || panMode))) {
            event.consume();
            return true;
        }
        return false;
    }

    boolean handleMotion(MouseEvent event) {
        if (dragStart == null || event.getID() != MouseEvent.MOUSE_DRAGGED)
            return false;
        int width = panel.getWidth() - panel.getLeftGutter() - panel.getRightGutter();
        int height = panel.getHeight() - panel.getTopGutter() - panel.getBottomGutter();
        if (width > 0 && height > 0)
            apply(shiftRange(dragX[0], dragX[1], (double) (dragStart.x - event.getX()) / width,
                    panel.isLogScaleX()),
                    shiftRange(dragY[0], dragY[1], (double) (event.getY() - dragStart.y) / height,
                    panel.isLogScaleY()));
        panel.setMouseCursor(Cursor.getPredefinedCursor(Cursor.MOVE_CURSOR));
        event.consume();
        return true;
    }

    static double[] zoomRange(double min, double max, double anchor, double factor, boolean log) {
        if (log) {
            min = Math.log10(min);
            max = Math.log10(max);
            anchor = Math.log10(anchor);
        }
        double low = anchor + (min - anchor) * factor;
        double high = anchor + (max - anchor) * factor;
        return checkedRange(log ? Math.pow(10, low) : low, log ? Math.pow(10, high) : high, log);
    }

    static double[] shiftRange(double min, double max, double fraction, boolean log) {
        if (log) {
            min = Math.log10(min);
            max = Math.log10(max);
        }
        double offset = (max - min) * fraction;
        double low = min + offset, high = max + offset;
        return checkedRange(log ? Math.pow(10, low) : low, log ? Math.pow(10, high) : high, log);
    }

    static double[] checkedRange(double min, double max, boolean log) {
        return Double.isFinite(min) && Double.isFinite(max) && min < max
                && Double.isFinite(max - min) && (!log || min > 0)
                ? new double[] {min, max} : null;
    }

    private double[] visibleRange(boolean horizontal) {
        double min = horizontal ? panel.getXMin() : panel.getYMin();
        double max = horizontal ? panel.getXMax() : panel.getYMax();
        boolean log = horizontal ? panel.isLogScaleX() : panel.isLogScaleY();
        // PlottingPanel exposes its internal log10 limits, while its setters
        // and pixToX/pixToY accept and return physical data values.
        return log ? new double[] {Math.pow(10, min), Math.pow(10, max)}
                : new double[] {min, max};
    }

    private void apply(double[] x, double[] y) {
        if (x != null)
            panel.setPreferredMinMaxX(x[0], x[1]);
        if (y != null)
            panel.setPreferredMinMaxY(y[0], y[1]);
        panel.setPixelScale();
        panel.invalidateImage();
        panel.repaint();
    }

    private void reset() {
        panel.setPreferredMinMax(Double.NaN, Double.NaN, Double.NaN, Double.NaN);
        panel.scale();
        panel.setPixelScale();
        panel.invalidateImage();
        panel.repaint();
    }

    private void editRange() {
        double[] viewX = visibleRange(true), viewY = visibleRange(false);
        JTextField xmin = new JTextField(Double.toString(viewX[0]), 12);
        JTextField xmax = new JTextField(Double.toString(viewX[1]), 12);
        JTextField ymin = new JTextField(Double.toString(viewY[0]), 12);
        JTextField ymax = new JTextField(Double.toString(viewY[1]), 12);
        JPanel fields = new JPanel(new GridLayout(3, 3, 8, 8));
        fields.add(new JLabel("坐标轴"));
        fields.add(new JLabel("最小值"));
        fields.add(new JLabel("最大值"));
        fields.add(new JLabel("横轴 " + panel.getXLabel()));
        fields.add(xmin);
        fields.add(xmax);
        fields.add(new JLabel("纵轴 " + panel.getYLabel()));
        fields.add(ymin);
        fields.add(ymax);
        while (JOptionPane.showConfirmDialog(panel, fields, "设置绘图范围（支持 1e-3）",
                JOptionPane.OK_CANCEL_OPTION, JOptionPane.PLAIN_MESSAGE) == JOptionPane.OK_OPTION) {
            try {
                double[] x = checkedRange(Double.parseDouble(xmin.getText().trim()),
                        Double.parseDouble(xmax.getText().trim()), panel.isLogScaleX());
                double[] y = checkedRange(Double.parseDouble(ymin.getText().trim()),
                        Double.parseDouble(ymax.getText().trim()), panel.isLogScaleY());
                if (x != null && y != null) {
                    apply(x, y);
                    return;
                }
            } catch (NumberFormatException ignored) {
                // Keep the user's entries so they can correct a single field.
            }
            JOptionPane.showMessageDialog(panel, "请输入有限数值，且最小值必须小于最大值。\n"
                    + "对数坐标轴的两个端点都必须大于 0。", "请检查绘图范围", JOptionPane.WARNING_MESSAGE);
        }
    }
}
