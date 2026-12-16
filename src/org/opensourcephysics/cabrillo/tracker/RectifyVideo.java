package org.opensourcephysics.cabrillo.tracker;

import java.awt.*;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.awt.image.BufferedImage;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutionException;
import java.util.stream.Collectors;
import javax.swing.*;
import org.opensourcephysics.media.core.Video;

/** Fixed camera and plane correction. Always create a separate, time-preserving video. */
final class RectifyVideo extends JPanel {
    private final BufferedImage image;
    private final List<Point> corners = new ArrayList<>();
    private final Rectangle area = new Rectangle();
    private final JSpinner columns = new JSpinner(new SpinnerNumberModel(7, 3, 80, 1));
    private final JSpinner rows = new JSpinner(new SpinnerNumberModel(5, 3, 80, 1));
    private final JTextField width = new JTextField("4", 5);
    private final JTextField height = new JTextField("3", 5);
    private File[] boards = new File[0];

    static void open(TFrame frame) {
        TrackerPanel panel = frame.getSelectedPanel();
        Video video = panel == null ? null : panel.getVideo();
        if (video == null || !(video.getProperty("absolutePath") instanceof String path)
                || !new File(path).isFile() || !video.getFilterStack().isEmpty()) {
            JOptionPane.showMessageDialog(frame, "请打开本地视频并关闭画面滤镜，再做几何校正。");
            return;
        }
        panel.getPlayer().stop();
        if (video.getImage() == null || video.getFrameNumber() != panel.getFrameNumber()) {
            JOptionPane.showMessageDialog(frame, "请等当前帧载入后重试。");
            return;
        }
        new RectifyVideo(video.getImage()).edit(frame, new File(path));
    }

    RectifyVideo(BufferedImage source) {
        image = new BufferedImage(source.getWidth(), source.getHeight(), BufferedImage.TYPE_INT_RGB);
        Graphics2D g = image.createGraphics();
        g.drawImage(source, 0, 0, null);
        g.dispose();
        setBackground(new Color(0x182736));
        setPreferredSize(new Dimension(790, 420));
        setCursor(Cursor.getPredefinedCursor(Cursor.CROSSHAIR_CURSOR));
        setToolTipText("单击左上、右上、右下、左下四角，右键退回上一个点。仅做镜头校正时请留空。");
        addMouseListener(new MouseAdapter() {
            @Override public void mousePressed(MouseEvent e) {
                if (SwingUtilities.isRightMouseButton(e)) {
                    if (!corners.isEmpty()) corners.removeLast();
                } else if (area.contains(e.getPoint()) && corners.size() < 4) {
                    corners.add(new Point((int) ((e.getX() - area.x) * (double) image.getWidth() / area.width),
                            (int) ((e.getY() - area.y) * (double) image.getHeight() / area.height)));
                }
                repaint();
            }
        });
    }

    @Override protected void paintComponent(Graphics graphics) {
        super.paintComponent(graphics);
        double scale = Math.min((double) getWidth() / image.getWidth(), (double) getHeight() / image.getHeight());
        int w = (int) Math.round(image.getWidth() * scale), h = (int) Math.round(image.getHeight() * scale);
        area.setBounds((getWidth() - w) / 2, (getHeight() - h) / 2, w, h);
        Graphics2D g = (Graphics2D) graphics.create();
        g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
        g.drawImage(image, area.x, area.y, w, h, null);
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
        g.setStroke(new BasicStroke(2));
        g.setColor(new Color(0x39F2D7));
        Polygon outline = new Polygon();
        for (Point p : corners) {
            int x = area.x + (int) Math.round(p.x * scale), y = area.y + (int) Math.round(p.y * scale);
            outline.addPoint(x, y);
            g.fillOval(x - 4, y - 4, 9, 9);
            g.drawString(String.valueOf(outline.npoints), x + 6, y - 6);
        }
        if (corners.size() == 4) g.drawPolygon(outline);
        else g.drawPolyline(outline.xpoints, outline.ypoints, outline.npoints);
        g.dispose();
    }

