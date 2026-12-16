package org.opensourcephysics.cabrillo.tracker;

import java.awt.BorderLayout;
import java.awt.event.WindowAdapter;
import java.awt.event.WindowEvent;
import java.awt.geom.Point2D;
import java.io.IOException;
import java.lang.ref.WeakReference;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.FileTime;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

import javax.swing.BorderFactory;
import javax.swing.JCheckBox;
import javax.swing.JDialog;
import javax.swing.JLabel;
import javax.swing.JPanel;
import javax.swing.SwingUtilities;
import javax.swing.Timer;
import javax.swing.JButton;
import javax.swing.JComboBox;
import javax.swing.JFileChooser;
import javax.swing.JScrollPane;
import javax.swing.JTextArea;
import javax.swing.BoxLayout;
import java.awt.FlowLayout;
import java.awt.Font;
import java.awt.Toolkit;
import java.awt.datatransfer.StringSelection;

import org.opensourcephysics.media.core.TPoint;
import org.opensourcephysics.media.core.VideoClip;
import org.opensourcephysics.media.core.VideoPlayer;

/** Local mailbox for the companion tracker_mcp.live client. Only the EDT touches Tracker. */
public final class AgentLink extends WindowAdapter {
    private static final String KEY = AgentLink.class.getName();
    private static final Pattern MESSAGE = Pattern.compile("[0-9a-f]{32}\\.(req|tmp|json|part)");
    private static final Path ROOT = Path.of(System.getenv().getOrDefault("LOCALAPPDATA",
            System.getProperty("user.home")), "Tracker-MCP", "live-v1");
    private static final Path DISABLED = ROOT.resolve("disabled");
    private final Path directory = ROOT.resolve(id());
    private final Path ready = directory.resolve("ready");
    private final TFrame frame;
    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor(task -> {
        Thread thread = new Thread(task, "Tracker MCP");
        thread.setDaemon(true);
        return thread;
    });
    private volatile boolean enabled;
    private volatile boolean closed;
    private volatile String status = "正在检查连接…";
    private volatile String lastCall = "尚未收到请求";
    private long lastHeartbeat;
    private WeakReference<TrackerPanel> current = new WeakReference<>(null);
    private String tabId;
    private JDialog dialog;

    private static String id() {
        return UUID.randomUUID().toString().replace("-", "");
    }

