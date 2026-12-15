package org.opensourcephysics.cabrillo.tracker;

import java.awt.BorderLayout;
import java.awt.FlowLayout;
import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.CancellationException;
import java.util.concurrent.TimeUnit;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.file.StandardOpenOption;

import javax.swing.BorderFactory;
import javax.swing.JButton;
import javax.swing.JDialog;
import javax.swing.JFileChooser;
import javax.swing.JLabel;
import javax.swing.JOptionPane;
import javax.swing.JPanel;
import javax.swing.JProgressBar;
import javax.swing.SwingUtilities;
import javax.swing.SwingWorker;

import org.opensourcephysics.display.OSPRuntime;

/** Imports videos that Tracker's bundled decoder cannot read by creating a local H.264 proxy. */
public final class CompatibleVideo {
	private static final int MAX_DIMENSION = 1920;
	private static final String CACHE_FOLDER = "tracker-compatible-video";

	private CompatibleVideo() {
	}

	/** Opens a video chooser and imports the selected source in a new Tracker tab. */
	public static void open(TFrame frame) {
		if (!SwingUtilities.isEventDispatchThread()) {
			SwingUtilities.invokeLater(() -> open(frame));
			return;
		}
		if (frame == null) {
			return;
		}
		JFileChooser chooser = new JFileChooser();
		chooser.setDialogTitle("选择要导入 Tracker 的视频");
		chooser.setFileSelectionMode(JFileChooser.FILES_ONLY);
		if (chooser.showOpenDialog(frame) == JFileChooser.APPROVE_OPTION) {
			open(frame, chooser.getSelectedFile());
		}
	}

	/** Imports a video in a new Tracker tab and reports the proxy's pixel dimensions. */
	public static void open(TFrame frame, File source) {
		if (!SwingUtilities.isEventDispatchThread()) {
			SwingUtilities.invokeLater(() -> open(frame, source));
			return;
		}
		if (frame == null || source == null) {
			return;
		}
		if (!source.isFile()) {
			showError(frame, "找不到视频文件：\n" + source.getAbsolutePath());
			return;
		}
		startConversion(frame, source);
	}

	/** Probes the first video stream. This is also available for headless verification. */
	public static Metadata inspect(File source) throws IOException, InterruptedException {
		return inspect(source, new Operation());
	}

	private static Metadata inspect(File source, Operation operation) throws IOException, InterruptedException {
		List<String> command = new ArrayList<>();
		command.add(toolPath("ffprobe"));
		command.add("-v");
		command.add("error");
		command.add("-select_streams");
		command.add("v:0");
		command.add("-show_entries");
		command.add("stream=width,height,avg_frame_rate,duration,sample_aspect_ratio:stream_side_data=rotation:stream_tags=rotate");
		command.add("-of");
		command.add("default=noprint_wrappers=1");
		command.add(source.getAbsolutePath());
		String output = run(command, operation);
		int width = -1;
		int height = -1;
		double duration = Double.NaN;
		double frameRate = Double.NaN;
		int rotation = 0;
		double pixelAspect = 1;
		for (String line : output.split("\\R")) {
			int equals = line.indexOf('=');
			if (equals < 0) {
				continue;
			}
			String key = line.substring(0, equals);
			String value = line.substring(equals + 1);
			try {
				switch (key) {
				case "width": width = Integer.parseInt(value); break;
				case "height": height = Integer.parseInt(value); break;
				case "duration": duration = Double.parseDouble(value); break;
				case "avg_frame_rate": frameRate = parseRate(value); break;
				case "sample_aspect_ratio": pixelAspect = parseRate(value.replace(':', '/')); break;
				case "TAG:rotate":
				case "rotation": rotation = Math.floorMod((int) Math.round(Double.parseDouble(value)), 360); break;
				default: break;
				}
			} catch (NumberFormatException ignored) {
				// Some demuxers report N/A for optional timing metadata.
			}
		}
		if (width < 1 || height < 1) {
			throw new IOException("文件中没有可读取的视频画面。");
		}
		return new Metadata(width, height, duration, frameRate, rotation,
				Double.isFinite(pixelAspect) && pixelAspect > 0 ? pixelAspect : 1);
	}