    private void edit(TFrame frame, File source) {
        JPanel editor = new JPanel(new BorderLayout(8, 8));
        editor.add(new JLabel("固定机位  ·  依次点击同一平面矩形的左上、右上、右下、左下角。将裁出矩形内的画面。"), BorderLayout.NORTH);
        editor.add(this);
        JPanel inputs = new JPanel(new GridLayout(2, 1));
        JPanel plane = new JPanel(new FlowLayout(FlowLayout.LEFT));
        plane.add(new JLabel("矩形实际宽度"));
        plane.add(width);
        plane.add(new JLabel("高度"));
        plane.add(height);
        width.setToolTipText("宽与高使用相同单位，决定校正后画面的宽高比。打开副本后再设置比例尺。");
        height.setToolTipText(width.getToolTipText());
        JButton reset = new JButton("清除四角");
        reset.setToolTipText("清空所有角点。只做镜头畸变校正时可直接选择下方的照片。");
        reset.addActionListener(e -> { corners.clear(); repaint(); });
        plane.add(reset);
        plane.add(new JLabel("右键退一点  ·  校正后需重新定标"));
        inputs.add(plane);
        JButton choose = new JButton("选择棋盘格照片");
        choose.setToolTipText("至少三张不同倾角、相同镜头和分辨率的完整棋盘格照片。可与四角校正同时使用。");
        choose.addActionListener(event -> {
            JFileChooser chooser = new JFileChooser(source.getParentFile());
            chooser.setMultiSelectionEnabled(true);
            if (chooser.showOpenDialog(this) == JFileChooser.APPROVE_OPTION) {
                boards = chooser.getSelectedFiles();
                choose.setText("已选 " + boards.length + " 张照片");
            }
        });
        JPanel lens = new JPanel(new FlowLayout(FlowLayout.LEFT));
        lens.add(choose);
        lens.add(new JLabel("内角点列数"));
        lens.add(columns);
        lens.add(new JLabel("行数"));
        lens.add(rows);
        columns.setToolTipText("只数棋盘格内部的交叉点。如 8 列方格应填 7。");
        rows.setToolTipText("只数棋盘格内部的交叉点。如 6 行方格应填 5。");
        JButton clear = new JButton("移除照片");
        clear.setToolTipText("取消本次镜头标定，保留四角透视校正设置。");
        clear.addActionListener(e -> { boards = new File[0]; choose.setText("选择棋盘格照片"); });
        lens.add(clear);
        inputs.add(lens);
        editor.add(inputs, BorderLayout.SOUTH);
        while (JOptionPane.showConfirmDialog(frame, editor, "镜头与透视校正 · 另存视频", JOptionPane.OK_CANCEL_OPTION,
                JOptionPane.PLAIN_MESSAGE) == JOptionPane.OK_OPTION) {
            if (corners.size() != 0 && corners.size() != 4 || boards.length > 0 && boards.length < 3
                    || corners.isEmpty() && boards.length == 0) {
                JOptionPane.showMessageDialog(frame, "请完整选择四个角点，或提供至少三张棋盘格照片。两项可同时使用。");
                continue;
            }
            double ratio = 1;
            try {
                columns.commitEdit();
                rows.commitEdit();
                if (!corners.isEmpty()) {
                    double w = Double.parseDouble(width.getText().trim());
                    double h = Double.parseDouble(height.getText().trim());
                    ratio = w / h;
                    if (!(w > 0 && h > 0 && ratio >= .01 && ratio <= 100)) throw new NumberFormatException();
                }
            } catch (NumberFormatException | java.text.ParseException invalid) {
                JOptionPane.showMessageDialog(frame, "请检查矩形宽高及棋盘格内角点数量。");
                continue;
            }
            JFileChooser target = new JFileChooser(source.getParentFile());
            target.setSelectedFile(new File(source.getParentFile(), source.getName() + "-校正.mp4"));
            if (target.showSaveDialog(frame) != JFileChooser.APPROVE_OPTION) continue;
            Path output = target.getSelectedFile().toPath();
            if (Files.exists(output) || !output.toString().toLowerCase(java.util.Locale.ROOT).endsWith(".mp4")) {
                JOptionPane.showMessageDialog(frame, "请选择新的 .mp4 文件名。");
                continue;
            }
            convert(frame, source, output, ratio);
            return;
        }
    }

