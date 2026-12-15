package org.opensourcephysics.cabrillo.tracker;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.opensourcephysics.controls.XML;
import org.opensourcephysics.controls.XMLControlElement;

/** Headless regression checks, run with assertions enabled or directly as main. */
public final class RecoveryTest {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) throws Exception {
        testRelativePaths();
        testVersions();
        System.out.println("RecoveryTest passed");
    }

    private static void testRelativePaths() {
        XMLControlElement control = new XMLControlElement(Object.class);
        control.setValue("path", "video/落球.mp4");
        control.setValue("paths", new String[] {"frames/01.png", "../02.png"});
        control.setValue("description", "video/落球.mp4");
        String base = Path.of(System.getProperty("java.io.tmpdir"), "tracker-source").toString();
        control.setBasepath(base);
        control.setValue("basepath", base.replace('\\', '/'));
        XMLControlElement reopened = new XMLControlElement(control.toXML());
        check(base.replace('\\', '/').equals(reopened.getString("basepath")), "source directory survives in snapshot basepath");
        check("video/落球.mp4".equals(reopened.getString("path")), "relative movie path is preserved");
        String[] paths = (String[]) reopened.getObject("paths");
        check("frames/01.png".equals(paths[0]), "relative image stack path is preserved");
        check("../02.png".equals(paths[1]), "parent relative image path is preserved");
        check("video/落球.mp4".equals(reopened.getString("description")), "ordinary text is preserved");
    }

    private static void testVersions() throws Exception {
        Path root = Files.createTempDirectory("tracker-recovery-test-");
        try {
            String xml = new XMLControlElement(TrackerPanel.class).toXML();
            List<Recovery.Tab> tabs = List.of(new Recovery.Tab("落球", xml, root.toString()), new Recovery.Tab("抛体", xml, root.toString()));
            Path first = Recovery.write(root, tabs, 1, true);
            check(Files.isRegularFile(first.resolve(Recovery.fileName(0))), "native .trk file exists");
            check(Files.readString(first.resolve(Recovery.fileName(0)), StandardCharsets.UTF_8).equals(xml), "snapshot stores native XML exactly");
            List<Recovery.Version> saved = Recovery.versions(root);
            check(saved.size() == 1 && saved.get(0).tabs.size() == 2, "all tabs restored in index");
            check("落球".equals(saved.get(0).tabs.get(0).title), "Chinese titles survive restart");
            check(saved.get(0).selected == 1, "selected tab survives restart");
            for (int i = 0; i < 22; i++) Recovery.write(root, tabs, 0, false);
            saved = Recovery.versions(root);
            check(saved.size() == 20, "old versions rotate to twenty");
            Path corrupt = Files.createDirectories(root.resolve("snapshot-99999999-corrupt"));
            Files.writeString(corrupt.resolve("snapshot.properties"), "format=tracker-recovery-1\ncount=2\n");
            check(Recovery.versions(root).size() == 20, "incomplete version does not hide older snapshots");
            Path pending = Files.createDirectories(root.resolve(".pending-uncommitted"));
            Files.writeString(pending.resolve("partial.trk"), "partial");
            check(Recovery.versions(root).size() == 20, "uncommitted write is not offered");
            List<Recovery.Tab> invalid = List.of(new Recovery.Tab("invalid", null, root.toString()));
            try { Recovery.write(root, invalid, 0, false); throw new AssertionError("expected failure"); }
            catch (NullPointerException expected) { }
            check(Recovery.versions(root).size() == 20, "failed write preserves completed snapshots");
        } finally { Recovery.delete(root); }
    }
}
