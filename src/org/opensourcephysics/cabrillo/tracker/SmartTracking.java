package org.opensourcephysics.cabrillo.tracker;

import java.awt.BorderLayout;
import java.awt.Dimension;
import java.awt.FlowLayout;
import java.awt.Color;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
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
import javax.swing.JComboBox;
import javax.swing.JCheckBox;
import javax.swing.BoxLayout;
import javax.swing.ListSelectionModel;
import javax.swing.table.DefaultTableCellRenderer;
import java.text.ParseException;
import java.util.Set;
import java.util.HashSet;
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
        private final JComboBox<String> anchorMode = new JComboBox<>(new String[] {"仅用起始点", "全部已有标记"});
        private final JComboBox<String> method = new JComboBox<>(new String[] {"通用 · 旋转模板与光流", "双臂转杆 · 韦氏摆"});
        private final JCheckBox replace = new JCheckBox("允许更新旧点");
        private final JLabel guidance = new JLabel();
        private final JButton fromHere = new JButton("从当前帧开始");
        private final JButton run = new JButton("开始追踪");
        private final JButton apply = new JButton("导入可信点");
        private final JButton issue = new JButton("下一处疑点");
        private final JButton cancel = new JButton("取消运行");
        private final JLabel status = new JLabel("默认仅使用起始点，避免将旧追踪结果误当人工修正。");
        private final DefaultTableModel model = new DefaultTableModel(
                new Object[] {"帧", "X / px", "Y / px", "状态", "原因"}, 0) {
            @Override
            public Class<?> getColumnClass(int col) {
                if (col == 0) return Integer.class;
                if (col == 1 || col == 2) return Double.class;
                return String.class;
            }
            @Override public boolean isCellEditable(int row, int column) { return false; }
        };
        private final JTable table = new JTable(model);
        private SwingWorker<List<TrackRow>, Void> worker;
        private volatile Process process;
        private List<TrackRow> rows = List.of();
        private List<Anchor> anchors = List.of();
        private final PreviewMarker previewMarker = new PreviewMarker();
        private final ReviewImage reviewImage = new ReviewImage();
        private final JLabel reviewCaption = new JLabel("单击表格中的帧查看位置", JLabel.CENTER);
        private int previewStart, previewEnd;
        private final Set<Integer> existing = new HashSet<>();
        private boolean previewReplace;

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
            int lower = clip.getStartFrameNumber();
            int upper = Math.min(maximum, clip.getLastFrameNumber());
            int initial = lower;
            for (int n = lower; n <= upper; n += clip.getStepSize()) {
                if (marked(n)) { initial = n; break; }
            }
            start = spinner(initial, lower, upper, clip.getStepSize());
            end = spinner(Math.min(initial + 5000, upper), lower, upper, clip.getStepSize());
            stride = spinner(Math.min(100, clip.getStepSize()), 1, 100, 1);
            JPanel settings = new JPanel();
            settings.setLayout(new BoxLayout(settings, BoxLayout.Y_AXIS));
            settings.setBorder(BorderFactory.createEmptyBorder(8, 12, 6, 12));
            JPanel modes = new JPanel(new FlowLayout(FlowLayout.LEFT, 8, 4));
            modes.add(new JLabel("追踪方法"));
            modes.add(method);
            modes.add(new JLabel("修正依据"));
            modes.add(anchorMode);
            modes.add(replace);
            method.setToolTipText("<html>一般物体用通用模式。深色圆心、两侧杆身清晰且背景较亮时选双臂转杆。<br>请从圆心附近的接合点开始，两臂遮挡后需要重新打点。</html>");
            anchorMode.setToolTipText("仅用起始点重新计算，或将区间内全部已标记的位置作为人工修正。两种方式都默认保护旧点。");
            replace.setToolTipText("仅在起始点模式下可用。导入时会覆盖有可信新位置的历史点，保留起始点、疑点和区间外的标记。可撤销。");
            anchorMode.addActionListener(e -> {
                replace.setEnabled(anchorMode.getSelectedIndex() == 0);
                if (!replace.isEnabled()) replace.setSelected(false);
            });
            fromHere.setToolTipText("先在原生视频中定位、补点，再将当前帧设为新起点。");
            fromHere.addActionListener(e -> {
                int n = panel.getFrameNumber();
                if (n >= lower && n <= upper) start.setValue(n);
            });
            modes.add(fromHere);
            settings.add(modes);
            JPanel parameters = new JPanel(new FlowLayout(FlowLayout.LEFT, 8, 4));
            addField(parameters, "起始帧", start);
            addField(parameters, "结束帧", end);
            addField(parameters, "帧步长", stride);
            addField(parameters, "模板边长", patch);
            addField(parameters, "搜索半径 / px", radius);
            start.setToolTipText("源视频帧号从 0 开始。起始帧需要有一个真实标记，默认选片段内第一个标记。");
            end.setToolTipText("包含结束帧。通用模式最多 5001 帧，双臂转杆最多 20000 帧。");
            stride.setToolTipText("每隔多少个视频帧保留一个点。程序仍逐帧估计运动，疑点会单独列出。");
            patch.setToolTipText("匹配区域边长，单位为像素。使用 7 至 151 的奇数，尽量让目标纹理占满区域。");
            radius.setToolTipText("相对于预测位置的最大搜索距离。快速运动可适当增大，背景相似时可缩小。");
            settings.add(parameters);
            guidance.setBorder(BorderFactory.createEmptyBorder(4, 8, 5, 8));
            guidance.setForeground(new Color(0x375066));
            settings.add(guidance);
            updateGuidance();
            anchorMode.addActionListener(e -> updateGuidance());
            method.addActionListener(e -> {
                updateGuidance();
                boolean rotor = method.getSelectedIndex() == 1;
                patch.setEnabled(!rotor);
                radius.setEnabled(!rotor);
                int first = (Integer) start.getValue();
                int limit = first + (rotor ? 19999 : 5000);
                if ((Integer) end.getValue() == first + 5000 || (Integer) end.getValue() > limit)
                    end.setValue(Math.min(limit, upper));
            });
            for (JSpinner parameter : List.of(start, end, stride, patch, radius)) {
                parameter.addChangeListener(e -> invalidatePreview());
                ((JSpinner.DefaultEditor) parameter.getEditor()).getTextField().setToolTipText(parameter.getToolTipText());
            }
            replace.addItemListener(e -> invalidatePreview());
            table.setAutoCreateRowSorter(true);
            table.setRowHeight(28);
            table.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);
            table.setToolTipText("单击一行定位视频帧，青色十字显示预览位置。待复核和未定位帧会跳过，重新捕获的位置请核对。");
            table.getColumnModel().getColumn(4).setPreferredWidth(260);
            table.getColumnModel().getColumn(3).setCellRenderer(new DefaultTableCellRenderer() {
                @Override public java.awt.Component getTableCellRendererComponent(JTable source, Object value,
                        boolean selected, boolean focus, int row, int column) {
                    super.getTableCellRendererComponent(source, value, selected, focus, row, column);
                    TrackRow result = rows.get(source.convertRowIndexToModel(row));
                    if (!selected) setForeground(result.flagged() ? new Color(0x9B4A05) : new Color(0x006E67));
                    return this;
                }
            });
            table.setDefaultRenderer(Double.class, new DefaultTableCellRenderer() {
                @Override protected void setValue(Object v) { setText(v == null ? "—" : String.format("%.2f", v)); }
            });
            table.setFillsViewportHeight(true);
            table.getSelectionModel().addListSelectionListener(event -> {
                int index = table.getSelectedRow();
                if (!event.getValueIsAdjusting() && index >= 0 && stillCurrent()) {
                    int row = table.convertRowIndexToModel(index);
                    int frameNumber = (Integer) model.getValueAt(row, 0);
                    previewMarker.row = rows.get(row);
                    reviewImage.refresh();
                    var currentClip = panel.getPlayer().getVideoClip();
                    panel.getPlayer().stop();
                    panel.getPlayer().setStepNumber(currentClip.frameToStep(frameNumber));
                    panel.repaint();
                }
            });
            JButton close = new JButton("关闭");
            JPanel actions = new JPanel(new FlowLayout(FlowLayout.RIGHT));
            close.setToolTipText("退出预览并停止后台追踪。已经导入的轨迹可在主窗口撤销。");
            run.setToolTipText("后台计算并列出预览，选择导入后才会写入轨迹。");
            cancel.setToolTipText("停止本次后台计算并丢弃未完成的预览。");
            apply.setToolTipText("写入预览中的可信位置，跳过待复核和未定位帧。整批导入可按 Ctrl+Z 撤销。");
            issue.setToolTipText("循环定位下一段待复核、未定位或重新捕获的位置。可回到视频补点再追踪。");
            issue.setEnabled(false);
            issue.addActionListener(e -> nextIssue());
            run.putClientProperty("FlatLaf.style", "background: #006E67; foreground: #FFFFFF; hoverBackground: #005E58");
            actions.add(issue);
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
            add(settings, BorderLayout.NORTH);
            JPanel preview = new JPanel(new BorderLayout(0, 10));
            preview.setBorder(BorderFactory.createEmptyBorder(0, 6, 8, 14));
            preview.add(reviewImage, BorderLayout.CENTER);
            preview.add(reviewCaption, BorderLayout.SOUTH);
            JPanel results = new JPanel(new BorderLayout());
            results.add(new JScrollPane(table), BorderLayout.CENTER);
            results.add(preview, BorderLayout.EAST);
            add(results, BorderLayout.CENTER);
            add(footer, BorderLayout.SOUTH);
            setDefaultCloseOperation(DISPOSE_ON_CLOSE);
            setMinimumSize(new Dimension(850, 415));
            setSize(1010, 595);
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

        private void updateGuidance() {
            guidance.setText(method.getSelectedIndex() == 1
                    ? "选择圆心附近的接合点。两侧杆身都要清晰可见，遮挡后请在再次可见的帧补点重启。"
                    : anchorMode.getSelectedIndex() == 0
                    ? "先试追一小段。遇到快速转向、相似背景或跟丢时，在前后帧补点，改用“全部已有标记”。"
                    : "区间内每个旧点都会参与修正。先删除误标，再补上转向处、遮挡前后和末帧的标记。");
            invalidatePreview();
        }

        private void invalidatePreview() {
            if (rows.isEmpty()) return;
            apply.setEnabled(false);
            status.setText("设置已改变，表格为上一次结果。请重新开始追踪再导入。");
        }

        private void setRunning(boolean running) {
            for (JComponent control : List.of(start, end, stride, method, anchorMode, fromHere)) {
                control.setEnabled(!running);
            }
            replace.setEnabled(!running && anchorMode.getSelectedIndex() == 0);
            patch.setEnabled(!running && method.getSelectedIndex() == 0);
            radius.setEnabled(patch.isEnabled());
            run.setEnabled(!running);
            cancel.setEnabled(running);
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
            if (!stillCurrent() || mass.isLocked() || !video.getFilterStack().isEmpty()) {
                message(this, "视频或当前标签页已改变，请重新打开增强追踪。");
                return;
            }
            try {
                for (JSpinner field : List.of(start, end, stride, patch, radius)) field.commitEdit();
            } catch (ParseException invalid) {
                message(this, "请检查帧号、步长和匹配参数的取值范围。");
                return;
            }
            int first = (Integer) start.getValue();
            int last = (Integer) end.getValue();
            int step = (Integer) stride.getValue();
            int size = (Integer) patch.getValue();
            int reach = (Integer) radius.getValue();
            boolean rotor = method.getSelectedIndex() == 1;
            if (first > last || last - first > (rotor ? 19999 : 5000) || (!rotor && size % 2 == 0)) {
                message(this, rotor ? "双臂转杆每次最多处理 20000 帧。" : "请选择最多 5001 帧的有效范围，并使用奇数模板边长。");
                return;
            }
            List<Anchor> available = snapshot(first, last);
            boolean useAllMarks = anchorMode.getSelectedIndex() == 1;
            if (available.isEmpty() || available.get(0).frame != first) {
                message(this, "请在起始帧标记质点，再运行智能追踪。");
                return;
            }
            anchors = available;
            existing.clear();
            for (Anchor anchor : anchors) existing.add(anchor.frame);
            previewReplace = !useAllMarks && replace.isSelected();
            List<Anchor> captured = useAllMarks ? available : List.of(available.get(0));
            issue.setEnabled(false);
            table.clearSelection();
            previewMarker.row = null;
            reviewImage.refresh();
            previewStart = first;
            previewEnd = last;
            model.setRowCount(0);
            rows = List.of();
            apply.setEnabled(false);
            setRunning(true);
            status.setText("正在后台追踪，使用 " + captured.size() + " 个"
                    + (useAllMarks ? "已标记修正锚点" : "起始锚点") + "…");

            worker = new SwingWorker<List<TrackRow>, Void>() {
                @Override
                protected List<TrackRow> doInBackground() throws Exception {
                    return runBridge(first, last, step, size, reach, captured, rotor);
                }

                @Override
                protected void done() {
                    setRunning(false);
                    if (isCancelled()) {
                        status.setText("已取消。");
                        return;
                    }
                    try {
                        rows = get();
                        for (TrackRow row : rows) model.addRow(new Object[] {
                                row.frame, row.x, row.y, row.label(), row.explanation()});
                        long valid = rows.stream().filter(TrackingDialog.this::writable).count();
                        long flagged = rows.stream().filter(TrackRow::flagged).count();
                        issue.setEnabled(flagged > 0);
                        status.setText("预览 " + rows.size() + " 行    ·    可导入 " + valid + " 点    ·    疑点 " + flagged
                                + " 行    ·    " + (previewReplace ? "允许更新旧点" : "保护已有标记") + "    ·    单击行定位到视频");
                        apply.setEnabled(valid > 0);
                        if (!rows.isEmpty()) table.setRowSelectionInterval(0, 0);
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

        private boolean marked(int n) {
            return mass.getStep(n) instanceof PositionStep && (!mass.isAutofill() || mass.keyFrames.contains(n));
        }

        private boolean writable(TrackRow row) {
            return row.importable() && (previewReplace || !existing.contains(row.frame));
        }

        private void nextIssue() {
            int selected = table.getSelectedRow();
            int startIndex = selected < 0 ? -1 : table.convertRowIndexToModel(selected);
            for (int offset = 1; offset <= rows.size(); offset++) {
                int index = (startIndex + offset) % rows.size();
                if (!rows.get(index).flagged()) continue;
                if (index > 0 && rows.get(index).status.equals(rows.get(index - 1).status)
                        && rows.get(index).reason.equals(rows.get(index - 1).reason)) continue;
                int view = table.convertRowIndexToView(index);
                table.setRowSelectionInterval(view, view);
                table.scrollRectToVisible(table.getCellRect(view, 0, true));
                return;
            }
        }

        private List<Anchor> snapshot(int first, int last) {
            List<Anchor> result = new ArrayList<>();
            for (int n = first; n <= last; n++) {
                Step current = mass.getStep(n);
                if (marked(n)) {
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
            int count = (int) rows.stream().filter(this::writable).count();
            long overwritten = rows.stream().filter(this::writable).filter(row -> existing.contains(row.frame)).count();
            if (count == 0) return;
            if (JOptionPane.showConfirmDialog(this,
                    "将 " + count + " 个位置导入“" + mass.getName() + "”？其中更新 " + overwritten + " 个已有标记。\n保留锚点，跳过低置信度和失踪帧。可一次撤销。",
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
                    if (writable(row)) {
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
                int reach, List<Anchor> captured, boolean rotor) throws Exception {
            String home = System.getProperty("tracker.enhanced.home", "native");
            File bridge = new File(home, "bridge/enhanced_track.py");
            if (!bridge.isFile()) throw new IllegalStateException("未找到追踪桥接脚本。请配置 tracker.enhanced.home。");
            String backend = System.getProperty("tracker.enhanced.backend", "");
            if (backend.isBlank()) throw new IllegalStateException("请配置 tracker.enhanced.backend 为包含 src/tracker_mcp 的目录。");
            Process running = new ProcessBuilder(System.getProperty("tracker.enhanced.python", "python"),
                    bridge.getAbsolutePath(), backend, videoPath, String.valueOf(first), String.valueOf(last),
                    String.valueOf(step), String.valueOf(size), String.valueOf(reach), rotor ? "rotor" : "adaptive")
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

        /** Draw the source frame only when the asynchronous video seek has caught up. */
        private final class ReviewImage extends JComponent {
            private TrackRow displayed;
            private boolean ready;

            ReviewImage() {
                setPreferredSize(new Dimension(254, 230));
                setToolTipText("青色十字为预览位置，画面来自当前视频。未定位帧显示整幅画面，可在主窗口修正后重跑。");
            }

            void refresh() {
                TrackRow row = previewMarker.row;
                boolean loaded = row != null && stillCurrent() && video.getFrameNumber() == row.frame
                        && panel.getFrameNumber() == row.frame && video.getImage() != null;
                if (displayed == row && ready == loaded) return;
                displayed = row;
                ready = loaded;
                reviewCaption.setText(row == null ? "单击表格中的帧查看位置"
                        : "第 " + row.frame + " 帧  ·  " + (loaded ? row.label() : "等待视频定位"));
                repaint();
            }

            @Override protected void paintComponent(Graphics g) {
                int w = getWidth(), h = getHeight();
                g.setColor(new Color(0x192936));
                g.fillRect(0, 0, w, h);
                if (!ready || displayed == null || video.getFrameNumber() != displayed.frame) return;
                BufferedImage image = video.getImage();
                if (image == null) return;
                double scale = Math.min((double) w / image.getWidth(), (double) h / image.getHeight());
                double cx = image.getWidth() / 2.0, cy = image.getHeight() / 2.0;
                if (displayed.valid()) {
                    scale = Math.max(scale, Math.min(w, h) / 110.0);
                    cx = displayed.x;
                    cy = displayed.y;
                }
                Graphics2D draw = (Graphics2D) g.create();
                draw.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
                draw.translate(w / 2, h / 2);
                draw.drawImage(image, (int) Math.round(-cx * scale), (int) Math.round(-cy * scale),
                        (int) Math.round(image.getWidth() * scale), (int) Math.round(image.getHeight() * scale), null);
                if (displayed.valid()) {
                    draw.setColor(Color.BLACK);
                    draw.setStroke(new java.awt.BasicStroke(3));
                    cross(draw);
                    draw.setColor(Color.CYAN);
                    draw.setStroke(new java.awt.BasicStroke(1));
                    cross(draw);
                }
                draw.dispose();
            }

            private void cross(Graphics2D g) {
                g.drawOval(-10, -10, 20, 20);
                g.drawLine(-16, 0, 16, 0);
                g.drawLine(0, -16, 0, 16);
            }
        }

        // Keep the transient marker out of VideoPanel's persisted and filtered drawable list.
        private final class PreviewMarker extends JComponent {
            TrackRow row;
            final Timer follow = new Timer(50, e -> updateLocation());

            private void updateLocation() {
                reviewImage.refresh();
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
        boolean flagged() { return "lost".equals(status) || "review".equals(status) || "reacquired".equals(reason); }
        String label() {
            return switch (status) {
                case "anchor" -> "锚点";
                case "tracked" -> "已定位";
                case "review" -> "待复核";
                default -> "未定位";
            };
        }
        String explanation() {
            return switch (reason) {
                case "manual_anchor" -> "已标记的参考位置";
                case "rotor_unresolved" -> "双臂或圆心不清晰，请在再次可见时补点";
                case "outside_image" -> "目标移出画面";
                case "ambiguous_match" -> "附近有多个相似目标";
                case "appearance_drift" -> "与起始外观偏差过大";
                case "forward_backward_error_high" -> "反向追踪未回到上一个位置";
                case "template_texture_low" -> "参考区域纹理不足";
                case "template_similarity_low" -> "附近未找到相似图案";
                case "stationary_candidate" -> "可能锁定了静止背景";
                case "motion_conflict", "motion_uncertain" -> "运动预测与画面不符，请补点";
                case "reacquisition_unverified" -> "遮挡后尚无法确认目标";
                case "reacquired" -> "已重新捕获，建议检查";
                default -> reason;
            };
        }
        boolean valid() { return x != null && y != null; }
        boolean importable() { return valid() && "tracked".equals(status); }
    }
}