    private void convert(TFrame frame, File source, Path output, double ratio) {
        JDialog progress = new JDialog(frame, "生成校正视频", false);
        progress.setDefaultCloseOperation(JDialog.DO_NOTHING_ON_CLOSE);
        JPanel body = new JPanel(new BorderLayout(12, 12));
        body.setBorder(BorderFactory.createEmptyBorder(18, 22, 18, 22));
        JLabel status = new JLabel("正在计算镜头与平面映射…");
        JProgressBar bar = new JProgressBar();
        bar.setIndeterminate(true);
        JButton cancel = new JButton("取消生成");
        cancel.setToolTipText("停止校正并丢弃尚未完成的副本。");
        body.add(status, BorderLayout.NORTH);
        body.add(bar);
        body.add(cancel, BorderLayout.EAST);
        progress.setContentPane(body);
        progress.pack();
        progress.setLocationRelativeTo(frame);
        String cornersArg = corners.stream().map(p -> p.x + "," + p.y).collect(Collectors.joining(","));
        List<String> options = new ArrayList<>(List.of("" + image.getWidth(), "" + image.getHeight(),
                columns.getValue().toString(), rows.getValue().toString(), "" + ratio, cornersArg));
        for (File board : boards) options.add(board.getAbsolutePath());
        SwingWorker<String, String> task = new SwingWorker<>() {
            @Override protected String doInBackground() throws Exception {
                Path temp = Files.createTempDirectory(output.getParent(), ".rectify-");
                try {
                    Path script = Path.of(System.getProperty("tracker.enhanced.home"), "bridge", "rectify_video.py");
                    List<String> command = new ArrayList<>(List.of(System.getProperty("tracker.enhanced.python", "python"),
                            script.toString(), temp.toString()));
                    command.addAll(options);
                    String report = runCommand(command, temp);
                    publish("正在生成 H.264 视频副本…");
                    Path video = temp.resolve("result.mp4");
                    runCommand(List.of(CompatibleVideo.toolPath("ffmpeg"), "-nostdin", "-loglevel", "error",
                            "-i", source.getAbsolutePath(), "-i", temp.resolve("x.png").toString(), "-i", temp.resolve("y.png").toString(),
                            "-filter_complex", "[0:v:0][1:v][2:v]remap,format=yuv420p[v]", "-map", "[v]", "-an",
                            "-c:v", "libx264", "-bf", "0", "-crf", "16", "-fps_mode", "passthrough", "-enc_time_base", "demux", video.toString()), temp);
                    if (!isCancelled()) Files.move(video, output);
                    return report;
                } finally {
                    for (String name : List.of("result.mp4", "log.txt", "x.png", "y.png")) Files.deleteIfExists(temp.resolve(name));
                    Files.deleteIfExists(temp);
                }
            }
            private String runCommand(List<String> command, Path temp) throws Exception {
                if (isCancelled()) throw new InterruptedException();
                Path log = temp.resolve("log.txt");
                Process process = new ProcessBuilder(command).redirectErrorStream(true).redirectOutput(log.toFile()).start();
                try {
                    int result = process.waitFor();
                    String message = Files.readString(log, StandardCharsets.UTF_8).trim();
                    if (result != 0) throw new IOException(message.isBlank() ? "无法生成校正视频。" : message);
                    return message;
                } finally {
                    if (process.isAlive()) process.destroyForcibly().waitFor();
                }
            }
            @Override protected void process(List<String> values) { status.setText(values.getLast()); }
            @Override protected void done() {
                progress.dispose();
                if (isCancelled()) return;
                try {
                    String report = get();
                    TrackerPanel panel = new TrackerPanel(frame);
                    frame.addTab(panel, TFrame.ADD_SELECT | TFrame.ADD_REFRESH, () ->
                            TrackerIO.importVideo(output.toString(), panel, () ->
                                    JOptionPane.showMessageDialog(frame, report + "\n已生成无声副本，请在新画面重新定标。\n" + output)));
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                } catch (ExecutionException ex) {
                    JOptionPane.showMessageDialog(frame, ex.getCause().getMessage(), "校正失败", JOptionPane.ERROR_MESSAGE);
                }
            }
        };
        cancel.addActionListener(e -> task.cancel(true));
        task.execute();
        progress.setVisible(true);
    }
}
