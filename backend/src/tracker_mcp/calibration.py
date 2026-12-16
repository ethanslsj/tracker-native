from __future__ import annotations

import math

import numpy as np


def make_keyframe(frame: int, origin: tuple[float, float], axis_start: tuple[float, float],
                  axis_end: tuple[float, float], known_length: float, unit: str) -> dict:
    values = (*origin, *axis_start, *axis_end, known_length)
    if type(frame) is not int or frame < 0 or not all(math.isfinite(float(value)) for value in values):
        raise ValueError("Frame and calibration coordinates must be finite; frame must be >= 0.")
    if known_length <= 0 or not unit.strip() or len(unit) > 32:
        raise ValueError("Known length must be positive and a unit label is required.")
    dx, dy = axis_end[0] - axis_start[0], axis_end[1] - axis_start[1]
    pixels = math.hypot(dx, dy)
    if pixels < 2:
        raise ValueError("The scale segment must be at least 2 pixels long.")
    return {"frame": frame, "xorigin_px": float(origin[0]), "yorigin_px": float(origin[1]),
            "angle_deg": math.degrees(math.atan2(-dy, dx)), "pixels_per_unit": pixels / known_length}


def validate_calibration(calibration: dict) -> dict:
    if not isinstance(calibration, dict) or not isinstance(calibration.get("keyframes"), list) or not calibration["keyframes"]:
        raise ValueError("Calibration requires a nonempty keyframes array.")
    unit = calibration.get("unit")
    if not isinstance(unit, str) or not unit.strip() or len(unit) > 32:
        raise ValueError("Calibration requires a unit label.")
    normalized, seen = [], set()
    for item in calibration["keyframes"]:
        try:
            frame = item["frame"]
            values = [float(item[key]) for key in ("xorigin_px", "yorigin_px", "angle_deg", "pixels_per_unit")]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Each calibration keyframe requires frame, origin, angle and pixels_per_unit.") from exc
        if type(frame) is not int or frame < 0 or frame in seen or not all(math.isfinite(v) for v in values) or values[3] <= 0:
            raise ValueError("Calibration keyframes need unique nonnegative frames, finite values and positive scale.")
        seen.add(frame)
        normalized.append({"frame": frame, "xorigin_px": values[0], "yorigin_px": values[1],
                           "angle_deg": values[2], "pixels_per_unit": values[3]})
    normalized.sort(key=lambda item: item["frame"])
    return {"unit": unit.strip(), "keyframes": normalized}


def calibration_at(calibration: dict, frame: int) -> dict:
    keys = validate_calibration(calibration)["keyframes"]
    if frame <= keys[0]["frame"]:
        return keys[0]
    if frame >= keys[-1]["frame"]:
        return keys[-1]
    for left, right in zip(keys, keys[1:]):
        if left["frame"] <= frame <= right["frame"]:
            fraction = (frame - left["frame"]) / (right["frame"] - left["frame"])
            result = {"frame": frame}
            for key in ("xorigin_px", "yorigin_px", "pixels_per_unit"):
                result[key] = left[key] + fraction * (right[key] - left[key])
            angle_delta = (right["angle_deg"] - left["angle_deg"] + 180) % 360 - 180
            result["angle_deg"] = left["angle_deg"] + fraction * angle_delta
            return result
    raise RuntimeError("Calibration interpolation failed.")


def transform_points(x_px, y_px, frames, calibration):
    model = validate_calibration(calibration)
    x_px, y_px = np.asarray(x_px, dtype=float), np.asarray(y_px, dtype=float)
    frames = np.asarray(frames, dtype=int)
    keys = model["keyframes"]
    frame_keys = np.array([item["frame"] for item in keys])
    def interpolate(name, angular=False):
        vals = np.array([item[name] for item in keys], dtype=float)
        if angular:
            vals = np.unwrap(np.deg2rad(vals))
            return np.interp(frames, frame_keys, vals)
        return np.interp(frames, frame_keys, vals)
    xo, yo = interpolate("xorigin_px"), interpolate("yorigin_px")
    scale, angle = interpolate("pixels_per_unit"), interpolate("angle_deg", angular=True)
    dx, dy = (x_px - xo) / scale, (y_px - yo) / scale
    return np.cos(angle) * dx - np.sin(angle) * dy, -np.sin(angle) * dx - np.cos(angle) * dy


