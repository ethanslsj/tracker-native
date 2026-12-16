package org.opensourcephysics.cabrillo.tracker;

import java.awt.BasicStroke;
import java.awt.BorderLayout;
import java.awt.Color;
import java.awt.Component;
import java.awt.Cursor;
import java.awt.Dimension;
import java.awt.FlowLayout;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.GridLayout;
import java.awt.Insets;
import java.awt.Rectangle;
import java.awt.RenderingHints;
import java.awt.Toolkit;
import java.awt.event.ActionEvent;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.awt.geom.AffineTransform;
import java.awt.geom.Line2D;
import java.awt.geom.Point2D;
import java.awt.image.BufferedImage;
import java.util.Locale;

import javax.swing.AbstractAction;
import javax.swing.BorderFactory;
import javax.swing.BoxLayout;
import javax.swing.ButtonGroup;
import javax.swing.JButton;
import javax.swing.JComboBox;
import javax.swing.JDialog;
import javax.swing.JLabel;
import javax.swing.JOptionPane;
import javax.swing.JPanel;
import javax.swing.JScrollPane;
import javax.swing.JTextField;
import javax.swing.JToggleButton;
import javax.swing.KeyStroke;
import javax.swing.SwingUtilities;
import javax.swing.event.DocumentEvent;
import javax.swing.event.DocumentListener;
import javax.swing.undo.AbstractUndoableEdit;

import org.opensourcephysics.controls.XMLControlElement;
import org.opensourcephysics.media.core.ImageCoordSystem;
import org.opensourcephysics.media.core.Video;

/** Two-point calibration in Tracker image coordinates, independent of panel zoom. */
final class Precision extends JPanel {
    private static final long serialVersionUID = 1L;
    private static final String TITLE = "精确校准";
    private static final String[] NAMES = {"A", "B"};
    private static final Color[] COLORS = {new Color(0x4BE4FF), new Color(0xFFCA58)};
    private static final int[] ZOOMS = {4, 8, 12, 16, 24, 32};

