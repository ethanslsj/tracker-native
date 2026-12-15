package org.opensourcephysics.cabrillo.tracker;

import java.awt.BorderLayout;
import java.awt.Dimension;
import java.awt.FlowLayout;
import java.awt.Color;
import java.awt.Graphics;
import java.awt.Point;
import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutionException;

import javax.swing.BorderFactory;
import javax.swing.JButton;
import javax.swing.JDialog;
import javax.swing.JLabel;
import javax.swing.JOptionPane;
import javax.swing.JPanel;
import javax.swing.JScrollPane;
import javax.swing.JSpinner;
import javax.swing.JTable;
import javax.swing.SpinnerNumberModel;
import javax.swing.SwingWorker;
import javax.swing.table.DefaultTableModel;

import org.opensourcephysics.controls.XMLControlElement;
import org.opensourcephysics.media.core.Video;
import org.opensourcephysics.media.core.TPoint;
import javax.swing.JComponent;
import javax.swing.JLayeredPane;
import javax.swing.SwingUtilities;
import javax.swing.Timer;

/** Review adaptive matches before importing source-pixel positions into Tracker. */
public final class SmartTracking {
    private SmartTracking() {
    }

    public static void open(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        if (panel == null) return;
        TTrack selected = panel.getSelectedTrack();
        if (!(selected instanceof PointMass) || selected.isDependent()) {
            message(frame, "请先选择一个可编辑的质点轨迹，再打开增强追踪。");
            return;
        }
        if (selected.isLocked()) {
            message(frame, "请先解除该质点轨迹的锁定。");
            return;
        }
        Video video = panel.getVideo();
        Object path = video == null ? null : video.getProperty("absolutePath");
        if (!(path instanceof String) || !new File((String) path).isFile()) {
            message(frame, "请先打开本地视频文件。");
            return;
        }
        if (!video.getFilterStack().isEmpty()) {
            message(frame, "增强追踪使用原视频像素。请先关闭视频滤镜，再运行追踪。");
            return;
        }
        new TrackingDialog(frame, panel, (PointMass) selected, video, (String) path).setVisible(true);
    }

    private static void message(java.awt.Component owner, String text) {
        JOptionPane.showMessageDialog(owner, text, "增强追踪", JOptionPane.INFORMATION_MESSAGE);
    }

    private static final class TrackingDialog extends JDialog {
        private final TFrame frame;
        private final TrackerPanel panel;
        private final PointMass mass;
        private final Video video;
        private final String videoPath;
        private final JSpinner start;
        private final JSpinner end;
        private final JSpinner stride;
        private final JSpinner patch = spinner(31, 7, 151, 2);
        private final JSpinner radius = spinner(80, 1, 2000, 1);
        private final JButton run = new JButton("运行增强追踪");
        private final JButton apply = new JButton("导入预览结果");
        private final JButton cancel = new JButton("取消运行");
        private final JLabel status = new JLabel("范围内已有质点标记会作为锚点。");
        private final DefaultTableModel model = new DefaultTableModel(
                new Object[] {"帧", "X / px", "Y / px", "状态", "原因"}, 0) {
            @Override
            public boolean isCellEditable(int row, int column) { return false; }
        };
        private SwingWorker<List<TrackRow>, Void> worker;
        private volatile Process process;
        private List<TrackRow> rows = List.of();
        private List<Anchor> anchors = List.of();
        private final PreviewMarker previewMarker = new PreviewMarker();
        private int previewStart, previewEnd;