    public static void install(TFrame frame) {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> install(frame));
            return;
        }
        if (frame.getRootPane().getClientProperty(KEY) == null) {
            frame.getRootPane().putClientProperty(KEY, new AgentLink(frame));
        }
    }

    public static void open(TFrame frame) {
        if (!SwingUtilities.isEventDispatchThread()) {
            SwingUtilities.invokeLater(() -> open(frame));
            return;
        }
        install(frame);
        ((AgentLink) frame.getRootPane().getClientProperty(KEY)).showDialog();
    }

    private AgentLink(TFrame frame) {
        this.frame = frame;
        frame.addWindowListener(this);
        worker.scheduleWithFixedDelay(this::poll, 0, 150, TimeUnit.MILLISECONDS);
    }

    private void showDialog() {
        if (dialog != null && dialog.isDisplayable()) {
            dialog.toFront();
            return;
        }
        dialog = new JDialog(frame, "本机 MCP 连接", false);
        dialog.setDefaultCloseOperation(JDialog.DISPOSE_ON_CLOSE);
        JPanel panel = new JPanel(new BorderLayout(0, 14));
        panel.setBorder(BorderFactory.createEmptyBorder(18, 22, 18, 22));
        JCheckBox toggle = new JCheckBox("允许本机助手连接 Tracker（所有窗口）", enabled);
        toggle.setToolTipText("控制本机实时连接。关闭后仍可通过独立 MCP 服务处理获准目录中的文件。");
        JPanel guide = new JPanel();
        guide.setLayout(new BoxLayout(guide, BoxLayout.Y_AXIS));
        guide.add(new JLabel("<html>实时连接可读取最近活动窗口的未保存标记、暂停、跳帧和选轨。<br>选择允许助手读写的实验文件夹，复制配置并合并到客户端。已有同名服务时请更新该项。</html>"));
        JPanel actions = new JPanel(new FlowLayout(FlowLayout.LEFT, 8, 8));
        JButton choose = new JButton("选择实验文件夹");
        choose.setToolTipText("指定 MCP 文件工具读入视频、工程和写出新文件的目录，包含其子目录。");
        JComboBox<String> format = new JComboBox<>(new String[] {"Codex · TOML", "Claude Desktop · JSON"});
        format.setToolTipText("Codex 使用用户目录中的 .codex/config.toml，Claude Desktop 使用 claude_desktop_config.json。");
        JButton copy = new JButton("复制配置");
        copy.setToolTipText("复制下方配置到剪贴板，粘贴至客户端后重新加载 MCP 服务。");
        copy.setEnabled(false);
        actions.add(choose);
        actions.add(format);
        actions.add(copy);
        actions.setAlignmentX(0);
        guide.add(actions);
        JTextArea config = new JTextArea(10, 66);
        config.setFont(new Font(Font.MONOSPACED, Font.PLAIN, 13));
        config.setEditable(false);
        config.setText("选择文件夹后，将在此生成带有本机路径的配置。");
        JScrollPane scroll = new JScrollPane(config);
        scroll.setAlignmentX(0);
        guide.add(scroll);
        guide.add(new JLabel("<html><br>重启客户端后，请助手调用 list_tracker_roots 检查目录，<br>再调用 get_tracker_live_state 核对当前实验名称、帧号和轨迹。</html>"));
        JFileChooser chooser = new JFileChooser();
        String[] selectedRoot = new String[1];
        chooser.setFileSelectionMode(JFileChooser.DIRECTORIES_ONLY);
        Runnable update = () -> {
            String python = System.getProperty("tracker.enhanced.python", "python");
            config.setText(configuration(python, selectedRoot[0], format.getSelectedIndex() == 1));
            config.setCaretPosition(0);
            copy.setText("复制配置");
            copy.setEnabled(true);
        };
        choose.addActionListener(event -> {
            if (chooser.showOpenDialog(dialog) == JFileChooser.APPROVE_OPTION) {
                if (chooser.getSelectedFile().getPath().contains(";")) {
                    javax.swing.JOptionPane.showMessageDialog(dialog, "分号用于分隔多个目录，请选择路径中不含分号的文件夹。");
                    return;
                }
                selectedRoot[0] = chooser.getSelectedFile().getAbsolutePath();
                update.run();
            }
        });
        format.addActionListener(event -> { if (copy.isEnabled()) update.run(); });
        copy.addActionListener(event -> {
            try {
                Toolkit.getDefaultToolkit().getSystemClipboard().setContents(new StringSelection(config.getText()), null);
                copy.setText("已复制");
            } catch (IllegalStateException busy) {
                config.selectAll();
                config.requestFocusInWindow();
                copy.setText("请按 Ctrl+C");
            }
        });
        JLabel info = new JLabel(status + "  ·  " + lastCall);
        toggle.addActionListener(event -> {
            boolean allow = toggle.isSelected();
            if (!allow) enabled = false;
            toggle.setEnabled(false);
            worker.execute(() -> {
                try {
                    Files.createDirectories(ROOT);
                    if (allow) Files.deleteIfExists(DISABLED);
                    else Files.writeString(DISABLED, "");
                    lastHeartbeat = 0;
                    poll();
                } catch (IOException ex) {
                    status = "无法保存设置，请检查用户目录权限";
                } finally {
                    SwingUtilities.invokeLater(() -> toggle.setEnabled(true));
                }
            });
        });
        panel.add(toggle, BorderLayout.NORTH);
        panel.add(guide, BorderLayout.CENTER);
        panel.add(info, BorderLayout.SOUTH);
        Timer refresh = new Timer(400, event -> {
            if (toggle.isEnabled()) toggle.setSelected(enabled);
            info.setText(status + "  ·  " + lastCall);
        });
        dialog.addWindowListener(new WindowAdapter() {
            @Override public void windowClosed(WindowEvent event) { refresh.stop(); }
        });
        dialog.setContentPane(panel);
        dialog.pack();
        dialog.setLocationRelativeTo(frame);
        dialog.setVisible(true);
        refresh.start();
    }

    static String configuration(String python, String folder, boolean json) {
        String command = python.replace('\\', '/');
        String root = folder.replace('\\', '/');
        if (json) return """
                {
                  "mcpServers": {
                    "tracker-video": {
                      "command": "%s",
                      "args": ["-m", "tracker_mcp.server"],
                      "env": {"PYTHONUTF8": "1", "TRACKER_MCP_ALLOWED_ROOTS": "%s"}
                    }
                  }
                }
                """.formatted(command, root);
        return """
                [mcp_servers.tracker-video]
                command = "%s"
                args = ["-m", "tracker_mcp.server"]

                [mcp_servers.tracker-video.env]
                PYTHONUTF8 = "1"
                TRACKER_MCP_ALLOWED_ROOTS = "%s"
                """.formatted(command, root);
    }

    @Override public void windowActivated(WindowEvent event) {
        if (!closed) worker.execute(() -> {
            try {
                if (enabled) Files.writeString(directory.resolve("active"), "");
            } catch (IOException ex) {
                lastHeartbeat = 0;
            }
        });
    }

    @Override public void windowClosed(WindowEvent event) {
        if (closed) return;
        closed = true;
        worker.execute(() -> {
            try {
                withdraw();
            } catch (IOException ignored) {
                // The client also ignores old heartbeats after an abrupt shutdown.
            }
        });
        worker.shutdown();
    }

    private void withdraw() throws IOException {
        enabled = false;
        if (!Files.exists(directory)) return;
        Files.deleteIfExists(ready);
        Files.deleteIfExists(directory.resolve("active"));
        try (var files = Files.newDirectoryStream(directory)) {
            for (Path file : files) {
                if (MESSAGE.matcher(file.getFileName().toString()).matches()) Files.deleteIfExists(file);
            }
        }
        Files.deleteIfExists(directory);
    }

    private void poll() {
        if (closed) return;
        long now = System.currentTimeMillis();
        try {
            if (Math.abs(now - lastHeartbeat) >= 1000) {
                lastHeartbeat = now;
                if (Files.exists(DISABLED)) {
                    withdraw();
                    status = "连接已关闭";
                    return;
                }
                if (!enabled || !Files.exists(ready)) {
                    Files.createDirectories(directory);
                    Files.writeString(directory.resolve("active"), "");
                    Files.writeString(ready, "");
                } else {
                    Files.setLastModifiedTime(ready, FileTime.fromMillis(now));
                }
                enabled = true;
                status = "本机连接已启用";
            }
            if (!enabled) return;
            try (var files = Files.newDirectoryStream(directory)) {
                for (Path file : files) {
                    String name = file.getFileName().toString();
                    if (!MESSAGE.matcher(name).matches() || !Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)) continue;
                    if (name.endsWith(".req")) {
                        if (Files.exists(DISABLED) || !enabled || closed) return;
                        process(file, name.substring(0, 32));
                    } else if (now - Files.getLastModifiedTime(file).toMillis() > 15000) {
                        Files.deleteIfExists(file);
                    }
                }
            }
        } catch (IOException | RuntimeException ex) {
            status = "本机连接暂不可用，正在重试";
        }
    }

    private void process(Path file, String name) throws IOException {
        byte[] bytes;
        try (var stream = Files.newInputStream(file, LinkOption.NOFOLLOW_LINKS)) {
            bytes = stream.readNBytes(193);
        }
        if (!Files.deleteIfExists(file) || bytes.length > 192) return;
        String[] fields = new String(bytes, StandardCharsets.US_ASCII).split(" ");
        if (fields.length < 2 || !fields[0].matches("[0-9]{13}")) return;
        long deadline = Long.parseLong(fields[0]);
        long remaining = deadline - System.currentTimeMillis();
        if (remaining <= 0 || remaining > 6000) return;
        CompletableFuture<Map<String, Object>> job = new CompletableFuture<>();
        SwingUtilities.invokeLater(() -> {
            if (!enabled || closed || job.isDone() || System.currentTimeMillis() >= deadline) {
                job.complete(Map.of("error", "请求已过期"));
                return;
            }
            try {
                Map<String, Object> response = handle(fields);
                if (response.containsKey("requested_frame") && !response.get("requested_frame").equals(response.get("frame"))) {
                    awaitSeek(job, current.get(), (int) response.get("requested_frame"));
                } else {
                    job.complete(response);
                }
            } catch (IllegalArgumentException ex) {
                job.complete(Map.of("error", String.valueOf(ex.getMessage())));
            } catch (RuntimeException ex) {
                job.completeExceptionally(ex);
            }
        });
        Map<String, Object> result;
        try {
            result = job.get(remaining, TimeUnit.MILLISECONDS);
        } catch (java.util.concurrent.TimeoutException ex) {
            job.cancel(false);
            return;
        } catch (InterruptedException ex) {
            job.cancel(false);
            Thread.currentThread().interrupt();
            return;
        } catch (java.util.concurrent.ExecutionException ex) {
            result = Map.of("error", "Tracker 正在更新，请稍后重新读取状态。");
        }
        if (!enabled || closed || Files.exists(DISABLED)) return;
        lastCall = "最近请求 " + LocalTime.now().withNano(0);
        Path draft = directory.resolve(name + ".part");
        Files.writeString(draft, json(result), StandardOpenOption.CREATE_NEW);
        Files.move(draft, directory.resolve(name + ".json"), StandardCopyOption.ATOMIC_MOVE);
    }

    // Video-backed clips may post their frame change after setStepNumber returns.
    private void awaitSeek(CompletableFuture<Map<String, Object>> job, TrackerPanel panel, int target) {
        Timer check = new Timer(25, null);
        check.addActionListener(event -> {
            if (job.isDone()) {
                check.stop();
                return;
            }
            if (!enabled || closed || panel != frame.getSelectedPanel()) {
                job.complete(Map.of("error", "连接或当前标签页已变化，请重新读取状态。"));
            } else if (panel.getPlayer().getFrameNumber() == target) {
                job.complete(Map.of("tab_id", tabId, "requested_frame", target, "frame", target,
                        "step", panel.getPlayer().getStepNumber()));
            }
            if (job.isDone()) check.stop();
        });
        check.start();
    }

    // All reads and UI changes happen together on the EDT. Never hold a closed tab alive.
    private Map<String, Object> handle(String[] fields) {
        TrackerPanel panel = frame.getSelectedPanel();
        if (panel == null) throw new IllegalArgumentException("请先打开一个 Tracker 标签页。");
        if (current.get() != panel) {
            current = new WeakReference<>(panel);
            tabId = id();
        }
        VideoPlayer player = panel.getPlayer();
        VideoClip clip = player.getVideoClip();
        if (fields[1].equals("state") && fields.length == 2) {
            Map<String, Object> state = new LinkedHashMap<>();
            state.put("tab_id", tabId);
            state.put("tab_index", frame.getSelectedTab());
            state.put("tab_title", panel.getTitle());
            state.put("unsaved_changes", panel.changed);
            state.put("length_unit", panel.getLengthUnit());
            state.put("has_video", panel.getVideo() != null);
            state.put("width_px", panel.getImageWidth());
            state.put("height_px", panel.getImageHeight());
            state.put("frame", player.getFrameNumber());
            state.put("step", player.getStepNumber());
            state.put("t_s", player.getTime() / 1000);
            state.put("start_frame", clip.getStartFrameNumber());
            state.put("end_frame", clip.getEndFrameNumber());
            state.put("step_size", clip.getStepSize());
            state.put("step_count", clip.getStepCount());
            TTrack selected = panel.getSelectedTrack();
            state.put("selected_track_id", selected == null ? null : selected.getID());
            List<Object> tracks = new ArrayList<>();
            for (TTrack track : panel.getUserTracks()) {
                tracks.add(Map.of("track_id", track.getID(), "name", track.getName(),
                        "type", track.getClass().getSimpleName(), "has_positions", track instanceof PointMass,
                        "visible", track.isVisible(), "locked", track.isLocked()));
            }
            state.put("tracks", tracks);
            return state;
        }
        if (fields.length < 4 || !fields[2].equals(tabId)) {
            throw new IllegalArgumentException("当前标签页已变化，请重新调用 get_tracker_live_state。");
        }
        int target = number(fields[3]);
        if (fields[1].equals("seek") && fields.length == 4) {
            if (target < clip.getStartFrameNumber() || target > clip.getEndFrameNumber()
                    || !clip.includesFrame(target)) {
                throw new IllegalArgumentException("该帧不在当前片段内，请检查起始帧、结束帧和步长。");
            }
            player.stop();
            player.setStepNumber(clip.frameToStep(target));
            return Map.of("tab_id", tabId, "requested_frame", target, "frame", player.getFrameNumber(),
                    "step", player.getStepNumber());
        }
        for (TTrack track : panel.getUserTracks()) {
            if (track.getID() != target) continue;
            if (fields[1].equals("select") && fields.length == 4) {
                panel.setSelectedTrack(track);
                if (panel.getSelectedTrack() != track) throw new IllegalArgumentException("当前轨迹暂不可选。");
                return Map.of("tab_id", tabId, "selected_track_id", target, "name", track.getName());
            }
            if (fields[1].equals("track") && fields.length == 6) {
                if (!(track instanceof PointMass mass)) {
                    throw new IllegalArgumentException("该轨迹没有位置数据。");
                }
                int start = number(fields[4]);
                int limit = number(fields[5]);
                if (limit < 1 || limit > 500 || start > clip.getStepCount()) {
                    throw new IllegalArgumentException("步序范围无效，limit 须为 1–500。");
                }
                int stop = start + Math.min(clip.getStepCount() - start, limit);
                List<Object> rows = new ArrayList<>();
                Step[] steps = mass.getSteps();
                for (int step = start; step < stop; step++) {
                    int frameNumber = clip.stepToFrame(step);
                    if (frameNumber >= steps.length) break;
                    Step pointStep = steps[frameNumber];
                    if (!(pointStep instanceof PositionStep positionStep)) continue;
                    TPoint point = positionStep.getPosition();
                    Point2D world = point.getWorldPosition(panel);
                    double x = point.x, y = point.y, worldX = world.getX(), worldY = world.getY();
                    if (!Double.isFinite(x) || !Double.isFinite(y)) continue;
                    rows.add(Map.of("step", step, "frame", frameNumber, "t_s", player.getStepTime(step) / 1000,
                            "x_px", x, "y_px", y, "x_world", worldX, "y_world", worldY,
                            "keyframe", mass.keyFrames.contains(frameNumber)));
                }
                Map<String, Object> page = new LinkedHashMap<>();
                page.put("tab_id", tabId);
                page.put("track_id", target);
                page.put("track", track.getName());
                page.put("coordinate_system", "Tracker image coordinates, x right and y down. World coordinates follow the active Tracker calibration.");
                page.put("length_unit", panel.getLengthUnit());
                page.put("rows", rows);
                page.put("next_step", stop < clip.getStepCount() ? stop : null);
                return page;
            }
        }
        throw new IllegalArgumentException("当前标签页中找不到这个用户轨迹 ID。");
    }

    private static int number(String value) {
        if (!value.matches("[0-9]{1,10}")) throw new IllegalArgumentException("请求中的数字格式无效。");
        try {
            return Integer.parseInt(value);
        } catch (NumberFormatException ex) {
            throw new IllegalArgumentException("请求中的数字超出范围。", ex);
        }
    }

    private static String json(Map<String, Object> value) {
        StringBuilder out = new StringBuilder("{");
        boolean comma = false;
        for (var entry : value.entrySet()) {
            if (comma) out.append(',');
            comma = true;
            out.append(quote(entry.getKey())).append(':');
            Object item = entry.getValue();
            if (item == null) out.append("null");
            else if (item instanceof Double d && !Double.isFinite(d)) out.append("null");
            else if (item instanceof Number || item instanceof Boolean) out.append(item);
            else if (item instanceof List<?> list) {
                out.append('[');
                boolean nestedComma = false;
                for (Object element : list) {
                    if (nestedComma) out.append(',');
                    nestedComma = true;
                    @SuppressWarnings("unchecked") Map<String, Object> row = (Map<String, Object>) element;
                    out.append(json(row));
                }
                out.append(']');
            } else out.append(quote(item.toString()));
        }
        return out.append('}').toString();
    }

    private static String quote(String text) {
        StringBuilder out = new StringBuilder().append('"');
        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            switch (ch) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if (ch < 0x20) out.append(String.format("\\u%04x", (int) ch));
                    else out.append(ch);
                }
            }
        }
        return out.append('"').toString();
    }
}
