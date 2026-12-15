from __future__ import annotations

import csv
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np


def _numeric(cell, decimal_comma=False):
    if decimal_comma:
        cell = cell.replace(",", ".")
    value = float(cell.strip().replace("−", "-"))
    if not math.isfinite(value):
        raise ValueError("Non-finite value")
    return value


def read_table(path, delimiter=None, limit=250, offset=0, decimal_comma=False):
    path = Path(path).expanduser().resolve(strict=True)
    if path.stat().st_size > 32 * 1024 * 1024 or not 1 <= limit <= 50000 or offset < 0:
        raise ValueError("Tables must be up to 32 MiB; use 1 <= limit <= 50000 and offset >= 0.")
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        encoding = "gb18030"
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError as exc:
            raise ValueError("Save the table as UTF-8 or UTF-16 text.") from exc
    lines = [s for s in text.splitlines() if s.strip() and not s.lstrip().startswith(("#", "//"))]
    if not lines:
        raise ValueError("No data in table.")
    if delimiter in (None, "auto"):
        candidates = ["\t", ";", ","]
        if decimal_comma:
            candidates.remove(",")
        scores = {}
        for candidate in candidates:
            widths = Counter(len(row) for row in csv.reader(lines[:100], delimiter=candidate))
            scores[candidate] = max((count * width for width, count in widths.items() if width >= 2), default=0)
        delimiter = max(scores, key=scores.get) if max(scores.values()) > 0 else "whitespace"
    if delimiter == r"\t":
        delimiter = "\t"
    if delimiter == "whitespace":
        rows = [re.split(r"\s+", line.strip()) for line in lines]
    elif len(delimiter) == 1:
        rows = [[cell.strip() for cell in row] for row in csv.reader(lines, delimiter=delimiter)]
    else:
        raise ValueError("Choose auto, whitespace, or a one-character delimiter.")
    widths = Counter(len(row) for row in rows if len(row) >= 2)
    if not widths:
        raise ValueError("Expected at least two columns.")
    width = widths.most_common(1)[0][0]
    header_index = None
    for i, row in enumerate(rows[:100]):
        if len(row) != width:
            continue
        try:
            for cell in row:
                _numeric(cell, decimal_comma)
        except ValueError:
            if all(row) and len(set(row)) == len(row):
                header_index = i
                break
    if header_index is None:
        raise ValueError("A unique, nonempty header row is required.")
    headers = rows[header_index]
    data = rows[header_index + 1:]
    return {"file": str(path), "encoding": encoding, "delimiter": delimiter,
            "columns": headers, "rows": data[offset:offset + limit], "row_count": len(data),
            "offset": offset, "next_offset": offset + limit if offset + limit < len(data) else None,
            "decimal_comma": decimal_comma}


def samples(path, time_column, x_column, y_column=None, delimiter=None, decimal_comma=False, track_name=""):
    table = read_table(path, delimiter, 50000, decimal_comma=decimal_comma)
    if table["next_offset"] is not None:
        raise ValueError("Analysis supports at most 50000 rows. Split the input table first.")
    headers = table["columns"]
    def index(name):
        matches = [i for i, h in enumerate(headers) if h.casefold() == name.strip().casefold()]
        if len(matches) != 1:
            raise ValueError(f"Column {name!r} must match uniquely. Available: {headers}")
        return matches[0]
    indices = [index(time_column), index(x_column)] + ([index(y_column)] if y_column else [])
    track_index = index("track") if track_name else None
    status_matches = [i for i, h in enumerate(headers) if h.casefold() == "status"]
    if len(status_matches) > 1:
        raise ValueError("Status column must be unique.")
    status_index = status_matches[0] if status_matches else None
    values, skipped = [], 0
    for row in table["rows"]:
        if track_index is not None and (len(row) <= track_index or row[track_index].strip() != track_name.strip()):
            continue
        if status_index is not None and (len(row) <= status_index or row[status_index].strip().casefold() in ("lost", "review")):
            skipped += 1
            continue
        try:
            values.append([_numeric(row[i], decimal_comma) for i in indices])
        except (ValueError, IndexError):
            skipped += 1
    if len(values) < 2:
        raise ValueError("At least two complete finite rows are required.")
    data = np.array(values, dtype=float)
    if track_name:
        data = data[np.argsort(data[:, 0], kind="stable")]
    if np.any(np.diff(data[:, 0]) <= 0):
        raise ValueError("Time values must be unique and increasing for the selected track.")
    return table, data, skipped


