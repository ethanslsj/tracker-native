(() => {
  const B = "#205dd8",
    O = "#ca5b16",
    NS = "http://www.w3.org/2000/svg";
  let clip = 0;
  function style() {
    if (document.getElementById("tml-plot-style")) return;
    const s = document.createElement("style");
    s.id = "tml-plot-style";
    s.textContent =
      '.tml-plot{max-width:1000px;min-width:300px;width:100%;margin:auto;color:#17283e;font:13px/1.45 "Instrument Sans","Segoe UI","Microsoft YaHei",sans-serif}.tml-plot *{box-sizing:border-box}.tml-plot button,.tml-plot input{font:inherit;color:inherit}.tml-plot .controls{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:8px}.tml-plot button{border:1px solid #aebdd0;border-radius:4px;background:white;min-height:32px;padding:4px 9px;cursor:pointer;font-weight:600}.tml-plot button[aria-pressed=true]{background:#205dd8;color:white}.tml-plot button:disabled{opacity:.45}.tml-plot .spacer{flex:1}.tml-plot label{display:flex;align-items:center;gap:4px;color:#425870;white-space:nowrap}.tml-plot input{width:72px;min-height:31px;padding:4px;border:1px solid #aebdd0;border-radius:4px}.tml-plot .wrap{width:100%;min-width:300px;overflow:hidden;border:1px solid #d5deea;background:white}.tml-plot svg{width:100%;height:auto;display:block;touch-action:none;user-select:none}.tml-plot .read{min-height:36px;padding:7px 2px;color:#263b54;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.tml-plot .note{color:#536880}.tml-plot .error{color:#9a3f15}@media(max-width:520px){.tml-plot input{width:60px}.tml-plot .spacer{flex-basis:100%}}';
    document.head.append(s);
  }
  function el(n, a = {}) {
    const e = document.createElementNS(NS, n);
    for (const k in a) e.setAttribute(k, a[k]);
    return e;
  }
  function text(p, t, x, y, a = {}) {
    const e = el("text", { x, y, ...a });
    e.textContent = t;
    p.append(e);
    return e;
  }
  function valid(a) {
    return Array.isArray(a) && a.every(Number.isFinite);
  }
  function fmt(x) {
    return Number.isFinite(x) ? String(Number(x.toPrecision(5))) : '—';
  }
  function prepare(a) {
    if (!a || !Array.isArray(a.frames) || !Array.isArray(a.time_s))
      throw Error("分析结果缺少帧号或时间数据。");
    const n = a.frames.length;
    if (n < 2 || a.time_s.length !== n || !valid(a.frames) || !valid(a.time_s))
      throw Error("帧号或时间数据无效。");
    for (const k of ["x_world", "y_world", "velocity_x", "velocity_y"])
      if (!valid(a[k]) || a[k].length !== n) throw Error(k + " 数据无效。");
    const px = a.polynomial_coefficients?.x?.median,
      py = a.polynomial_coefficients?.y?.median,
      t0 = Number(a.time_origin_s);
    if (!valid(px) || !valid(py) || !Number.isFinite(t0))
      throw Error("拟合系数或时间原点缺失。");
    const evalp = (c, t, order = 0) =>
        c.slice(order).reduce((s, v, j) => {
          const p = j + order,
            f = order === 0 ? 1 : order === 1 ? p : p * (p - 1);
          return s + v * f * Math.pow(t - t0, p - order);
        }, 0),
      fx = a.fitted_x ?? a.time_s.map((t) => evalp(px, t)),
      fy = a.fitted_y ?? a.time_s.map((t) => evalp(py, t)),
      fvx = a.time_s.map((t) => evalp(px, t, 1)),
      fvy = a.time_s.map((t) => evalp(py, t, 1)),
      fax = a.time_s.map((t) => evalp(px, t, 2)),
      fay = a.time_s.map((t) => evalp(py, t, 2));
    const d = {
      f: a.frames.map(Number),
      t: a.time_s.map(Number),
      x: a.x_world.map(Number),
      y: a.y_world.map(Number),
      vx: a.velocity_x.map(Number),
      vy: a.velocity_y.map(Number),
      fx,
      fy,
      fvx,
      fvy,
      fax,
      fay,
      rx: a.x_world.map((v, i) => v - fx[i]),
      ry: a.y_world.map((v, i) => v - fy[i]),
      px,
      py,
      ci: a.uncertainty_95 || {},
      u: String(a.unit || ""),
      ax: a.acceleration_x,
      ay: a.acceleration_y,
    };
    if (d.ax != null || d.ay != null) {
      if (
        !valid(d.ax) ||
        !valid(d.ay) ||
        d.ax.length !== n ||
        d.ay.length !== n
      )
        throw Error("加速度数据不完整。");
    }
    return d;
  }
  function getSpec(k, d) {
    if (k === "a" && d.ax == null) return null;
    const fs =
        k === "p"
          ? [
              ["x", "x_world", "x", B, d.fx],
              ["y", "y_world", "y", O, d.fy],
            ]
          : k === "v"
            ? [
                ["vx", "velocity_x", "vₓ", B, d.fvx],
                ["vy", "velocity_y", "vᵧ", O, d.fvy],
              ]
            : k === "a"
              ? [
                  ["ax", "acceleration_x", "aₓ", B, d.fax],
                  ["ay", "acceleration_y", "aᵧ", O, d.fay],
                ]
              : [
                  ["rx", null, "x 残差", B],
                  ["ry", null, "y 残差", O],
                ],
      u = k === "v" ? d.u + "/s" : k === "a" ? d.u + "/s²" : d.u;
    return {
      k,
      unit: u,
      title:
        k === "p"
          ? "位置 x/y-t"
          : k === "v"
            ? "速度 v-t"
            : k === "a"
              ? "加速度 a-t"
              : "拟合残差",
      zero: k === "r",
      s: fs.map(([key, ci, label, color, fit]) => ({
        key,
        label,
        color,
        v: d[key],
        fit,
        lo: ci && d.ci[ci]?.low_95,
        hi: ci && d.ci[ci]?.high_95,
      })),
    };
  }
  function ext(v, z) {
    const a = v.flat().filter(Number.isFinite);
    if (!a.length) return [-1, 1];
    let l = Math.min(...a),
      h = Math.max(...a);
    if (z) {
      l = Math.min(l, 0);
      h = Math.max(h, 0);
    }
    if (l === h) {
      const q = Math.abs(l) * 0.1 || 1;
      l -= q;
      h += q;
    }
    const q = (h - l) * 0.06;
    return [l - q, h + q];
  }
  function renderPlot(container, analysis, onFrame) {
    if (!(container instanceof Element))
      throw TypeError("container 必须是 DOM 元素。");
    style();
    const d = prepare(analysis),
      root = document.createElement("div");
    root.className = "tml-plot";
    const controls = document.createElement("div");
    controls.className = "controls";
    root.append(controls);
    let kind = "p",
      view = null,
      hover = -1,
      drag = null,
      chart;
    const buttons = {};
    for (const [k, label] of [
      ["p", "x/y-t"],
      ["v", "v-t"],
      ["a", "a-t"],
      ["r", "残差"],
    ]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.onclick = () => {
        kind = k;
        view = null;
        draw();
      };
      buttons[k] = b;
      controls.append(b);
    }
    const spacer = document.createElement("span");
    spacer.className = "spacer";
    controls.append(spacer);
    function input(label) {
      const l = document.createElement("label");
      l.append(document.createTextNode(label));
      const i = document.createElement("input");
      i.type = "number";
      i.step = "any";
      i.setAttribute("aria-label", label);
      l.append(i);
      controls.append(l);
      return i;
    }
    const xmin = input("t min"),
      xmax = input("t max"),
      ymin = input("y min"),
      ymax = input("y max");
    const apply = document.createElement("button"),
      reset = document.createElement("button"),
      csv = document.createElement("button");
    apply.textContent = "应用";
    reset.textContent = "复位";
    csv.textContent = "下载分析 CSV";
    controls.append(apply, reset, csv);
    const wrap = document.createElement("div");
    wrap.className = "wrap";
    const svg = el("svg", { viewBox: "0 0 900 430", role: "img" });
    wrap.append(svg);
    root.append(wrap);
    const read = document.createElement("div");
    read.className = "read note";
    root.append(read);
    container.replaceChildren(root);
    const W = 900,
      H = 430,
      p = { x: 74, y: 39, w: 801, h: 329 };
    let xy = (v) => p.x + ((v - view.x0) / (view.x1 - view.x0)) * p.w,
      yy = (v) => p.y + ((view.y1 - v) / (view.y1 - view.y0)) * p.h,
      xt = (x) => view.x0 + ((x - p.x) / p.w) * (view.x1 - view.x0),
      yt = (y) => view.y1 - ((y - p.y) / p.h) * (view.y1 - view.y0);
    function auto() {
      const q = ext(
        chart.s.flatMap((s) => [s.v, s.fit || [], s.lo || [], s.hi || []]),
        chart.zero,
      );
      return { x0: Math.min(...d.t), x1: Math.max(...d.t), y0: q[0], y1: q[1] };
    }
    function ticks(l, h, n) {
      const r = (h - l) / (n - 1),
        p10 = Math.pow(10, Math.floor(Math.log10(r))),
        q = r / p10,
        step = (q <= 1 ? 1 : q <= 2 ? 2 : q <= 5 ? 5 : 10) * p10,
        a = [];
      for (let v = Math.ceil(l / step) * step; a.length < 30 && v <= h + step * 1e-9; v += step)
        a.push(v);
      return a;
    }
    function draw() {
      chart = getSpec(kind, d);
      for (const k in buttons) {
        buttons[k].setAttribute("aria-pressed", String(k === kind));
        buttons[k].disabled = k === "a" && !getSpec("a", d);
      }
      if (!chart) {
        svg.replaceChildren();
        read.textContent = "此分析未包含加速度数据。";
        return;
      }
      if (!view || !(view.x1 > view.x0 && view.y1 > view.y0) || !Number.isFinite(view.x1-view.x0 + view.y1-view.y0)) view = auto();
      xmin.value = fmt(view.x0);
      xmax.value = fmt(view.x1);
      ymin.value = fmt(view.y0);
      ymax.value = fmt(view.y1);
      svg.replaceChildren();
      svg.setAttribute("aria-label", chart.title + "图");
      const id = "tmlclip" + ++clip,
        defs = el("defs"),
        cp = el("clipPath", { id });
      cp.append(el("rect", { x: p.x, y: p.y, width: p.w, height: p.h }));
      defs.append(cp);
      svg.append(
        defs,
        el("rect", { x: 0, y: 0, width: W, height: H, fill: "white" }),
      );
      text(svg, chart.title, W / 2, 23, {
        "text-anchor": "middle",
        "font-size": 16,
        "font-weight": 700,
        fill: "#17283e",
      });
      for (const v of ticks(view.x0, view.x1, 7)) {
        let x = xy(v);
        svg.append(
          el("line", {
            x1: x,
            y1: p.y,
            x2: x,
            y2: p.y + p.h,
            stroke: "#e2e8f0",
          }),
        );
        text(svg, fmt(v), x, p.y + p.h + 19, {
          "text-anchor": "middle",
          fill: "#536880",
          "font-size": 11,
        });
      }
      for (const v of ticks(view.y0, view.y1, 6)) {
        let y = yy(v);
        svg.append(
          el("line", {
            x1: p.x,
            y1: y,
            x2: p.x + p.w,
            y2: y,
            stroke: "#e2e8f0",
          }),
        );
        text(svg, fmt(v), p.x - 9, y + 4, {
          "text-anchor": "end",
          fill: "#536880",
          "font-size": 11,
        });
      }
      svg.append(
        el("line", {
          x1: p.x,
          y1: p.y + p.h,
          x2: p.x + p.w,
          y2: p.y + p.h,
          stroke: "#50627a",
          "stroke-width": 1.4,
        }),
        el("line", {
          x1: p.x,
          y1: p.y,
          x2: p.x,
          y2: p.y + p.h,
          stroke: "#50627a",
          "stroke-width": 1.4,
        }),
      );
      text(svg, "t (s)", p.x + p.w / 2, H - 14, {
        "text-anchor": "middle",
        fill: "#263b54",
      });
      const yl = text(
        svg,
        chart.title.split(" ")[0] + " (" + chart.unit + ")",
        17,
        p.y + p.h / 2,
        {
          transform: "rotate(-90 17 " + (p.y + p.h / 2) + ")",
          "text-anchor": "middle",
          fill: "#263b54",
        },
      );
      let lx = p.x;
      for (const s of chart.s) {
        svg.append(
          el("line", {
            x1: lx,
            y1: p.y - 8,
            x2: lx + 20,
            y2: p.y - 8,
            stroke: s.color,
            "stroke-width": 2.5,
          }),
        );
        text(svg, s.label + (s.lo ? " · 95%区间" : ""), lx + 25, p.y - 4, {
          fill: s.color,
          "font-size": 11,
        });
        lx += s.lo ? 145 : 100;
        if (s.fit) {
          svg.append(
            el("line", {
              x1: lx,
              y1: p.y - 8,
              x2: lx + 20,
              y2: p.y - 8,
              stroke: s.color,
              "stroke-dasharray": "6 4",
              "stroke-width": 2,
            }),
          );
          text(svg, s.label + "拟合", lx + 24, p.y - 4, {
            fill: "#536880",
            "font-size": 11,
          });
          lx += 112;
        }
      }
      const g = el("g", { "clip-path": "url(#" + id + ")" });
      svg.append(g);
      if (chart.zero && view.y0 <= 0 && view.y1 >= 0)
        g.append(
          el("line", {
            x1: p.x,
            y1: yy(0),
            x2: p.x + p.w,
            y2: yy(0),
            stroke: "#66788d",
            "stroke-dasharray": "5 4",
          }),
        );
      for (const s of chart.s) {
        if (s.lo && s.hi) {
          const a = [];
          for (let i = 0; i < d.t.length; i++)
            a.push(xy(d.t[i]) + "," + yy(s.hi[i]));
          for (let i = d.t.length - 1; i >= 0; i--)
            a.push(xy(d.t[i]) + "," + yy(s.lo[i]));
          g.append(
            el("polygon", {
              points: a.join(" "),
              fill: s.color,
              "fill-opacity": 0.13,
            }),
          );
        }
        if (s.fit)
          g.append(
            el("polyline", {
              points: s.fit.map((v, i) => xy(d.t[i]) + "," + yy(v)).join(" "),
              fill: "none",
              stroke: s.color,
              "stroke-width": 2,
              "stroke-dasharray": "7 5",
            }),
          );
        g.append(
          el("polyline", {
            points: s.v.map((v, i) => xy(d.t[i]) + "," + yy(v)).join(" "),
            fill: "none",
            stroke: s.color,
            "stroke-width": 2.2,
          }),
        );
        for (let i = 0; i < d.t.length; i += Math.ceil(d.t.length / 400))
          g.append(
            el("circle", {
              cx: xy(d.t[i]),
              cy: yy(s.v[i]),
              r: d.t.length > 300 ? 1.8 : 2.7,
              fill: s.color,
            }),
          );
      }
      if (hover >= 0 && hover < d.t.length) {
        const x = xy(d.t[hover]);
        g.append(
          el("line", {
            x1: x,
            y1: p.y,
            x2: x,
            y2: p.y + p.h,
            stroke: "#687b91",
            "stroke-dasharray": "3 4",
          }),
        );
        for (const s of chart.s)
          g.append(
            el("circle", {
              cx: x,
              cy: yy(s.v[hover]),
              r: 4,
              fill: s.color,
              stroke: "white",
              "stroke-width": 1.5,
            }),
          );
        showPoint(hover);
      } else {
        read.className = "read note";
        read.textContent =
          (kind === "p"
            ? "虚线为位置拟合。"
            : kind === "r"
              ? "残差 = 实测位置 − 拟合值，虚线为零线。"
              : "") +
          "单位 " +
          (chart.unit || "未标注") +
          (kind === "r" ? "。" : "。阴影为拟合的 95% 区间。") + "拖动平移，滚轮缩放，点击样本跳帧。";
      }
    }
    function showPoint(i) {
      read.className = "read";
      read.textContent =
        "帧 " +
        d.f[i] +
        " · t=" +
        fmt(d.t[i]) +
        " s　" +
        chart.s
          .map(
            (s) =>
              s.label +
              " " +
              fmt(s.v[i]) +
              (s.lo
                ? "，95% [" + fmt(s.lo[i]) + ", " + fmt(s.hi[i]) + "]"
                : "") +
              (s.fit ? "，拟合 " + fmt(s.fit[i]) : ""),
          )
          .join("　");
    }
    apply.onclick = () => {
      const a = [xmin, xmax, ymin, ymax].map((i) => Number(i.value));
      if (!a.every(Number.isFinite) || a[0] >= a[1] || a[2] >= a[3]) {
        read.className = "read error";
        read.textContent = "轴范围需为有限数值且最小值小于最大值。";
        return;
      }
      view = { x0: a[0], x1: a[1], y0: a[2], y1: a[3] };
      draw();
    };
    for (const i of [xmin, xmax, ymin, ymax])
      i.onkeydown = (e) => {
        if (e.key === "Enter") apply.click();
      };
    reset.onclick = () => {
      view = auto();
      draw();
    };
    function coords(e) {
      const r = svg.getBoundingClientRect();
      return {
        x: ((e.clientX - r.left) * W) / r.width,
        y: ((e.clientY - r.top) * H) / r.height,
      };
    }
    function nearest(t) {
      let l = 0,
        h = d.t.length - 1;
      while (l < h) {
        const m = (l + h) >> 1;
        if (d.t[m] < t) l = m + 1;
        else h = m;
      }
      return l > 0 && Math.abs(d.t[l - 1] - t) < Math.abs(d.t[l] - t)
        ? l - 1
        : l;
    }
    svg.onpointerdown = (e) => {
      if (e.button !== 0) return;
      svg.setPointerCapture(e.pointerId);
      const q = coords(e);
      drag = { ...q, view: { ...view }, moved: false };
    };
    svg.onpointermove = (e) => {
      const q = coords(e);
      if (drag) {
        if (Math.abs(q.x - drag.x) > 3 || Math.abs(q.y - drag.y) > 3)
          drag.moved = true;
        if (drag.moved) {
          const dx = ((q.x - drag.x) / p.w) * (drag.view.x1 - drag.view.x0),
            dy = ((q.y - drag.y) / p.h) * (drag.view.y1 - drag.view.y0);
          view = {
            x0: drag.view.x0 - dx,
            x1: drag.view.x1 - dx,
            y0: drag.view.y0 + dy,
            y1: drag.view.y1 + dy,
          };
          draw();
        }
        return;
      }
      if (q.x >= p.x && q.x <= p.x + p.w && q.y >= p.y && q.y <= p.y + p.h) {
        const i = nearest(xt(q.x));
        if (i !== hover) {
          hover = i;
          draw();
        }
      }
    };
    svg.onpointerup = (e) => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      if (!moved) {
        const q = coords(e);
        if (q.x >= p.x && q.x <= p.x + p.w && q.y >= p.y && q.y <= p.y + p.h) {
          const i = nearest(xt(q.x));
          hover = i;
          draw();
          if (typeof onFrame === "function") onFrame(d.f[i]);
        }
      }
    };
    svg.onpointercancel = () => (drag = null);
    svg.onpointerleave = () => {
      if (!drag && hover !== -1) {
        hover = -1;
        draw();
      }
    };
    svg.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const q = coords(e),
          f = Math.exp(Math.max(-2, Math.min(2, e.deltaY * 0.0015))),
          ax = xt(q.x),
          ay = yt(q.y);
        view = {
          x0: ax + (view.x0 - ax) * f,
          x1: ax + (view.x1 - ax) * f,
          y0: ay + (view.y0 - ay) * f,
          y1: ay + (view.y1 - ay) * f,
        };
        draw();
      },
      { passive: false },
    );
    csv.onclick = () => {
      const c = d.ci,
        cols = [
          ["frame", d.f],
          ["time_s", d.t],
          ["x_world", d.x],
          ["x_fit", d.fx],
          ["x_residual", d.rx],
          ["x_low_95", c.x_world?.low_95],
          ["x_high_95", c.x_world?.high_95],
          ["y_world", d.y],
          ["y_fit", d.fy],
          ["y_residual", d.ry],
          ["y_low_95", c.y_world?.low_95],
          ["y_high_95", c.y_world?.high_95],
          ["velocity_x", d.vx],
          ["velocity_x_low_95", c.velocity_x?.low_95],
          ["velocity_x_high_95", c.velocity_x?.high_95],
          ["velocity_y", d.vy],
          ["velocity_y_low_95", c.velocity_y?.low_95],
          ["velocity_y_high_95", c.velocity_y?.high_95],
          ["acceleration_x", d.ax],
          ["acceleration_x_low_95", c.acceleration_x?.low_95],
          ["acceleration_x_high_95", c.acceleration_x?.high_95],
          ["acceleration_y", d.ay],
          ["acceleration_y_low_95", c.acceleration_y?.low_95],
          ["acceleration_y_high_95", c.acceleration_y?.high_95],
        ],
        lines = [
          cols
            .map((c) => c[0])
            .concat("unit")
            .join(","),
        ];
      for (let i = 0; i < d.f.length; i++)
        lines.push(
          cols
            .map((c) => (c[1] && c[1][i] != null ? c[1][i] : ""))
            .concat('"' + d.u.replace(/"/g, '""') + '"')
            .join(","),
        );
      const blob = new Blob(["\uFEFF" + lines.join("\r\n")], {
          type: "text/csv;charset=utf-8",
        }),
        url = URL.createObjectURL(blob),
        a = document.createElement("a");
      a.href = url;
      a.download = "tracker-motion-analysis.csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
    draw();
    return {
      reset() {
        view = null;
        hover = -1;
        draw();
      },
      update(next) {
        const nd = prepare(next);
        Object.assign(d, nd);
        view = null;
        hover = -1;
        draw();
      },
    };
  }
  window.renderPlot = renderPlot;
})();
