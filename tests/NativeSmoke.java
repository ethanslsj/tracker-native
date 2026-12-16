package org.opensourcephysics.cabrillo.tracker;

import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;
import javax.swing.*;

/** Construct the desktop shell offscreen and exercise the active panel, including tab changes. */
public class NativeSmoke {
    static TFrame frame;
    public static void main(String[] args) {
        try {
            SwingUtilities.invokeAndWait(() -> {
                try {
                    var constructor = Tracker.class.getDeclaredConstructor(String[].class, boolean.class, boolean.class, Runnable.class);
                    constructor.setAccessible(true);
                    frame = constructor.newInstance(null, true, false, null).getFrame();
                } catch (Exception e) { throw new IllegalStateException(e); }
            });
            SwingUtilities.invokeAndWait(() -> {
                TrackerPanel panel = frame.getSelectedPanel();
                if (panel == null || !frame.getTitle().contains("增强版")) throw new AssertionError("Tracker failed to initialize");
                TActions.pointMassAction(panel);
                frame.setSize(1280, 810);
                frame.validate();
            });
            Thread.sleep(600);
            SwingUtilities.invokeAndWait(() -> {
                if (!(frame.getSelectedPanel().getSelectedTrack() instanceof PointMass mass)) throw new AssertionError("Missing mass");
                BorderLayout layout = (BorderLayout)frame.getContentPane().getLayout();
                Container toolbar = (Container)layout.getLayoutComponent(BorderLayout.NORTH);
                for (Component c : toolbar.getComponents()) {
                    if (c instanceof AbstractButton b && (b.getToolTipText() == null
                            || b.getAccessibleContext().getAccessibleDescription() == null)) {
                        throw new AssertionError("Missing action hint: " + b.getText());
                    }
                    if (c instanceof JCheckBox cb && cb.getText().equals("单击打点") && !cb.isSelected()) cb.doClick();
                }
                if (!mass.isMarkByDefault()) throw new AssertionError("Marking mode not set");
                if (args.length > 0) {
                    BufferedImage screen = new BufferedImage(frame.getWidth(), frame.getHeight(), BufferedImage.TYPE_INT_RGB);
                    Graphics2D graphics = screen.createGraphics();
                    try {
                        frame.getRootPane().printAll(graphics);
                        ImageIO.write(screen, "png", new File(args[0]));
                    } catch (Exception e) { throw new IllegalStateException(e); }
                    finally { graphics.dispose(); }
                }
                System.out.println("PASS " + frame.getTitle() + " " + frame.getJMenuBar().getMenuCount() + " menus; " + UIManager.getLookAndFeel().getName());
                frame.dispose();
            });
            System.exit(0);
        } catch (Throwable failure) {
            failure.printStackTrace();
            System.exit(1);
        }
    }
}