def analyze_calibrated_rows(rows: list[dict], calibration: dict, *, pixel_sigma_px: float = 0.5,
                            origin_sigma_px: float = 0.0, scale_relative_sigma: float = 0.0,
                            angle_sigma_deg: float = 0.0, fps_relative_sigma: float = 0.0,
                            degree: int = 2, draws: int = 500, seed: int = 2026) -> dict:
    model = validate_calibration(calibration)
    if degree not in (1, 2, 3) or type(draws) is not int or not 100 <= draws <= 5000:
        raise ValueError("Choose polynomial degree 1–3 and 100–5000 Monte Carlo draws.")
    uncertainties = (pixel_sigma_px, origin_sigma_px, scale_relative_sigma, angle_sigma_deg, fps_relative_sigma)
    if not all(math.isfinite(value) and value >= 0 for value in uncertainties):
        raise ValueError("Measurement uncertainties must be finite and nonnegative.")
    usable = []
    for row in rows:
        if row.get("status") in ("lost", "review") or row.get("x_px") in (None, "", "null") or row.get("y_px") in (None, "", "null"):
            continue
        try:
            sample = (int(row["frame"]), float(row["t_s"]), float(row["x_px"]), float(row["y_px"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Rows require finite frame, t_s, x_px, y_px and a usable status.") from exc
        if not all(math.isfinite(value) for value in sample[1:]):
            raise ValueError("Trajectory contains non-finite time or coordinates.")
        usable.append(sample)
    if len(usable) > 20000:
        raise ValueError("Calibration uncertainty analysis is limited to 20000 samples.")
    usable.sort(key=lambda item: item[0])
    if len(usable) < max(4, degree + 2):
        raise ValueError("At least max(4, degree + 2) usable samples are required.")
    if len({item[0] for item in usable}) != len(usable) or any(b[1] <= a[1] for a, b in zip(usable, usable[1:])):
        raise ValueError("Frames and times must be unique and strictly increasing.")
    frames = np.array([item[0] for item in usable])
    times = np.array([item[1] for item in usable])
    observed = np.array([[item[2], item[3]] for item in usable])
    x_world, y_world = transform_points(observed[:, 0], observed[:, 1], frames, model)
    centered, span = times - times[0], times[-1] - times[0]
    design = np.polynomial.polynomial.polyvander(centered / span, degree)
    inverse = np.linalg.pinv(design)
    powers = np.array([span ** power for power in range(degree + 1)])
    rng = np.random.default_rng(seed)
    # Only the fitted coefficients are retained across simulations. Evaluate
    # percentiles in frame blocks to bound peak memory for long experiments.
    coefficients = np.empty((draws, degree + 1, 2))
    def positive_factor(relative_sigma, size=None):
        # Match both a unit mean and the supplied relative standard deviation.
        sigma = math.sqrt(math.log1p(relative_sigma ** 2))
        return rng.lognormal(-.5 * sigma ** 2, sigma, size)

    fps_factors = positive_factor(fps_relative_sigma, draws)
    for draw in range(draws):
        noisy = observed + rng.normal(0, pixel_sigma_px, observed.shape)
        perturbed = {"unit": model["unit"], "keyframes": []}
        for key in model["keyframes"]:
            perturbed["keyframes"].append({
                "frame": key["frame"],
                "xorigin_px": key["xorigin_px"] + rng.normal(0, origin_sigma_px),
                "yorigin_px": key["yorigin_px"] + rng.normal(0, origin_sigma_px),
                "angle_deg": key["angle_deg"] + rng.normal(0, angle_sigma_deg),
                "pixels_per_unit": key["pixels_per_unit"] * positive_factor(scale_relative_sigma)})
        xy = np.column_stack(transform_points(noisy[:, 0], noisy[:, 1], frames, perturbed))
        scaled_coefficients = inverse @ xy
        c = scaled_coefficients / powers[:, None]
        coefficients[draw] = c

    def evaluate(order):
        # t_actual = t_nominal / fps_factor. Differentiate with respect to
        # actual seconds and evaluate at the same observed frame in every draw.
        medians = []
        bands = {key: [] for key in ("low_95", "high_95", "half_width_95")}
        for start in range(0, len(times), 64):
            t = centered[start:start + 64]
            basis = np.array([math.prod(range(k-order+1, k+1)) * t ** (k-order)
                              for k in range(order, degree+1)])
            block = np.einsum('dka,kn->dna', coefficients[:, order:], basis)
            block *= fps_factors[:, None, None] ** order
            low, median, high = np.percentile(block, [2.5, 50, 97.5], axis=0)
            medians.extend(median)
            bands["low_95"].extend(low)
            bands["high_95"].extend(high)
            bands["half_width_95"].extend((high-low)/2)
        return np.array(medians), [{key: np.array(values)[:, axis].tolist() for key, values in bands.items()}
                                   for axis in (0, 1)]

    _, position_bands = evaluate(0)
    velocities, velocity_bands = evaluate(1)
    accelerations, acceleration_bands = evaluate(2) if degree >= 2 else (None, [None, None])
    coefficients *= fps_factors[:, None, None] ** np.arange(degree + 1)[None, :, None]
    measured = np.column_stack((x_world, y_world))
    fitted = design @ (inverse @ measured)
    residual = measured - fitted

    def coefficient_band(values):
        low, high = np.percentile(values, [2.5, 97.5], axis=0)
        return {"median": np.median(values, axis=0).tolist(), "low_95": low.tolist(), "high_95": high.tolist()}

    return {
        "unit": model["unit"], "sample_count": len(frames), "discarded_review_or_lost": len(rows) - len(usable),
        "degree": degree, "monte_carlo_draws": draws, "time_origin_s": float(times[0]),
        "frames": frames.tolist(), "time_s": times.tolist(), "x_world": x_world.tolist(), "y_world": y_world.tolist(),
        "fitted_x": fitted[:, 0].tolist(), "fitted_y": fitted[:, 1].tolist(),
        "residual_x": residual[:, 0].tolist(), "residual_y": residual[:, 1].tolist(),
        "rmse": dict(zip(("x", "y"), np.sqrt(np.mean(residual ** 2, axis=0)).tolist())),
        "velocity_x": velocities[:, 0].tolist(), "velocity_y": velocities[:, 1].tolist(),
        "acceleration_x": accelerations[:, 0].tolist() if accelerations is not None else None,
        "acceleration_y": accelerations[:, 1].tolist() if accelerations is not None else None,
        "uncertainty_95": {"x_world": position_bands[0], "y_world": position_bands[1],
                           "velocity_x": velocity_bands[0], "velocity_y": velocity_bands[1],
                           "acceleration_x": acceleration_bands[0], "acceleration_y": acceleration_bands[1]},
        "polynomial_coefficients": {axis: coefficient_band(coefficients[:, :, i]) for i, axis in enumerate(("x", "y"))},
        "uncertainty_inputs": {"pixel_sigma_px": pixel_sigma_px, "origin_sigma_px": origin_sigma_px,
                               "scale_relative_sigma": scale_relative_sigma, "angle_sigma_deg": angle_sigma_deg,
                               "fps_relative_sigma": fps_relative_sigma},
        "method": "Monte Carlo propagation of Gaussian point, origin and angle errors and positive lognormal scale and FPS factors through interpolated coordinates and polynomial fits.",
        "warning": "Intervals reflect only the supplied uncertainty model; systematic tracking errors, camera perspective, lens distortion and model mismatch are not included."}
