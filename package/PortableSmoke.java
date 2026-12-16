package org.opensourcephysics.cabrillo.tracker;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import javax.swing.SwingUtilities;

/** Package validation opens a synthetic project in an offscreen desktop frame. */
public final class PortableSmoke {
    private static TFrame frame;
    private static TrackerPanel panel;

    private static void onEdt(Runnable action) throws Exception {
        FutureTask<Void> task = new FutureTask<>(action, null);
        SwingUtilities.invokeLater(task);
        task.get(30, TimeUnit.SECONDS);
    }

    public static void main(String[] arguments) {
        try {
            onEdt(() -> {
                try {
                    var constructor = Tracker.class.getDeclaredConstructor(String[].class, boolean.class, boolean.class, Runnable.class);
                    constructor.setAccessible(true);
                    frame = constructor.newInstance(null, true, false, null).getFrame();
                    panel = frame.getSelectedPanel();
                    if (panel == null || !frame.getTitle().contains("增强版")) {
                        throw new AssertionError("Enhanced desktop failed to initialize.");
                    }
                    TrackerIO.AsyncLoader loader = new TrackerIO.AsyncLoader(
                        new ArrayList<>(List.of(new File(arguments[0]).getAbsolutePath().replace('\\', '/'))),
                        panel, frame, null, null);
                    loader.executeAsync();
                } catch (Exception failure) {
                    throw new IllegalStateException(failure);
                }
            });
            for (int attempt = 0; attempt < 100; attempt++) {
                Thread.sleep(100);
                onEdt(() -> panel = frame.getSelectedPanel());
                if (panel.getVideo() != null && !panel.getUserTracks().isEmpty()) break;
            }
            onEdt(() -> {
                if (panel.getVideo() == null || panel.getVideo().getFrameCount() != 40) {
                    throw new AssertionError("Synthetic video was not loaded.");
                }
                PointMass mass = null;
                for (TTrack track : panel.getUserTracks()) {
                    if (track instanceof PointMass point) mass = point;
                }
                if (mass == null || mass.keyFrames.size() != 40) {
                    throw new AssertionError("Synthetic marks were not loaded.");
                }
                if (frame.isVisible()) throw new AssertionError("Offscreen validation showed a window.");
                System.out.println("PASS portable enhanced desktop, synthetic video=40 frames, point marks=40, offscreen=true");
                frame.dispose();
            });
            System.exit(0);
        } catch (Throwable failure) {
            failure.printStackTrace();
            System.exit(1);
        }
    }
}
