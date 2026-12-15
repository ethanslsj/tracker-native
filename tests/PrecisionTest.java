package org.opensourcephysics.cabrillo.tracker;

import java.awt.Color;
import java.awt.Component;
import java.awt.Container;
import java.awt.GraphicsEnvironment;
import java.awt.event.MouseEvent;
import java.awt.geom.Point2D;
import java.awt.image.BufferedImage;
import java.util.ArrayList;
import java.util.List;
import javax.swing.JButton;
import javax.swing.JTextField;
import javax.swing.SwingUtilities;
import org.opensourcephysics.media.core.ImageCoordSystem;

/** Run with -Djava.awt.headless=true for the editor only, or normally to include hidden Tracker undo tests. */
public final class PrecisionTest {
    public static void main(String[] args) {
        try {
            SwingUtilities.invokeAndWait(() -> {
                measurement();
                editor();
                if (!GraphicsEnvironment.isHeadless()) undoRedo();
            });
            System.out.println("PASS Precision: geometry, uncertainty, edges, offscreen input"
                    + (GraphicsEnvironment.isHeadless() ? "" : ", native undo/redo and lock"));
            System.exit(0);
        } catch (Exception ex) {
            ex.printStackTrace();
            System.exit(1);
        }
    }

    private static void measurement() {
        ImageCoordSystem coords = new ImageCoordSystem(10);
        Point2D a = new Point2D.Double(10, 12), b = new Point2D.Double(40, 52);
        var scale = Precision.calculate(coords, 0, a, b, 2, 0.5, 0.02);
        near(50, scale.pixels());
        near(25, scale.sx());
        near(25, scale.sy());
        near(Math.sqrt(0.0003), scale.relativeError());
        for (double bad : new double[]{-1, 0, Double.NaN, Double.POSITIVE_INFINITY, 1e-200, 1e200}) {
            reject(() -> Precision.calculate(coords, 0, a, b, bad, 0.5, 0.02));
        }
        reject(() -> Precision.calculate(coords, 0, a, a, 1, 0.5, 0));
        reject(() -> Precision.calculate(coords, 0, a, b, 1, -1, 0));
        reject(() -> Precision.calculate(coords, 0, a, b, 1, 0.5, Double.NaN));
        coords.setOriginXY(2, 35, 72);
        coords.setAngle(2, Math.PI / 3);
        coords.setScaleXY(2, 2, 3);
        var scaled = Precision.calculate(coords, 2, a, b, 3.5, 0.5, 0);
        near(1.5, scaled.sy() / scaled.sx());
        coords.setScaleXY(2, scaled.sx(), scaled.sy());
        near(3.5, Math.hypot(coords.imageToWorldXComponent(2, 30, 40), coords.imageToWorldYComponent(2, 30, 40)));
    }

    private static void editor() {
        BufferedImage image = new BufferedImage(100, 50, BufferedImage.TYPE_INT_RGB);
        var g = image.createGraphics();
        g.setColor(Color.WHITE);
        g.fillRect(20, 0, 60, 50);
        g.dispose();
        Point2D a = new Point2D.Double(18.25, 25), b = new Point2D.Double(82, 25);
        near(20, Precision.edge(image, a, b).x);
        near(80, Precision.edge(image, b, a).x);
        if (Precision.edge(image, new Point2D.Double(0, 12), b) != null) throw new AssertionError("false edge");
        var editor = new Precision(image, new ImageCoordSystem(10), 0, "m");
        editor.setSize(editor.getPreferredSize());
        layout(editor);
        List<JTextField> fields = descendants(editor, JTextField.class);
        List<JButton> buttons = descendants(editor, JButton.class);
        JButton apply = buttons.stream().filter(bn -> "应用校准".equals(bn.getText())).findFirst().orElseThrow();
        if (apply.isEnabled()) throw new AssertionError("premature apply");
        Component overview = editor.getComponent(1);
        overview.setSize(400, 400);
        click(overview, 100, 10); // letterbox outside the frame
        if (!fields.get(0).getText().isEmpty()) throw new AssertionError("outside image");
        click(overview, 73, 200);
        click(overview, 328, 200);
        near(18.25, Double.parseDouble(fields.get(0).getText()));
        near(25, Double.parseDouble(fields.get(1).getText()));
        near(82, Double.parseDouble(fields.get(2).getText()));
        editor.getActionMap().get("shift LEFT").actionPerformed(null);
        near(81.9, Double.parseDouble(fields.get(2).getText()));
        fields.get(4).setText("2,5");
        if (!apply.isEnabled()) throw new AssertionError("valid length rejected");
        buttons.stream().filter(bn -> "吸附边缘".equals(bn.getText())).forEach(bn -> bn.doClick(0));
        near(20, Double.parseDouble(fields.get(0).getText()));
        // The quarter-pixel gradient samples now start off-grid after the 0.1 px nudge.
        if (Math.abs(80 - Double.parseDouble(fields.get(2).getText())) > 0.03) {
            throw new AssertionError("edge refinement after fractional nudge");
        }
        layout(editor);
        var canvas = new BufferedImage(editor.getWidth(), editor.getHeight(), BufferedImage.TYPE_INT_RGB);
        var graphics = canvas.createGraphics();
        editor.paint(graphics);
        graphics.dispose();
        fields.get(0).setText("100");
        if (apply.isEnabled()) throw new AssertionError("out of bounds");
    }