        TrackingDialog(TFrame frame, TrackerPanel panel, PointMass mass, Video video, String path) {
            super(frame, "增强追踪 · " + mass.getName(), false);
            this.frame = frame;
            this.panel = panel;
            this.mass = mass;
            this.video = video;
            videoPath = path;
            frame.getLayeredPane().add(previewMarker, JLayeredPane.PALETTE_LAYER);
            previewMarker.follow.start();
            var clip = panel.getPlayer().getVideoClip();
            int maximum = Math.max(0, video.getFrameCount() - 1);
            start = spinner(clip.getStartFrameNumber(), 0, maximum, 1);
            end = spinner(Math.min(maximum, clip.getLastFrameNumber()), 0, maximum, 1);
            stride = spinner(Math.min(100, clip.getStepSize()), 1, 100, 1);
            JPanel parameters = new JPanel(new FlowLayout(FlowLayout.LEFT));
            addField(parameters, "起始帧", start);
            addField(parameters, "结束帧", end);
            addField(parameters, "帧步长", stride);
            addField(parameters, "模板边长", patch);
            addField(parameters, "搜索半径 / px", radius);
            JTable table = new JTable(model);
            table.setAutoCreateRowSorter(true);
            table.setFillsViewportHeight(true);
            table.getSelectionModel().addListSelectionListener(event -> {
                int index = table.getSelectedRow();
                if (!event.getValueIsAdjusting() && index >= 0 && stillCurrent()) {
                    int row = table.convertRowIndexToModel(index);
                    int frameNumber = (Integer) model.getValueAt(row, 0);
                    previewMarker.row = rows.get(row);
                    var currentClip = panel.getPlayer().getVideoClip();
                    panel.getPlayer().setStepNumber(currentClip.frameToStep(frameNumber));
                    panel.repaint();
                }
            });
            JButton close = new JButton("关闭");
            JPanel actions = new JPanel(new FlowLayout(FlowLayout.RIGHT));
            actions.add(run);
            actions.add(cancel);
            actions.add(apply);
            actions.add(close);
            apply.setEnabled(false);
            cancel.setEnabled(false);
            run.addActionListener(event -> startTracking());
            cancel.addActionListener(event -> cancelTracking());
            apply.addActionListener(event -> importRows());
            close.addActionListener(event -> dispose());
            JPanel footer = new JPanel(new BorderLayout(4, 4));
            footer.setBorder(BorderFactory.createEmptyBorder(6, 8, 6, 8));
            footer.add(status, BorderLayout.NORTH);
            footer.add(actions, BorderLayout.SOUTH);
            setLayout(new BorderLayout(6, 6));
            add(parameters, BorderLayout.NORTH);
            add(new JScrollPane(table), BorderLayout.CENTER);
            add(footer, BorderLayout.SOUTH);
            setDefaultCloseOperation(DISPOSE_ON_CLOSE);
            setMinimumSize(new Dimension(760, 400));
            setSize(920, 540);
            setLocationRelativeTo(frame);
        }

        @Override
        public void dispose() {
            cancelTracking();
            previewMarker.follow.stop();
            frame.getLayeredPane().remove(previewMarker);
            frame.getLayeredPane().repaint();
            panel.repaint();
            super.dispose();
        }

        private void cancelTracking() {
            if (worker != null && !worker.isDone()) worker.cancel(true);
            Process running = process;
            if (running != null) running.destroyForcibly();
        }

        private boolean stillCurrent() {
            return frame.getSelectedPanel() == panel && panel.getVideo() == video
                    && panel.getSelectedTrack() == mass && panel.getTracks().contains(mass)
                    && !mass.isDependent();
        }

        private void startTracking() {
            if (!stillCurrent()) {
                message(this, "视频或当前标签页已改变，请重新打开增强追踪。");
                return;
            }
            int first = (Integer) start.getValue();
            int last = (Integer) end.getValue();
            int step = (Integer) stride.getValue();
            int size = (Integer) patch.getValue();
            int reach = (Integer) radius.getValue();
            if (first > last || last - first > 5000 || size % 2 == 0) {
                message(this, "请选择最多 5001 帧的有效范围，并使用奇数模板边长。");
                return;
            }
            anchors = snapshot(first, last);
            if (anchors.isEmpty() || anchors.get(0).frame != first) {
                message(this, "请先在起始帧标记质点。范围内的其他标记会作为修正锚点。");
                return;
            }
            rows = List.of();
            previewMarker.row = null;
            previewStart = first;
            previewEnd = last;
            model.setRowCount(0);
            apply.setEnabled(false);
            run.setEnabled(false);
            cancel.setEnabled(true);
            status.setText("正在后台追踪，使用 " + anchors.size() + " 个锚点…");
            List<Anchor> captured = anchors;
            worker = new SwingWorker<List<TrackRow>, Void>() {
                @Override
                protected List<TrackRow> doInBackground() throws Exception {
                    return runBridge(first, last, step, size, reach, captured);
                }

                @Override
                protected void done() {
                    run.setEnabled(true);
                    cancel.setEnabled(false);
                    if (isCancelled()) {
                        status.setText("已取消。");
                        return;
                    }
                    try {
                        rows = get();
                        for (TrackRow row : rows) model.addRow(new Object[] {
                                row.frame, row.x, row.y, row.status, row.reason});
                        long valid = rows.stream().filter(TrackRow::importable).count();
                        status.setText("预览 " + rows.size() + " 行，可导入 " + valid + " 个位置。点击行查看原视频，青色十字为预览位置。");
                        apply.setEnabled(valid > 0);
                    } catch (InterruptedException ex) {
                        Thread.currentThread().interrupt();
                    } catch (ExecutionException ex) {
                        status.setText("追踪失败。");
                        message(TrackingDialog.this, String.valueOf(ex.getCause().getMessage()));
                    }
                }
            };
            worker.execute();
        }