    static void open(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        Video video = panel == null ? null : panel.getVideo();
        if (video == null) {
            JOptionPane.showMessageDialog(frame, "请先打开视频或图像。", TITLE, JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        ImageCoordSystem coords = panel.getCoords();
        if (coords.isLocked()) {
            JOptionPane.showMessageDialog(frame, "请先在“坐标系”菜单中解除锁定。", TITLE, JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        panel.getPlayer().stop();
        int n = panel.getFrameNumber();
        BufferedImage source = video.getImage();
        if (source == null || video.getFrameNumber() != n) {
            JOptionPane.showMessageDialog(frame, "请等当前帧载入后重试。", TITLE, JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        BufferedImage image = new BufferedImage(source.getWidth(), source.getHeight(), BufferedImage.TYPE_INT_RGB);
        Graphics2D g = image.createGraphics();
        g.drawImage(source, 0, 0, null);
        g.dispose();
        JDialog dialog = new JDialog(frame, TITLE + "   ·   帧 " + n + "   ·   "
                + image.getWidth() + " × " + image.getHeight() + " px", true);
        dialog.setDefaultCloseOperation(JDialog.DISPOSE_ON_CLOSE);
        Precision editor = new Precision(image, coords, n, panel.getLengthUnit());
        editor.cancel.addActionListener(e -> dialog.dispose());
        editor.apply.addActionListener(e -> {
            if (frame.getSelectedPanel() != panel || panel.getVideo() != video || panel.getCoords() != coords
                    || panel.getFrameNumber() != n || coords.isLocked()) {
                JOptionPane.showMessageDialog(dialog, "视频帧或坐标系已变更，请重新打开校准助手。");
                return;
            }
            panel.setSelectedPoint(null); // Finish any pending Tracker point edit first.
            editor.refresh();
            if (editor.result == null) return;
            try {
                commit(panel, n, editor.result);
                dialog.dispose();
            } catch (RuntimeException ex) {
                JOptionPane.showMessageDialog(dialog, "校准失败，请检查坐标系。\n" + ex.getMessage(), TITLE,
                        JOptionPane.ERROR_MESSAGE);
            }
        });
        editor.bind("ESCAPE", dialog::dispose);
        dialog.setContentPane(editor);
        dialog.pack();
        var config = frame.getGraphicsConfiguration();
        Rectangle bounds = config.getBounds();
        Insets insets = Toolkit.getDefaultToolkit().getScreenInsets(config);
        dialog.setSize(Math.min(dialog.getWidth(), bounds.width - insets.left - insets.right),
                Math.min(dialog.getHeight(), bounds.height - insets.top - insets.bottom));
        dialog.setLocationRelativeTo(frame);
        dialog.setVisible(true);
    }

    static void commit(TrackerPanel panel, int n, Calibration calibration) {
        ImageCoordSystem coords = panel.getCoords();
        if (coords.isLocked()) throw new IllegalStateException("坐标系已锁定");
        if (coords.getScaleX(n) == calibration.sx && coords.getScaleY(n) == calibration.sy) return;
        boolean newKey = !coords.isFixedScale() && !coords.getKeyFrames().contains(n);
        XMLControlElement before = newKey ? null : new XMLControlElement(coords);
        double previousX = coords.getScaleX(n), previousY = coords.getScaleY(n);
        boolean changed = panel.changed;
        try {
            // For fixed scale Tracker updates all frames and returns false even on success.
            coords.setScaleXY(n, calibration.sx, calibration.sy);
            if (coords.getScaleX(n) != calibration.sx || coords.getScaleY(n) != calibration.sy) {
                throw new IllegalStateException("当前标尺由其他工具控制");
            }
        } catch (RuntimeException ex) {
            coords.setScaleXY(n, previousX, previousY);
            if (newKey) coords.getKeyFrames().remove(n);
            panel.changed = changed;
            throw ex;
        }
        if (newKey) {
            // Tracker 6.3.5's XML loader keeps an inserted key when loading older data.
            // Use its native edit stack and explicitly remove the new boundary on undo.
            Undo.canUndo(panel); // Lazily creates the same per-tab stack as postCoordsEdit.
            Undo.undomap.get(panel.getID()).undoSupport.postEdit(new AbstractUndoableEdit() {
                @Override public String getPresentationName() { return TITLE; }

                @Override public void undo() {
                    super.undo();
                    restore(previousX, previousY, true);
                }

                @Override public void redo() {
                    super.redo();
                    restore(calibration.sx, calibration.sy, false);
                }

                private void restore(double sx, double sy, boolean removeKey) {
                    ImageCoordSystem current = panel.getCoords();
                    boolean locked = current.isLocked();
                    if (locked) current.setLocked(false);
                    try {
                        current.setScaleXY(n, sx, sy);
                        if (removeKey) current.getKeyFrames().remove(n);
                    } finally {
                        if (locked) current.setLocked(true);
                    }
                }
            });
            panel.refreshMenus(TMenuBar.REFRESH_UNDO);
        } else {
            Undo.postCoordsEdit(panel, before);
        }
        panel.changed = true;
        panel.repaint();
    }

    record Calibration(double pixels, double sx, double sy, double relativeError) {}

    static Calibration calculate(ImageCoordSystem coords, int n, Point2D a, Point2D b, double length,
                                 double pixelSigma, double lengthSigma) {
        if (!(length > 0) || !Double.isFinite(length)) throw new IllegalArgumentException("请输入正的已知长度");
        if (!(pixelSigma >= 0 && lengthSigma >= 0) || !Double.isFinite(pixelSigma + lengthSigma)) {
            throw new IllegalArgumentException("标准差须为非负数");
        }
        double dx = b.getX() - a.getX(), dy = b.getY() - a.getY();
        double pixels = Math.hypot(dx, dy);
        if (!(pixels > 0)) throw new IllegalArgumentException("请选择两个不同的端点");
        // Tracker uses separate image-axis scales and a rotation. Multiply both scales
        // by the same factor to preserve the pixel aspect ratio, like TapeStep.
        double sx = coords.getScaleX(n), sy = coords.getScaleY(n);
        double wx = dx / sx, wy = dy / sy;
        double world = Math.hypot(wx, wy);
        double factor = world / length;
        double newX = sx * factor, newY = sy * factor;
        double det = newX * newY;
        if (!(newX > 0 && newY > 0 && det >= Double.MIN_NORMAL) || !Double.isFinite(det)) {
            throw new IllegalArgumentException("比例超出坐标系范围");
        }
        // First-order propagation: each independent endpoint contributes σ² |∇world|².
        double gradient = Math.hypot(wx / world / sx, wy / world / sy);
        double error = Math.hypot(Math.sqrt(2) * pixelSigma * gradient / world, lengthSigma / length);
        if (!Double.isFinite(error * 100)) throw new IllegalArgumentException("误差超出范围");
        return new Calibration(pixels, newX, newY, error);
    }

    /** Find a local gradient maximum along AB. Pixel centres lie at i + 0.5. */
    static Point2D.Double edge(BufferedImage image, Point2D from, Point2D toward) {
        double distance = from.distance(toward);
        if (distance < 1) return null;
        double ux = (toward.getX() - from.getX()) / distance;
        double uy = (toward.getY() - from.getY()) / distance;
        double[] response = new double[51]; // ±6 px at 1/4-pixel intervals plus a sample at each end
        int best = -1;
        double bestScore = 12;
        for (int i = 0; i < response.length; i++) {
            double offset = (i - 25) * 0.25;
            double x = from.getX() + offset * ux, y = from.getY() + offset * uy;
            double contrast = 0;
            int samples = 0;
            for (int cross = -2; cross <= 2; cross++) {
                double cx = x - uy * cross, cy = y + ux * cross;
                double change = brightness(image, cx + ux * 0.5, cy + uy * 0.5)
                        - brightness(image, cx - ux * 0.5, cy - uy * 0.5);
                if (Double.isFinite(change)) {
                    contrast += change;
                    samples++;
                }
            }
            if (samples > 0) response[i] = Math.abs(contrast / samples);
        }
        for (int i = 1; i < response.length - 1; i++) {
            double offset = (i - 25) * 0.25;
            if (offset >= distance / 2 || response[i] < response[i - 1] || response[i] < response[i + 1]) continue;
            double score = response[i] / (1 + 0.08 * Math.abs(offset));
            if (score > bestScore) {
                bestScore = score;
                best = i;
            }
        }
        if (best < 0) return null;
        double left = response[best - 1], right = response[best + 1];
        double curvature = 2 * response[best] - left - right;
        double shift = curvature > 0 ? (right - left) / (2 * curvature) : 0;
        double offset = (best - 25 + shift) * 0.25;
        double x = from.getX() + offset * ux, y = from.getY() + offset * uy;
        if (x < 0 || y < 0 || x >= image.getWidth() || y >= image.getHeight()) return null;
        return new Point2D.Double(x, y);
    }

    private static double brightness(BufferedImage image, double x, double y) {
        x -= 0.5;
        y -= 0.5;
        if (x < 0 || y < 0 || x > image.getWidth() - 1 || y > image.getHeight() - 1) return Double.NaN;
        int ix = (int) x, iy = (int) y;
        int nextX = Math.min(ix + 1, image.getWidth() - 1), nextY = Math.min(iy + 1, image.getHeight() - 1);
        double u = x - ix, v = y - iy;
        double top = (1 - u) * luma(image.getRGB(ix, iy)) + u * luma(image.getRGB(nextX, iy));
        double bottom = (1 - u) * luma(image.getRGB(ix, nextY)) + u * luma(image.getRGB(nextX, nextY));
        return (1 - v) * top + v * bottom;
    }

    private static double luma(int rgb) {
        return 0.299 * (rgb >> 16 & 255) + 0.587 * (rgb >> 8 & 255) + 0.114 * (rgb & 255);
    }

    private final BufferedImage image;
    private final ImageCoordSystem coords;
    private final int frameNumber;
    private final String unit;
    private final JTextField[] xs = {new JTextField(7), new JTextField(7)};
    private final JTextField[] ys = {new JTextField(7), new JTextField(7)};
    private final Point2D.Double[] points = new Point2D.Double[2];
    private final JToggleButton[] selectors = {new JToggleButton("端点 A"), new JToggleButton("端点 B")};
    private final JButton[] edges = {new JButton("吸附边缘"), new JButton("吸附边缘")};
    private final JTextField length = new JTextField(8);
    private final JTextField lengthSigma = new JTextField("0", 6);
    private final JTextField pixelSigma = new JTextField("0.5", 5);
    private final JComboBox<String> zoom = new JComboBox<>();
    private final JLabel preview = new JLabel(" ");
    private final JLabel status = new JLabel(" ");
    private final JButton apply = new JButton("应用校准");
    private final JButton cancel = new JButton("取消");
    private final View overview = new View(-1);
    private int active;
    private Calibration result;
    private boolean updating;

    Precision(BufferedImage image, ImageCoordSystem coords, int frameNumber, String unit) {
        super(new BorderLayout(12, 10));
        this.image = image;
        this.coords = coords;
        this.frameNumber = frameNumber;
        this.unit = unit == null || unit.isBlank() ? "长度单位" : unit;
        setBorder(BorderFactory.createEmptyBorder(12, 12, 12, 12));
        for (int z : ZOOMS) zoom.addItem(z + "×");
        zoom.setSelectedIndex(2);
        zoom.addActionListener(e -> repaint());
        JButton clear = new JButton("重新取点");
        clear.setToolTipText("清空本次选取的 A、B 端点，保留长度和误差设置。");
        apply.setToolTipText("按预览比例校准当前坐标系。固定比例时影响全部帧，按 Ctrl+Z 撤销。");
        cancel.setToolTipText("关闭校准预览，保留原比例尺。");
        zoom.setToolTipText("改变两端的局部放大倍率。点击放大图可精调端点。");
        length.setToolTipText("输入两端之间的实际距离，使用当前工程的长度单位。");
        lengthSigma.setToolTipText("已知距离的测量标准差，单位与已知长度一致。填 0 表示仅估算定位误差。");
        pixelSigma.setToolTipText("估计每个端点在每一轴的定位标准差，按原图像素填写。");
        clear.addActionListener(e -> {
            for (int i = 0; i < 2; i++) {
                xs[i].setText("");
                ys[i].setText("");
            }
            select(0);
        });
        JPanel toolbar = row(new JLabel("依次点击 A、B，拖动端点或点击放大图精调。"), clear,
                new JLabel("局部放大"), zoom);
        add(toolbar, BorderLayout.NORTH);
        overview.setPreferredSize(new Dimension(580, 430));
        add(overview, BorderLayout.CENTER);
        JPanel tools = new JPanel();
        tools.setLayout(new BoxLayout(tools, BoxLayout.Y_AXIS));
        ButtonGroup group = new ButtonGroup();
        for (int i = 0; i < 2; i++) {
            int index = i;
            group.add(selectors[i]);
            selectors[i].setToolTipText("选中此端点，方向键微调 1 像素，按住 Shift 微调 0.1 像素。");
            selectors[i].addActionListener(e -> select(index));
            edges[i].setToolTipText("沿 AB 在 ±6 px 内寻找亮度边缘");
            edges[i].addActionListener(e -> {
                select(index);
                Point2D.Double point = edge(image, points[index], points[1 - index]);
                if (point == null) status.setText("附近没有明显边缘，请手动调整");
                else setPoint(index, point.x, point.y);
            });
            tools.add(row(selectors[i], new JLabel("X"), xs[i], new JLabel("Y"), ys[i], edges[i]));
            View detail = new View(i);
            detail.setPreferredSize(new Dimension(340, 132));
            tools.add(detail);
        }
        tools.add(row(new JLabel("方向键移动 1 px，Shift + 方向键移动 0.1 px")));
        tools.add(row(new JLabel("已知长度"), length, new JLabel(this.unit + "    标准差"), lengthSigma,
                new JLabel(this.unit)));
        tools.add(row(new JLabel("单点定位标准差"), pixelSigma, new JLabel("px    各端点、各轴独立")));
        Integer next = coords.getKeyFrames().higher(frameNumber);
        String range = coords.isFixedScale() ? "全部帧（固定比例）" : "帧 " + frameNumber + " 至 "
                + (next == null ? "末帧" : "帧 " + (next - 1));
        tools.add(row(new JLabel("生效范围    " + range + "    ·    Ctrl+Z 撤销")));
        JScrollPane scroll = new JScrollPane(tools);
        scroll.setBorder(null);
        scroll.getVerticalScrollBar().setUnitIncrement(18);
        scroll.setPreferredSize(new Dimension(tools.getPreferredSize().width + 20, tools.getPreferredSize().height));
        add(scroll, BorderLayout.EAST);
        JPanel feedback = new JPanel(new GridLayout(2, 1));
        feedback.add(preview);
        feedback.add(status);
        JPanel footer = new JPanel(new BorderLayout());
        footer.add(feedback, BorderLayout.CENTER);
        footer.add(row(cancel, apply), BorderLayout.EAST);
        add(footer, BorderLayout.SOUTH);
        DocumentListener listener = new DocumentListener() {
            public void changedUpdate(DocumentEvent e) { refresh(); }
            public void insertUpdate(DocumentEvent e) { refresh(); }
            public void removeUpdate(DocumentEvent e) { refresh(); }
        };
        for (JTextField field : new JTextField[]{xs[0], ys[0], xs[1], ys[1], length, lengthSigma, pixelSigma}) {
            field.getDocument().addDocumentListener(listener);
        }
        for (String modifier : new String[]{"", "shift "}) {
            double step = modifier.isEmpty() ? 1 : 0.1;
            bind(modifier + "LEFT", () -> movePoint(-step, 0));
            bind(modifier + "RIGHT", () -> movePoint(step, 0));
            bind(modifier + "UP", () -> movePoint(0, -step));
            bind(modifier + "DOWN", () -> movePoint(0, step));
        }
        select(0);
        refresh();
    }

    private static JPanel row(Component... components) {
        JPanel row = new JPanel(new FlowLayout(FlowLayout.LEFT, 6, 4));
        for (Component c : components) row.add(c);
        row.setMaximumSize(new Dimension(Integer.MAX_VALUE, row.getPreferredSize().height));
        return row;
    }

    private void bind(String key, Runnable action) {
        getInputMap(WHEN_ANCESTOR_OF_FOCUSED_COMPONENT).put(KeyStroke.getKeyStroke(key), key);
        getActionMap().put(key, new AbstractAction() {
            public void actionPerformed(ActionEvent e) { action.run(); }
        });
    }

    private void select(int index) {
        active = index;
        selectors[index].setSelected(true);
        overview.requestFocusInWindow();
        repaint();
    }

    private void movePoint(double dx, double dy) {
        Point2D.Double point = points[active];
        if (point != null) setPoint(active, point.x + dx, point.y + dy);
    }

    private void setPoint(int index, double x, double y) {
        updating = true;
        xs[index].setText(String.format(Locale.ROOT, "%.3f", Math.max(0, Math.min(image.getWidth() - 0.001, x))));
        ys[index].setText(String.format(Locale.ROOT, "%.3f", Math.max(0, Math.min(image.getHeight() - 0.001, y))));
        updating = false;
        refresh();
    }

    private static double number(JTextField field) {
        try {
            return Double.parseDouble(field.getText().trim().replace(',', '.'));
        } catch (NumberFormatException e) {
            return Double.NaN;
        }
    }

    private void refresh() {
        if (updating) return;
        result = null;
        String prompt = null;
        for (int i = 1; i >= 0; i--) {
            double x = number(xs[i]), y = number(ys[i]);
            if (x >= 0 && x < image.getWidth() && y >= 0 && y < image.getHeight()) {
                points[i] = new Point2D.Double(x, y);
            } else {
                points[i] = null;
                prompt = "请在图像内选取端点 " + NAMES[i] + "，或输入有效的 X、Y 坐标";
            }
        }
        boolean ready = prompt == null;
        for (JButton edge : edges) edge.setEnabled(ready);
        preview.setText(ready ? String.format(Locale.ROOT, "端点距离   %.3f px", points[0].distance(points[1])) : " ");
        if (ready) {
            try {
                result = calculate(coords, frameNumber, points[0], points[1], number(length), number(pixelSigma),
                        number(lengthSigma));
                String scale = result.sx == result.sy ? String.format(Locale.ROOT, "%.7g", result.sx)
                        : String.format(Locale.ROOT, "X %.7g   Y %.7g", result.sx, result.sy);
                preview.setText(preview.getText() + "      比例   " + scale + " px/" + unit);
                prompt = String.format(Locale.ROOT, "比例相对标准不确定度（1σ）   %.4g%%", result.relativeError * 100);
            } catch (IllegalArgumentException ex) {
                prompt = ex.getMessage();
            }
        }
        status.setText(prompt);
        apply.setEnabled(result != null);
        repaint();
    }

    private final class View extends JPanel {
        private static final long serialVersionUID = 1L;
        private final int index;

        View(int index) {
            this.index = index;
            setBackground(new Color(0x1F252C));
            setCursor(Cursor.getPredefinedCursor(Cursor.CROSSHAIR_CURSOR));
            setFocusable(true);
            MouseAdapter mouse = new MouseAdapter() {
                private int dragging = -1;
                private boolean advance;

                @Override public void mousePressed(MouseEvent e) {
                    if (!SwingUtilities.isLeftMouseButton(e)) return;
                    if (index >= 0) {
                        select(index);
                        if (points[index] == null) return;
                        double z = ZOOMS[zoom.getSelectedIndex()];
                        setPoint(index, points[index].x + (e.getX() - getWidth() * 0.5) / z,
                                points[index].y + (e.getY() - getHeight() * 0.5) / z);
                        return;
                    }
                    Point2D.Double p = imagePoint(e);
                    if (p.x < 0 || p.x >= image.getWidth() || p.y < 0 || p.y >= image.getHeight()) return;
                    int pick = active;
                    boolean hit = false;
                    if (points[0] != null && points[1] != null) {
                        pick = points[0].distance(p) <= points[1].distance(p) ? 0 : 1;
                        hit = points[pick].distance(p) * fit() <= 10;
                        if (!hit) pick = active;
                    }
                    advance = points[pick] == null && points[1 - pick] == null;
                    dragging = pick;
                    select(pick);
                    if (!hit) setPoint(pick, p.x, p.y);
                }

                @Override public void mouseDragged(MouseEvent e) {
                    if (dragging < 0) return;
                    Point2D.Double p = imagePoint(e);
                    setPoint(dragging, p.x, p.y);
                }

                @Override public void mouseReleased(MouseEvent e) {
                    if (dragging >= 0 && advance) select(1 - dragging);
                    dragging = -1;
                }
            };
            addMouseListener(mouse);
            addMouseMotionListener(mouse);
        }

        private double fit() {
            return Math.min((double) getWidth() / image.getWidth(), (double) getHeight() / image.getHeight());
        }

        private Point2D.Double imagePoint(MouseEvent e) {
            double scale = fit();
            return new Point2D.Double((e.getX() - getWidth() * 0.5) / scale + image.getWidth() * 0.5,
                    (e.getY() - getHeight() * 0.5) / scale + image.getHeight() * 0.5);
        }

        @Override protected void paintComponent(Graphics graphics) {
            super.paintComponent(graphics);
            Graphics2D g = (Graphics2D) graphics.create();
            try {
                boolean detail = index >= 0;
                if (detail && points[index] == null) {
                    g.setColor(COLORS[index]);
                    g.drawString("在左图选取 " + NAMES[index], 12, getHeight() / 2 + 4);
                    return;
                }
                double scale = detail ? ZOOMS[zoom.getSelectedIndex()] : fit();
                double cx = detail ? points[index].x : image.getWidth() * 0.5;
                double cy = detail ? points[index].y : image.getHeight() * 0.5;
                AffineTransform view = new AffineTransform(scale, 0, 0, scale,
                        getWidth() * 0.5 - scale * cx, getHeight() * 0.5 - scale * cy);
                g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, detail
                        ? RenderingHints.VALUE_INTERPOLATION_NEAREST_NEIGHBOR : RenderingHints.VALUE_INTERPOLATION_BILINEAR);
                g.drawImage(image, view, null);
                g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
                if (!detail && points[0] != null && points[1] != null) {
                    var segment = new Line2D.Double(view.transform(points[0], null), view.transform(points[1], null));
                    g.setColor(Color.BLACK);
                    g.setStroke(new BasicStroke(3));
                    g.draw(segment);
                    g.setColor(Color.WHITE);
                    g.setStroke(new BasicStroke(1));
                    g.draw(segment);
                }
                for (int i = 0; i < 2; i++) {
                    if (points[i] == null || (detail && index != i)) continue;
                    Point2D center = view.transform(points[i], null);
                    int x = (int) Math.round(center.getX()), y = (int) Math.round(center.getY());
                    int radius = detail ? 24 : 12;
                    for (int stroke : new int[]{3, 1}) {
                        g.setStroke(new BasicStroke(stroke));
                        g.setColor(stroke == 3 ? Color.BLACK : COLORS[i]);
                        g.drawLine(x - radius, y, x - 2, y);
                        g.drawLine(x + 2, y, x + radius, y);
                        g.drawLine(x, y - radius, x, y - 2);
                        g.drawLine(x, y + 2, x, y + radius);
                        if (active == i) g.drawOval(x - 9, y - 9, 18, 18);
                    }
                    int left = Math.min(x + 10, getWidth() - 21), top = Math.max(y - 26, 2);
                    g.setColor(COLORS[i]);
                    g.fillRoundRect(left, top, 18, 18, 6, 6);
                    g.setColor(Color.BLACK);
                    g.drawString(NAMES[i], left + 4, top + 14);
                }
            } finally {
                g.dispose();
            }
        }
    }
}