    private static void undoRedo() {
        TFrame frame = new TFrame();
        try {
            TrackerPanel panel = new TrackerPanel(frame);
            ImageCoordSystem coords = panel.getCoords();
            coords.setLength(10);
            coords.setOriginXY(0, 44, 12);
            coords.setAngle(0, 0.5);
            var scale = Precision.calculate(coords, 0, new Point2D.Double(10, 10), new Point2D.Double(90, 10), 2, 0.5, 0);
            Precision.commit(panel, 0, scale);
            near(40, coords.getScaleX(8));
            if (!Undo.canUndo(panel) || !panel.changed) throw new AssertionError("missing coordinate edit");
            Precision.commit(panel, 0, scale);
            Undo.undo(panel);
            near(1, coords.getScaleX(0));
            Undo.redo(panel);
            near(40, coords.getScaleY(0));
            near(44, coords.getOriginX(0));
            near(0.5, coords.getAngle(0));
            coords.setFixedScale(false, 0);
            coords.setScaleXY(8, 32, 32);
            var newScale = Precision.calculate(coords, 4, new Point2D.Double(10, 10), new Point2D.Double(90, 10), 4, 0.5, 0);
            Precision.commit(panel, 4, newScale);
            near(40, coords.getScaleX(3));
            near(20, coords.getScaleX(7));
            near(32, coords.getScaleX(8));
            Undo.undo(panel);
            near(40, coords.getScaleX(7));
            near(32, coords.getScaleX(8));
            if (coords.getKeyFrames().contains(4)) throw new AssertionError("stale key after undo");
            Undo.redo(panel);
            near(20, coords.getScaleX(7));
            near(32, coords.getScaleX(8));
            if (!coords.getKeyFrames().contains(4)) throw new AssertionError("missing key after redo");
            Undo.undo(panel);
            coords.setLocked(true);
            try {
                Precision.commit(panel, 4, newScale);
                throw new AssertionError("locked coordinate system changed");
            } catch (IllegalStateException expected) {
                near(40, coords.getScaleX(4));
            }
        } finally {
            frame.dispose();
        }
    }

    private static void click(Component component, int x, int y) {
        for (int event : new int[]{MouseEvent.MOUSE_PRESSED, MouseEvent.MOUSE_RELEASED}) {
            component.dispatchEvent(new MouseEvent(component, event, 0, 0, x, y, 1, false, MouseEvent.BUTTON1));
        }
    }

    private static void layout(Container parent) {
        parent.doLayout();
        for (Component child : parent.getComponents()) if (child instanceof Container c) layout(c);
    }

    private static <T> List<T> descendants(Container parent, Class<T> type) {
        List<T> result = new ArrayList<>();
        for (Component child : parent.getComponents()) {
            if (type.isInstance(child)) result.add(type.cast(child));
            else if (child instanceof Container c) result.addAll(descendants(c, type));
        }
        return result;
    }

    private static void near(double expected, double actual) {
        if (!(Math.abs(expected - actual) < 1e-8)) throw new AssertionError(expected + " != " + actual);
    }

    private static void reject(Runnable action) {
        try {
            action.run();
            throw new AssertionError("invalid input accepted");
        } catch (IllegalArgumentException expected) {
            // Invalid calibration inputs must leave Apply disabled.
        }
    }
}