        private List<Anchor> snapshot(int first, int last) {
            List<Anchor> result = new ArrayList<>();
            for (int n = first; n <= last; n++) {
                Step current = mass.getStep(n);
                if (current instanceof PositionStep && (!mass.isAutofill() || mass.keyFrames.contains(n))) {
                    var point = ((PositionStep) current).getPosition();
                    result.add(new Anchor(n, point.getX(), point.getY()));
                }
            }
            return result;
        }

        private void importRows() {
            if (!stillCurrent() || mass.isLocked() || !video.getFilterStack().isEmpty()) {
                message(this, "视频、轨迹或锁定状态已改变，请重新运行追踪。");
                return;
            }
            List<Anchor> currentAnchors = snapshot(previewStart, previewEnd);
            if (!sameAnchors(anchors, currentAnchors)) {
                message(this, "预览期间质点标记已修改，请重新运行以使用最新修正点。");
                return;
            }
            int count = (int) rows.stream().filter(TrackRow::importable).count();
            if (count == 0) return;
            if (JOptionPane.showConfirmDialog(this,
                    "将 " + count + " 个位置导入“" + mass.getName() + "”？\n保留锚点，跳过低置信度和失踪帧。可一次撤销。",
                    "导入追踪结果", JOptionPane.OK_CANCEL_OPTION) != JOptionPane.OK_OPTION) return;
            XMLControlElement before = new XMLControlElement(mass);
            boolean autoRefresh = panel.isAutoRefresh();
            boolean oldUndo = mass.undoEnabled;
            boolean oldLoading = mass.loading;
            panel.setAutoRefresh(false);
            mass.undoEnabled = false;
            mass.loading = true;
            try {
                for (TrackRow row : rows) {
                    if (row.importable()) {
                        mass.autoMarkAt(row.frame, row.x, row.y);
                    }
                }
            } catch (RuntimeException failure) {
                before.loadObject(mass);
                message(this, "导入失败，已恢复原轨迹。" + failure.getMessage());
                return;
            } finally {
                mass.loading = oldLoading;
                mass.undoEnabled = oldUndo;
                panel.setAutoRefresh(autoRefresh);
                mass.updateDerivatives();
                mass.fireStepsChanged();
                panel.repaint();
            }
            Undo.postTrackEdit(mass, before);
            status.setText("已导入 " + count + " 个位置。可使用 Tracker 撤销。");
            apply.setEnabled(false);
        }