def derivative(t, position):
    return np.gradient(position, t, edge_order=2 if len(t) >= 3 else 1)


def analyze_motion(path, time_column, x_column, y_column=None, delimiter=None, decimal_comma=False, track_name=""):
    table, data, skipped = samples(path, time_column, x_column, y_column, delimiter, decimal_comma, track_name)
    t = data[:, 0]
    result = {"file": table["file"], "sample_count": len(t), "skipped_rows": skipped,
              "time_range": [float(t[0]), float(t[-1])], "time_samples": t.tolist(),
              "method": "second-order unequal-step finite differences (first-order for only two samples)",
              "warning": "Differentiation amplifies measurement noise. Units follow input; calibrate pixels before reporting SI quantities."}
    velocities = []
    for i, axis in enumerate(["x", "y"][:data.shape[1] - 1], 1):
        p = data[:, i]
        v = derivative(t, p)
        a = derivative(t, v) if len(t) >= 3 else None
        velocities.append(v)
        result[axis] = {"position": p.tolist(), "displacement_from_initial": (p - p[0]).tolist(),
                        "velocity": v.tolist(),
                        "acceleration": a.tolist() if a is not None else None,
                        "mean_velocity": float((p[-1] - p[0]) / (t[-1] - t[0]))}
    result["speed"] = np.sqrt(np.sum(np.square(velocities), axis=0)).tolist()
    result["displacement_magnitude_from_initial"] = (np.sqrt(np.sum(np.square(data[:, 1:] - data[0, 1:]), axis=1))).tolist()
    return result


def fit_motion(path, time_column, x_column, y_column=None, degree=2, delimiter=None, decimal_comma=False, track_name=""):
    if degree not in (1, 2, 3):
        raise ValueError("degree must be 1, 2 or 3.")
    table, data, skipped = samples(path, time_column, x_column, y_column, delimiter, decimal_comma, track_name)
    if len(data) < degree + 1:
        raise ValueError(f"Need at least {degree + 1} complete samples.")
    t = data[:, 0]
    tau = t - t[0]
    span = tau[-1]
    scaled = tau / span
    output = {"file": table["file"], "sample_count": len(t), "skipped_rows": skipped, "degree": degree,
              "time_origin": float(t[0]), "model": "p(t) = sum(c[k] * (t-time_origin)^k)",
              "warning": "Coefficient standard errors assume independent, equal-variance residuals and ignore calibration uncertainty. A good fit alone does not establish a physical law."}
    design = np.polynomial.polynomial.polyvander(scaled, degree)
    for i, axis in enumerate(["x", "y"][:data.shape[1] - 1], 1):
        y = data[:, i]
        c, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
        if rank != degree + 1:
            raise ValueError("Fit is numerically rank-deficient.")
        residuals = y - design @ c
        rss = float(residuals @ residuals)
        total = float(np.sum((y - np.mean(y)) ** 2))
        transform = np.array([span ** k for k in range(degree + 1)])
        c = c / transform
        se = None
        if len(t) > degree + 1:
            # QR-based least squares avoids squaring the design condition number.
            _, triangular = np.linalg.qr(design, mode="reduced")
            inverse_triangular = np.linalg.solve(triangular, np.eye(degree + 1))
            cov = inverse_triangular @ inverse_triangular.T * rss / (len(t) - degree - 1)
            se = (np.sqrt(np.maximum(0, np.diag(cov))) / transform).tolist()
        output[axis] = {"coefficients_low_to_high": c.tolist(), "coefficient_standard_errors": se,
                        "r_squared": 1 - rss / total if total > 0 else None,
                        "rmse": math.sqrt(rss / len(t)), "residuals": residuals.tolist(),
                        "initial_velocity": float(c[1]), "initial_acceleration": float(2 * c[2]) if degree >= 2 else None}
    return output

