package org.opensourcephysics.cabrillo.tracker;

import java.awt.GraphicsEnvironment;
import java.awt.event.WindowAdapter;
import java.awt.event.WindowEvent;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Properties;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.swing.JComboBox;
import javax.swing.JList;
import javax.swing.JOptionPane;
import javax.swing.JScrollPane;
import javax.swing.ListSelectionModel;
import javax.swing.SwingUtilities;
import javax.swing.Timer;
import org.opensourcephysics.controls.XML;
import org.opensourcephysics.controls.XMLControl;
import org.opensourcephysics.controls.XMLControlElement;
import org.opensourcephysics.controls.XMLPropertyElement;

/** Versioned native .trk recovery snapshots for open Tracker tabs. */
final class Recovery {
    private static final String KEY = Recovery.class.getName();
    private static final int KEEP = 20;
    private static final DateTimeFormatter STAMP = DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss-SSS");
    private static final ExecutorService IO = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "Tracker-Recovery"); thread.setDaemon(true); return thread;
    });
    private Recovery() {}

    static void install(TFrame frame) {
        onEdt(() -> {
            if (frame == null || frame.getRootPane().getClientProperty(KEY) != null) return;
            State state = new State(); frame.getRootPane().putClientProperty(KEY, state);
            state.timer = new Timer(60_000, event -> capture(frame, state, false));
            state.timer.start();
            frame.addWindowListener(new WindowAdapter() {
                @Override public void windowClosed(WindowEvent event) { state.timer.stop(); }
            });
        });
    }

    static void open(TFrame frame) {
        if (frame == null) return;
        IO.execute(() -> {
            try {
                List<Version> found = versions(root());
                onEdt(() -> { if (found.isEmpty()) message(frame, "还没有恢复快照。", JOptionPane.INFORMATION_MESSAGE); else choose(frame, found); });
            } catch (IOException exception) { report(frame, exception, true); }
        });
    }

    static void saveNow(TFrame frame) {
        onEdt(() -> {
            if (frame == null) return; install(frame);
            capture(frame, (State) frame.getRootPane().getClientProperty(KEY), true);
        });
    }

    private static void capture(TFrame frame, State state, boolean manual) {
        if (state.busy || state.restoring) { if (manual) message(frame, "正在处理快照，请稍后再试。", JOptionPane.INFORMATION_MESSAGE); return; }
        if (frame.getTabCount() == 0) return;
        if (!manual) {
            boolean changed = false;
            for (int i = 0; i < frame.getTabCount(); i++) {
                TrackerPanel panel = frame.getTrackerPanelForTab(i);
                changed |= panel != null && panel.changed;
            }
            if (!changed) return;
        }
        List<Tab> tabs = new ArrayList<>();
        boolean nullArraySetting = XMLPropertyElement.defaultWriteNullFinalArrayElements;
        try {
            for (int i = 0; i < frame.getTabCount(); i++) {
                TrackerPanel panel = frame.getTrackerPanelForTab(i);
                if (panel == null || (panel.getProgress() > 0 && panel.getProgress() < 100)) return;
                boolean changed = panel.changed;
                try {
                    XMLControlElement control = new XMLControlElement(panel);
                    String base = panel.getDataFile() == null ? null : panel.getDataFile().getAbsoluteFile().getParent();
                    if (base == null || base.isEmpty()) base = XML.getUserDirectory();
                    String portableBase = base.replace('\\', '/');
                    control.setBasepath(portableBase);
                    control.setValue("basepath", portableBase);
                    setResourceBasePaths(control, portableBase);
                    tabs.add(new Tab(frame.getTabTitle(i), control.toXML(), base));
                } finally { panel.changed = changed; }
            }
        } catch (RuntimeException exception) { report(frame, exception, manual); return; }
        finally { XMLPropertyElement.defaultWriteNullFinalArrayElements = nullArraySetting; }
        String fingerprint = tabs.stream().map(tab -> tab.xml).collect(Collectors.joining());
        if (!manual && fingerprint.equals(state.previous)) return;
        state.busy = true; int selected = frame.getSelectedTab();
        IO.execute(() -> {
            try {
                Path saved = write(root(), tabs, selected, manual);
                onEdt(() -> { state.previous = fingerprint; if (manual) message(frame, "已保存 " + tabs.size() + " 个标签的恢复快照：" + saved, JOptionPane.INFORMATION_MESSAGE); });
            } catch (IOException | RuntimeException exception) { report(frame, exception, manual); }
            finally { onEdt(() -> state.busy = false); }
        });
    }

    static void setResourceBasePaths(XMLControl control, String base) {
        for (XMLControl child : control.getChildControls()) {
            if ("videoclip".equals(child.getPropertyName())) {
                child.setBasepath(base);
                child.setValue("basepath", base);
            }
            setResourceBasePaths(child, base);
        }
    }

    static Path root() {
        String override = System.getProperty("tracker.recovery.dir");
        return override == null ? Path.of(System.getProperty("user.home"), ".tracker", "recovery") : Path.of(override);
    }

    static Path write(Path root, List<Tab> tabs, int selected, boolean manual) throws IOException {
        Files.createDirectories(root);
        try (FileChannel channel = FileChannel.open(root.resolve(".lock"), StandardOpenOption.CREATE, StandardOpenOption.WRITE);
                FileLock lock = channel.lock()) {
            String name = "snapshot-" + STAMP.format(LocalDateTime.now()) + "-" + UUID.randomUUID();
            Path temp = Files.createTempDirectory(root, ".pending-"); Path destination = root.resolve(name);
            try {
                Properties manifest = new Properties(); manifest.setProperty("format", "tracker-recovery-1");
                manifest.setProperty("count", String.valueOf(tabs.size())); manifest.setProperty("selected", String.valueOf(selected));
                manifest.setProperty("manual", String.valueOf(manual));
                for (int i = 0; i < tabs.size(); i++) {
                    Tab tab = tabs.get(i); Files.writeString(temp.resolve(fileName(i)), tab.xml, StandardCharsets.UTF_8);
                    manifest.setProperty("title." + i, tab.title); manifest.setProperty("base." + i, tab.base);
                }
                try (OutputStream output = Files.newOutputStream(temp.resolve("snapshot.properties"))) { manifest.store(output, "Tracker recovery"); }
                try { Files.move(temp, destination, StandardCopyOption.ATOMIC_MOVE); }
                catch (AtomicMoveNotSupportedException exception) { Files.move(temp, destination); }
                List<Version> all = versions(root); for (int i = KEEP; i < all.size(); i++) delete(all.get(i).directory);
                return destination;
            } finally { delete(temp); }
        }
    }

    static List<Version> versions(Path root) throws IOException {
        List<Version> result = new ArrayList<>(); if (!Files.isDirectory(root)) return result;
        List<Path> dirs;
        try (Stream<Path> stream = Files.list(root)) { dirs = stream.filter(p -> p.getFileName().toString().startsWith("snapshot-"))
                .sorted(Comparator.reverseOrder()).collect(Collectors.toList()); }
        for (Path dir : dirs) try {
            Properties p = new Properties(); try (InputStream in = Files.newInputStream(dir.resolve("snapshot.properties"))) { p.load(in); }
            if (!"tracker-recovery-1".equals(p.getProperty("format"))) continue;
            int count = Integer.parseInt(p.getProperty("count")); if (count < 1 || count > 10000) continue;
            List<Tab> tabs = new ArrayList<>();
            for (int i = 0; i < count; i++) {
                String xml = Files.readString(dir.resolve(fileName(i)), StandardCharsets.UTF_8);
                if (!TrackerPanel.class.getName().equals(XMLControlElement.getClassName(xml))) throw new IOException("Invalid tab");
                tabs.add(new Tab(p.getProperty("title." + i, "标签 " + (i + 1)), xml, p.getProperty("base." + i, XML.getUserDirectory())));
            }
            result.add(new Version(dir, tabs, Integer.parseInt(p.getProperty("selected", "0"))));
        } catch (IOException | RuntimeException invalid) { /* Preserve access to older complete versions. */ }
        return result;
    }

    private static void choose(TFrame frame, List<Version> found) {
        if (GraphicsEnvironment.isHeadless()) return;
        JComboBox<Version> choice = new JComboBox<>(found.toArray(new Version[0]));
        if (JOptionPane.showConfirmDialog(frame, choice, "选择恢复版本", JOptionPane.OK_CANCEL_OPTION) != JOptionPane.OK_OPTION) return;
        Version version = (Version) choice.getSelectedItem();
        JList<String> list = new JList<>(version.tabs.stream().map(tab -> tab.title).toArray(String[]::new));
        list.setSelectionMode(ListSelectionModel.MULTIPLE_INTERVAL_SELECTION); list.setSelectionInterval(0, version.tabs.size() - 1);
        list.setVisibleRowCount(Math.min(12, version.tabs.size()));
        if (JOptionPane.showConfirmDialog(frame, new JScrollPane(list), "选择要恢复的标签（可多选）", JOptionPane.OK_CANCEL_OPTION) != JOptionPane.OK_OPTION || list.isSelectionEmpty()) return;
        install(frame); State state = (State) frame.getRootPane().getClientProperty(KEY);
        if (state.busy || state.restoring) { message(frame, "正在处理快照，请稍后再试。", JOptionPane.INFORMATION_MESSAGE); return; }
        state.restoring = true; int[] indices = list.getSelectedIndices();
        IO.execute(() -> {
            try {
                Path temp = Files.createTempDirectory("tracker-recovery-");
                for (int index : indices) Files.writeString(temp.resolve(fileName(index)), version.tabs.get(index).xml, StandardCharsets.UTF_8);
                onEdt(() -> restoreNext(frame, state, version, indices, 0, temp, new ArrayList<>()));
            } catch (IOException exception) { onEdt(() -> state.restoring = false); report(frame, exception, true); }
        });
    }

    private static void restoreNext(TFrame frame, State state, Version version, int[] indices, int pos, Path temp, List<TrackerPanel> restored) {
        if (pos == indices.length) {
            state.restoring = false; int wanted = 0;
            for (int i = 0; i < indices.length; i++) if (indices[i] == version.selected) wanted = i;
            if (!restored.isEmpty() && restored.get(wanted) != null) frame.setSelectedTab(frame.getTab(restored.get(wanted).getID()));
            try { delete(temp); } catch (IOException ignored) { } return;
        }
        int index = indices[pos]; Path file = temp.resolve(fileName(index));
        try { TrackerIO.openURL(file.toString(), frame, () -> onEdt(() -> {
            TrackerPanel panel = frame.getTrackerPanelForTab(frame.getTab(file.toFile()));
            if (panel != null) {
                panel.setDataFile(null); panel.openedFromPath = null;
                panel.defaultFileName = XML.stripExtension(version.tabs.get(index).title) + "（已恢复）.trk";
                panel.defaultSavePath = Path.of(version.tabs.get(index).base, panel.defaultFileName).toString();
                panel.changed = true;
                frame.refreshTab(panel);
                // Tracker 6.3.5 clears changed in a deferred 100 ms setup callback.
                // Apply only to this detached panel, and never to a newly saved file.
                Timer markRestored = new Timer(200, event -> {
                    if (panel.getDataFile() == null && frame.getTab(panel.getID()) >= 0) {
                        panel.changed = true;
                        frame.refreshTab(panel);
                    }
                });
                markRestored.setRepeats(false);
                markRestored.start();
            }
            restored.add(panel); restoreNext(frame, state, version, indices, pos + 1, temp, restored);
        })); } catch (RuntimeException exception) { state.restoring = false; report(frame, exception, true); }
    }

    static String fileName(int index) { return String.format("tab-%04d.trk", index + 1); }
    static void delete(Path path) throws IOException {
        if (!Files.exists(path)) return;
        try (Stream<Path> stream = Files.walk(path)) { for (Path p : stream.sorted(Comparator.reverseOrder()).collect(Collectors.toList())) Files.deleteIfExists(p); }
    }
    private static void onEdt(Runnable task) { if (SwingUtilities.isEventDispatchThread()) task.run(); else SwingUtilities.invokeLater(task); }
    private static void report(TFrame frame, Exception e, boolean visible) {
        System.err.println("Tracker recovery: " + e);
        if (visible) onEdt(() -> message(frame, "恢复快照操作未完成。 " + e.getMessage(), JOptionPane.ERROR_MESSAGE));
    }
    private static void message(TFrame frame, String text, int type) { if (!GraphicsEnvironment.isHeadless()) JOptionPane.showMessageDialog(frame, text, "恢复工作", type); }

    static final class Tab {
        final String title, xml, base;
        Tab(String title, String xml, String base) { this.title = title; this.xml = xml; this.base = base; }
    }
    static final class Version {
        final Path directory; final List<Tab> tabs; final int selected;
        Version(Path directory, List<Tab> tabs, int selected) { this.directory = directory; this.tabs = tabs; this.selected = selected; }
        @Override public String toString() { String label = directory.getFileName().toString();
            if (label.length() >= 28) {
                try {
                    LocalDateTime time = LocalDateTime.parse(label.substring(9, 28), STAMP);
                    label = time.format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"));
                } catch (java.time.format.DateTimeParseException ignored) { }
            }
            return label + "  ·  " + tabs.size() + " 个标签"; }
    }
    private static final class State { Timer timer; boolean busy, restoring; String previous; }
}