        private List<TrackRow> runBridge(int first, int last, int step, int size,
                int reach, List<Anchor> captured) throws Exception {
            String home = System.getProperty("tracker.enhanced.home", "native");
            File bridge = new File(home, "bridge/enhanced_track.py");
            if (!bridge.isFile()) throw new IllegalStateException("未找到追踪桥接脚本。请配置 tracker.enhanced.home。");
            String backend = System.getProperty("tracker.enhanced.backend", "");
            if (backend.isBlank()) throw new IllegalStateException("请配置 tracker.enhanced.backend 为包含 src/tracker_mcp 的目录。");
            Process running = new ProcessBuilder(System.getProperty("tracker.enhanced.python", "python"),
                    bridge.getAbsolutePath(), backend, videoPath, String.valueOf(first), String.valueOf(last),
                    String.valueOf(step), String.valueOf(size), String.valueOf(reach))
                    .redirectErrorStream(true).start();
            process = running;
            try {
                if (Thread.currentThread().isInterrupted()) throw new InterruptedException();
                try (var writer = new OutputStreamWriter(running.getOutputStream(), StandardCharsets.UTF_8)) {
                    for (Anchor anchor : captured) writer.write(anchor.frame + "\t" + anchor.x + "\t" + anchor.y + "\n");
                }
                List<TrackRow> result = new ArrayList<>();
                StringBuilder diagnostics = new StringBuilder();
                try (var reader = new BufferedReader(new InputStreamReader(running.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = reader.readLine()) != null) {
                        String[] cells = line.split("\t", -1);
                        if (cells.length == 5 && cells[0].matches("[0-9]+")) {
                            result.add(new TrackRow(Integer.parseInt(cells[0]), number(cells[1]), number(cells[2]), cells[3], cells[4]));
                        } else if (diagnostics.length() < 6000) diagnostics.append(line).append('\n');
                    }
                }
                if (running.waitFor() != 0) throw new IllegalStateException(diagnostics.toString().trim());
                return result;
            } finally {
                running.destroyForcibly();
                if (process == running) process = null;
            }
        }

        // Keep the transient marker out of VideoPanel's persisted and filtered drawable list.
        private final class PreviewMarker extends JComponent {
            TrackRow row;
            final Timer follow = new Timer(50, e -> updateLocation());

            private void updateLocation() {
                if (row == null || !row.valid() || !panel.isShowing() || panel.getFrameNumber() != row.frame) {
                    setVisible(false);
                    return;
                }
                Point local = new TPoint(row.x, row.y).getScreenPosition(panel);
                if (!panel.getVisibleRect().contains(local)) {
                    setVisible(false);
                    return;
                }
                Point point = SwingUtilities.convertPoint(panel, local, frame.getLayeredPane());
                setBounds(point.x - 12, point.y - 12, 25, 25);
                setVisible(true);
            }

            @Override public boolean contains(int x, int y) { return false; }

            @Override public void paintComponent(Graphics graphics) {
                Point point = new Point(12, 12);
                Color before = graphics.getColor();
                graphics.setColor(Color.BLACK);
                graphics.drawOval(point.x - 8, point.y - 8, 16, 16);
                graphics.setColor(Color.CYAN);
                graphics.drawOval(point.x - 7, point.y - 7, 14, 14);
                graphics.drawLine(point.x - 11, point.y, point.x + 11, point.y);
                graphics.drawLine(point.x, point.y - 11, point.x, point.y + 11);
                graphics.setColor(before);
            }
        }
    }

    private static boolean sameAnchors(List<Anchor> first, List<Anchor> second) {
        if (first.size() != second.size()) return false;
        for (int n = 0; n < first.size(); n++) {
            Anchor a = first.get(n), b = second.get(n);
            if (a.frame != b.frame || a.x != b.x || a.y != b.y) return false;
        }
        return true;
    }

    private static JSpinner spinner(int value, int min, int max, int step) {
        return new JSpinner(new SpinnerNumberModel(value, min, max, step));
    }

    private static void addField(JPanel panel, String label, JSpinner field) {
        panel.add(new JLabel(label));
        panel.add(field);
    }

    private static Double number(String value) {
        if (value.isEmpty()) return null;
        double result = Double.parseDouble(value);
        if (!Double.isFinite(result)) throw new IllegalArgumentException("追踪结果包含无效坐标。");
        return result;
    }

    private static final class Anchor {
        final int frame;
        final double x, y;
        Anchor(int frame, double x, double y) {
            this.frame = frame;
            this.x = x;
            this.y = y;
        }
    }

    private static final class TrackRow {
        final int frame;
        final Double x, y;
        final String status, reason;
        TrackRow(int frame, Double x, Double y, String status, String reason) {
            this.frame = frame;
            this.x = x;
            this.y = y;
            this.status = status;
            this.reason = reason;
        }
        boolean valid() { return x != null && y != null; }
        boolean importable() { return valid() && "tracked".equals(status); }
    }
}