	/** Produces a cached proxy, reusing a previous complete conversion for the same source. */
	public static File createProxy(File source, Metadata metadata, Path cacheDirectory) throws IOException, InterruptedException {
		return createProxy(source, metadata, cacheDirectory, new Operation());
	}

	private static File createProxy(File source, Metadata metadata, Path cacheDirectory, Operation operation) throws IOException, InterruptedException {
		Files.createDirectories(cacheDirectory);
		String key = cacheKey(source);
		try (FileChannel channel = FileChannel.open(cacheDirectory.resolve(key + ".lock"),
				StandardOpenOption.CREATE, StandardOpenOption.WRITE)) {
			FileLock lock = null;
			while (lock == null) {
				operation.check();
				try {
					lock = channel.tryLock();
				} catch (java.nio.channels.OverlappingFileLockException busy) {
					// Another import of the same video is still writing the cached proxy.
				}
				if (lock == null) {
					Thread.sleep(100);
				}
			}
			try (FileLock heldLock = lock) {
				return convertLocked(source, metadata, cacheDirectory, operation, key);
			}
		}
	}

	private static File convertLocked(File source, Metadata metadata, Path cacheDirectory, Operation operation, String key)
			throws IOException, InterruptedException {
		Path target = cacheDirectory.resolve(key + ".mp4");
		if (Files.isRegularFile(target) && Files.size(target) > 0) {
			return target.toFile();
		}
		Path partial = Files.createTempFile(cacheDirectory, key + "-", ".partial.mp4");
		int[] size = proxyDimensions(metadata);
		List<String> command = new ArrayList<>();
		command.add(toolPath("ffmpeg"));
		command.add("-hide_banner");
		command.add("-nostdin");
		command.add("-y");
		command.add("-copyts");
		command.add("-start_at_zero");
		command.add("-i");
		command.add(source.getAbsolutePath());
		command.add("-map");
		command.add("0:v:0");
		command.add("-an");
		command.add("-sn");
		command.add("-dn");
		command.add("-vf");
		command.add("scale=" + size[0] + ":" + size[1] + ":flags=lanczos,setsar=1");
		command.add("-c:v");
		command.add("libx264");
		command.add("-preset");
		command.add("veryfast");
		command.add("-crf");
		command.add("18");
		command.add("-pix_fmt");
		command.add("yuv420p");
		command.add("-profile:v");
		command.add("baseline");
		command.add("-bf");
		command.add("0");
		command.add("-fps_mode");
		command.add("passthrough");
		command.add("-enc_time_base");
		command.add("1:1000000");
		command.add("-video_track_timescale");
		command.add("1000000");
		command.add("-metadata:s:v:0");
		command.add("rotate=0");
		command.add("-movflags");
		command.add("+faststart");
		command.add(partial.toString());
		try {
			run(command, operation);
			if (!Files.isRegularFile(partial) || Files.size(partial) == 0) {
				throw new IOException("FFmpeg 没有生成可用视频。");
			}
			operation.check();
			try {
				Files.move(partial, target, java.nio.file.StandardCopyOption.ATOMIC_MOVE);
			} catch (java.nio.file.AtomicMoveNotSupportedException ex) {
				Files.move(partial, target, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
			}
			return target.toFile();
		} catch (IOException | InterruptedException ex) {
			Files.deleteIfExists(partial);
			throw ex;
		}
	}

	private static void startConversion(TFrame frame, File source) {
		JDialog progress = new JDialog(frame, "正在准备 Tracker 视频", false);
		JLabel status = new JLabel("正在读取视频信息…");
		JProgressBar bar = new JProgressBar();
		bar.setIndeterminate(true);
		bar.setStringPainted(false);
		bar.setBorder(BorderFactory.createEmptyBorder(4, 0, 4, 0));
		JButton cancel = new JButton("取消");
		JButton background = new JButton("后台继续");
		JPanel body = new JPanel(new BorderLayout(10, 10));
		body.setBorder(BorderFactory.createEmptyBorder(14, 18, 10, 18));
		body.add(status, BorderLayout.NORTH);
		body.add(bar, BorderLayout.CENTER);
		JPanel buttons = new JPanel(new FlowLayout(FlowLayout.RIGHT));
		buttons.add(background);
		buttons.add(cancel);
		body.add(buttons, BorderLayout.SOUTH);
		progress.setContentPane(body);
		progress.pack();
		progress.setLocationRelativeTo(frame);
		Operation operation = new Operation();
		SwingWorker<File, Void> worker = new SwingWorker<>() {
			private Metadata metadata;
			private int[] dimensions;

			@Override
			protected File doInBackground() throws Exception {
				metadata = inspect(source, operation);
				dimensions = proxyDimensions(metadata);
				operation.check();
				SwingUtilities.invokeAndWait(() -> {
					status.setText("<html>源视频 " + metadata.width + " × " + metadata.height + orientationText(metadata)
							+ " → 兼容副本 " + dimensions[0] + " × " + dimensions[1]
							+ "<br>正在后台转码，保留帧时间、画面比例和方向。"
							+ "<br>像素坐标以导入副本为准，源文件保持原样。</html>");
					progress.pack();
				});
				return createProxy(source, metadata, cacheDirectory(), operation);
			}

			@Override
			protected void done() {
				progress.dispose();
				try {
					if (isCancelled()) {
						return;
					}
					File proxy = get();
					TrackerPanel panel = new TrackerPanel(frame);
					frame.addTab(panel, TFrame.ADD_SELECT | TFrame.ADD_REFRESH, () -> {
						TrackerIO.importVideo(proxy.getAbsolutePath(), panel, () -> {
							if (panel.getVideo() == null) {
								showError(frame, "兼容副本已生成，但 Tracker 未能载入。\n" + proxy.getAbsolutePath());
								return;
							}
							panel.getCoords().setAllOriginsXY(dimensions[0] / 2.0, dimensions[1] / 2.0);
							String information = "源视频：" + source.getAbsolutePath()
									+ "\n源像素：" + metadata.width + " × " + metadata.height + orientationText(metadata)
									+ "\n导入像素：" + dimensions[0] + " × " + dimensions[1]
									+ "\n副本为 H.264，最长边至多 1920 像素，保留画面比例和逐帧时间。"
									+ "\nTracker 的像素坐标对应导入副本。原视频保持原样。"
									+ "\n兼容副本：" + proxy.getAbsolutePath();
							panel.setDescription(information);
							panel.changed = true;
							frame.refreshTab(panel);
							JOptionPane.showMessageDialog(frame, information, "已导入新标签", JOptionPane.INFORMATION_MESSAGE);
						});
					});
				} catch (InterruptedException ex) {
					Thread.currentThread().interrupt();
				} catch (ExecutionException ex) {
					if (!isCancelled()) {
						showError(frame, "无法生成 Tracker 兼容视频。\n" + usefulMessage(ex.getCause()));
					}
				} catch (CancellationException ignored) {
					// Cancellation is a normal end of an import.
				}
			}
		};
		cancel.addActionListener(event -> {
			operation.cancel();
			worker.cancel(true);
			progress.dispose();
		});
		background.addActionListener(event -> progress.setVisible(false));
		progress.setDefaultCloseOperation(JDialog.HIDE_ON_CLOSE);
		progress.setMinimumSize(new java.awt.Dimension(460, 150));
		progress.pack();
		worker.execute();
		progress.setVisible(true);
	}

	private static int[] proxyDimensions(Metadata metadata) {
		boolean quarterTurn = metadata.rotation == 90 || metadata.rotation == 270;
		double displayWidth = metadata.width * metadata.pixelAspect;
		double width = quarterTurn ? metadata.height : displayWidth;
		double height = quarterTurn ? displayWidth : metadata.height;
		double scale = Math.min(1, (double) MAX_DIMENSION / Math.max(width, height));
		int outWidth = Math.max(2, ((int) Math.round(width * scale / 2)) * 2);
		int outHeight = Math.max(2, ((int) Math.round(height * scale / 2)) * 2);
		return new int[] { outWidth, outHeight };
	}

	private static String orientationText(Metadata metadata) {
		if (metadata.rotation == 90 || metadata.rotation == 270) {
			return "（显示时旋转 " + metadata.rotation + "°）";
		}
		return "";
	}

	private static double parseRate(String value) {
		String[] pair = value.split("/");
		if (pair.length == 2) {
			double denominator = Double.parseDouble(pair[1]);
			return denominator == 0 ? Double.NaN : Double.parseDouble(pair[0]) / denominator;
		}
		return Double.parseDouble(value);
	}

	private static Path cacheDirectory() throws IOException {
		String override = System.getProperty("tracker.enhanced.cache");
		Path base = override == null || override.isBlank()
				? Path.of(System.getProperty("user.home"), ".tracker", "cache")
				: Path.of(override);
		return base.resolve(CACHE_FOLDER);
	}

	private static String cacheKey(File source) throws IOException {
		String identity = "proxy-v2\n" + source.getCanonicalPath() + "\n" + source.length() + "\n" + source.lastModified();
		try {
			byte[] digest = MessageDigest.getInstance("SHA-256").digest(identity.getBytes(StandardCharsets.UTF_8));
			StringBuilder hex = new StringBuilder();
			for (byte value : digest) {
				hex.append(String.format(Locale.ROOT, "%02x", value & 0xff));
			}
			return hex.toString();
		} catch (NoSuchAlgorithmException ex) {
			throw new IllegalStateException("SHA-256 is unavailable", ex);
		}
	}

	private static String toolPath(String tool) {
		String override = System.getProperty("tracker.enhanced." + tool);
		if (override != null && !override.isBlank()) {
			return override;
		}
		String local = System.getenv("LOCALAPPDATA");
		if (local != null) {
			Path winget = Path.of(local, "Microsoft", "WinGet", "Links", tool + ".exe");
			if (Files.isRegularFile(winget)) {
				return winget.toString();
			}
		}
		return tool;
	}

	private static String run(List<String> command, Operation operation) throws IOException, InterruptedException {
		operation.check();
		Process process = new ProcessBuilder(command).redirectErrorStream(true).start();
		operation.process = process;
		StringBuilder output = new StringBuilder();
		Thread reader = new Thread(() -> {
			try (BufferedReader stream = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
				String line;
				while ((line = stream.readLine()) != null) {
					synchronized (output) {
						output.append(line).append('\n');
						if (output.length() > 16000) {
							output.delete(0, output.length() - 16000);
						}
					}
				}
			} catch (IOException ignored) {
				// Process destruction closes the pipe during cancellation.
			}
		}, "Tracker-video-diagnostics");
		reader.setDaemon(true);
		reader.start();
		try {
			while (!process.waitFor(100, TimeUnit.MILLISECONDS)) {
				operation.check();
			}
			operation.check();
			reader.join(2000);
			synchronized (output) {
				if (process.exitValue() != 0) {
					throw new IOException("视频处理程序退出代码 " + process.exitValue() + "。\n" + output.toString().trim());
				}
				return output.toString();
			}
		} finally {
			if (process.isAlive()) {
				process.destroyForcibly();
				process.waitFor(2, TimeUnit.SECONDS);
			}
			operation.process = null;
		}
	}

	private static final class Operation {
		private volatile boolean cancelled;
		private volatile Process process;

		void cancel() {
			cancelled = true;
			Process active = process;
			if (active != null) {
				active.destroyForcibly();
			}
		}

		void check() throws InterruptedException {
			if (cancelled || Thread.currentThread().isInterrupted()) {
				throw new InterruptedException("视频导入已取消");
			}
		}
	}

	private static void showError(TFrame frame, String message) {
		if (OSPRuntime.isJS) {
			System.err.println(message);
			return;
		}
		JOptionPane.showMessageDialog(frame, message, "兼容导入失败", JOptionPane.ERROR_MESSAGE);
	}

	private static String usefulMessage(Throwable error) {
		if (error == null) {
			return "未知错误";
		}
		String message = error.getMessage();
		return message == null || message.isBlank() ? error.getClass().getSimpleName() : message;
	}

	public static final class Metadata {
		public final int width;
		public final int height;
		public final double durationSeconds;
		public final double frameRate;
		public final int rotation;
		public final double pixelAspect;

		private Metadata(int width, int height, double durationSeconds, double frameRate, int rotation, double pixelAspect) {
			this.width = width;
			this.height = height;
			this.durationSeconds = durationSeconds;
			this.frameRate = frameRate;
			this.rotation = rotation;
			this.pixelAspect = pixelAspect;
		}
	}
}
