"""HTML / SVG pieces for the web UI ("studio dark" look). No gradio import here."""
from __future__ import annotations

from .i18n import tr as _tr

import html
import json
import math

import numpy as np
from pathlib import Path
import soundfile as sf

# palette
BG = "#1A1918"
PANEL = "#242320"
LINE = "#363431"
TEXT = "#E8E6E3"
TEXT_HI = "#F4F2EE"
MUTED = "#9C998F"
FAINT = "#75726C"
ACCENT = "#D97757"
GOOD = "#5FD39A"
WARN = "#F08A5D"

NUM_FONT = "'Bahnschrift','Segoe UI','Helvetica Neue',sans-serif"
MONO_FONT = "Consolas,'JetBrains Mono',Menlo,monospace"

METRONOME_ICON = ('<svg width="24" height="24" viewBox="0 0 256 256" fill="none" aria-hidden="true">'  # the TT logo
                  f'<line x1="52" y1="116" x2="204" y2="116" stroke="{LINE}" stroke-width="10"/>'
                  f'<line x1="52" y1="156" x2="204" y2="156" stroke="{LINE}" stroke-width="10"/>'
                  f'<g stroke="{TEXT_HI}" stroke-width="22" stroke-linecap="round"><line x1="52" y1="76" x2="204" y2="76"/>'
                  '<line x1="94" y1="76" x2="94" y2="190"/><line x1="162" y1="76" x2="162" y2="190"/></g>'
                  '<circle cx="162" cy="156" r="24" fill="#D97757"/></svg>')


def esc(s) -> str:
    return html.escape(str(s))


def logo_html() -> str:
    return (f'<div class="tt-logo">{METRONOME_ICON}<span>TempoTamer</span></div>')


def status_html(rows) -> str:
    """rows: [(label, value, ok)] where ok is True / False / None (neutral)."""
    out = ['<div class="tt-status">']
    for label, value, ok in rows:
        color = GOOD if ok is True else (WARN if ok is False else TEXT)
        out.append(f'<div><span>{esc(label)}</span><span style="color:{color}" translate="no" '
                   f'class="notranslate">{esc(value)}</span></div>')
    out.append("</div>")
    return "".join(out)


def page_header(title: str, subtitle: str) -> str:
    return (f'<div class="tt-head"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>')


METER_SEGMENTS = 12


def meter_html(frac: float, accent: bool = True) -> str:
    """Segmented level bar (the B2 design): rounded cells, lit up to frac (0..1)."""
    try:
        frac = float(frac)
    except (TypeError, ValueError):
        frac = 0.0
    frac = min(1.0, max(0.0, frac))  # NaN falls through min/max as nan
    lit = 0 if frac != frac else round(frac * METER_SEGMENTS)
    cells = "".join(f'<i class="{"tt-on" if i < lit else ""}"></i>' for i in range(METER_SEGMENTS))
    return f'<div class="tt-meter{"" if accent else " tt-meter-dim"}" data-lit="{lit}">{cells}</div>'


def stats_html(items) -> str:
    """items: [(label, value, unit, note, accent: bool[, meter])]

    meter: optional 0..1, drawn as a segmented level bar under the note (None = no bar).
    """
    cells = []
    for item in items:
        label, value, unit, note, accent = item[:5]
        meter = item[5] if len(item) > 5 else None
        busy = " tt-pending" if str(value) == "…" else ""
        cells.append(
            f'<div class="tt-stat{busy}"><span class="tt-stat-label">{esc(label)}</span>'
            f'<span class="tt-stat-value{" tt-long" if len(str(value)) > 6 else ""}" '
            f'style="color:{ACCENT if accent else TEXT_HI}">{esc(value)}'
            f'<small>{esc(unit)}</small></span><span class="tt-stat-note">{esc(note)}</span>'
            f'{meter_html(meter) if meter is not None else ""}</div>')
    return f'<div class="tt-stats">{"".join(cells)}</div>'


EMPTY_STATS = stats_html([
    (_tr("DAW 工程速度设成"), "—", "BPM", _tr("锁定后显示"), True, 0),
    (_tr("原曲速度漂移"), "—", "BPM", _tr("原曲每一段的速度范围"), False, 0),
    (_tr("锁定后拍点误差"), "—", "ms", _tr("越小越准"), False, 0),
    (_tr("小节对齐"), "—", "", _tr("小节第一拍对上小节线"), False, 0),
    (_tr("调性"), "—", "", _tr("锁定后显示"), False),
])


def empty_panel(text: str, height: int = 120) -> str:
    return f'<div class="tt-empty" style="height:{height}px">{esc(text)}</div>'


def _fmt_time(sec: float) -> str:
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


def wave_svg(path: str, first_beat: float, spb: float, free=(), pad: float = 0.0,
             beats_per_bar: int = 4, width: int = 1000, height: int = 120, time_map=None,
             key_changes=None) -> str:
    """Waveform of the locked file with the beat grid and kept-as-played spans."""
    try:
        y, sr = sf.read(path, always_2d=True, dtype="float32")
    except Exception:
        return empty_panel(_tr("波形读取失败"), height)
    mono = np.abs(y.mean(axis=1))
    dur = len(mono) / sr
    bins = 260
    edges = np.linspace(0, len(mono), bins + 1).astype(int)
    peaks = np.array([mono[a:b].max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    peaks = peaks / (peaks.max() + 1e-9)
    px = lambda t: t / dur * width  # noqa: E731
    parts = [_tr("<svg viewBox=\"0 0 {0} {1}\" preserveAspectRatio=\"none\" class=\"tt-wave\" role=\"img\" aria-label=\"锁定后的波形、拍子网格和保留原样的段落\">", width, height)]
    for a, b in free:                                   # kept-as-played spans (original time + pad)
        parts.append(f'<rect x="{px(a + pad):.1f}" y="0" width="{max(1, px(b - a)):.1f}" '
                     f'height="{height}" fill="#ffffff" fill-opacity="0.10"></rect>')
    n_beats = int((dur - first_beat) / spb) + 1
    k0 = int(round(first_beat / spb))
    if n_beats < 900:                                   # beat grid (bar lines stronger)
        for k in range(n_beats):
            x = px(first_beat + k * spb)
            op = 0.38 if (k0 + k) % beats_per_bar == 0 else 0.12
            parts.append(f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{height}" stroke="{ACCENT}" '
                         f'stroke-opacity="{op}" stroke-width="1"></line>')
    mid = height / 2
    d = []
    for i, p in enumerate(peaks):
        x = (i + 0.5) / bins * width
        a = max(1.0, p * (mid - 4))
        d.append(f"M{x:.1f},{mid - a:.1f}V{mid + a:.1f}")
    parts.append(f'<path d="{"".join(d)}" stroke="#CFCBC3" stroke-opacity="0.8" stroke-width="2.4"></path>')
    for t, _name in key_changes or []:                   # key changes (locked-file time)
        x = px(t)
        parts.append(f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{height}" stroke="{GOOD}" '
                     f'stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"></line>')
    # playhead, moved by PLAYHEAD_JS while player A or B plays
    parts.append(f'<line class="tt-ph" x1="0" y1="0" x2="0" y2="{height}" stroke="#FFFFFF" '
                 f'stroke-width="2.5" vector-effect="non-scaling-stroke" style="display:none"></line>')
    parts.append("</svg>")
    ticks = "".join(f"<span>{_fmt_time(dur * q / 4)}</span>" for q in range(5))
    legend = (_tr("<div class=\"tt-legend\"><span><i style=\"background:{0};opacity:.6\"></i>拍子网格（亮线 = 小节线）</span><span><i style=\"background:#4A4743\"></i>保留原样的段落</span>", ACCENT)
              + (_tr("<span><i style=\"background:{0}\"></i>转调</span>", GOOD) if key_changes else '') +
              _tr("<span><i style=\"background:#fff\"></i>播放位置（A、B 都会同步，点波形可跳转）</span></div>"))
    src, dst = time_map if time_map else ([0.0, dur], [0.0, dur])
    keytags = "".join(f'<span class="tt-keytag" style="left:{t / dur * 100:.2f}%">→ {esc(n)}</span>'
                      for t, n in (key_changes or []))
    data = html.escape(json.dumps({"dur": round(dur, 3), "src": list(src), "dst": list(dst)}), quote=True)
    return (f'<div class="tt-panel tt-wavebox" data-map="{data}">{legend}'
            f'<div class="tt-wavewrap">{"".join(parts)}{keytags}<div class="tt-phlabel"></div></div>'
            f'<div class="tt-axis">{ticks}</div></div>')


def timbre_html(timbres: dict) -> str:
    """Table: stem | sounds like | runner-up | sections that sound different."""
    from .timbre import fmt_time
    if not timbres:
        return ""
    rows = []
    for stem, t in timbres.items():
        if t.silent:
            main, alt, ch = _tr("几乎没有声音"), "", ""
        else:
            main = esc(t.name)
            alt = esc(t.candidates[1][0]) if len(t.candidates) > 1 and " / " not in t.name else ""
            ch = _tr("，").join(_tr("{0} 像 {1}", fmt_time(x), esc(lab)) for x, lab in t.changes[:4])
        rows.append(f"<tr><td class='tt-tstem'>{esc(stem)}</td><td class='tt-tmain'>{main}</td>"
                    f"<td>{alt}</td><td>{ch}</td></tr>")
    return (_tr("<div class='tt-panel'><div class='tt-panel-head'><span>每条分轨的音色（听感像什么）</span></div><p class='tt-tnote'>导入 DAW 时，在你自己的音源库里找同类音色就行；MIDI 轨道名和 GM 音色已按此设置。</p><div class='tt-tscroll'><table class='tt-timbre'><thead><tr><th>分轨</th><th>听感最像</th><th>其次</th><th>听起来不一样的段落</th></tr></thead><tbody>{0}</tbody></table></div></div>", ''.join(rows)))


def stemmix_html(res) -> str:
    """Table of what the stem balancer did, plus a plain summary."""
    rows = []
    for st in res.stems:
        name = esc(Path(st.path).stem)
        if st.silent:
            change, cls = _tr("几乎没有声音，没动"), ""
        elif abs(st.gain_db) < 0.3:
            change, cls = _tr("比例正常，保持原样"), ""
        elif st.gain_db < 0:
            change, cls = _tr("调小 {0:.1f} dB", -st.gain_db), "tt-down"
        else:
            change, cls = _tr("调大 {0:.1f} dB", st.gain_db), "tt-up"
        before = "—" if st.silent else f"{st.lufs_before:.1f}"
        rows.append(f"<tr><td class='tt-tstem'>{name}</td><td class='tt-tmain'>{esc(st.label)}</td>"
                    f"<td>{before}</td><td class='{cls}'>{change}</td></tr>")
    lines = []
    if res.vocal_ratio_before is not None:
        lines.append(_tr("人声比伴奏：配平前 {0:+.1f} dB → 配平后 {1:+.1f} dB（0 = 主唱和整个伴奏差不多响；明显低于 0 人声容易被埋）。", res.vocal_ratio_before, res.vocal_ratio_after))
    lines += res.notes
    note = "".join(f"<p class='tt-tnote'>{esc(t)}</p>" for t in lines)
    return (_tr("<div class='tt-panel'><div class='tt-panel-head'><span>每条分轨的调整</span><span style='color:{0}'>响度单位 LUFS，只修明显偏离常规比例的轨</span></div>{1}<div class='tt-tscroll'><table class='tt-timbre'><thead><tr><th>文件</th><th>识别为</th><th>原始响度</th><th>调整</th></tr></thead><tbody>{2}</tbody></table></div></div>", FAINT, note, ''.join(rows)))


def eq_svg(eq_db, width: int = 1000, height: int = 150) -> str:
    """EQ correction per 1/3 octave as a line around 0 dB."""
    from .master import REF_CENTRES
    if not eq_db:
        return empty_panel(_tr("母带后显示 EQ 调整"), height + 40)
    lo, hi = np.log2(25), np.log2(20000)
    px = lambda f: (np.log2(f) - lo) / (hi - lo) * width  # noqa: E731
    span = max(4.0, max(abs(v) for v in eq_db))
    py = lambda v: height / 2 - v / span * (height / 2 - 12)  # noqa: E731
    pts = " ".join(f"{px(f):.1f},{py(v):.1f}" for f, v in zip(REF_CENTRES, eq_db))
    grid = "".join(f'<line x1="{px(f):.1f}" y1="0" x2="{px(f):.1f}" y2="{height}" stroke="{LINE}"></line>'
                   for f in (100, 1000, 10000))
    zero = f'<line x1="0" y1="{height / 2}" x2="{width}" y2="{height / 2}" stroke="#4A4743"></line>'
    svg = (_tr("<svg viewBox=\"0 0 {0} {1}\" preserveAspectRatio=\"none\" class=\"tt-wave\" style=\"height:{2}px\" role=\"img\" aria-label=\"EQ 调整曲线\">{3}{4}<polyline points=\"{5}\" fill=\"none\" stroke=\"{6}\" stroke-width=\"2.5\" vector-effect=\"non-scaling-stroke\"></polyline></svg>", width, height, height, grid, zero, pts, ACCENT))
    ticks = "".join(f'<span style="position:absolute;left:{px(f) / width * 100:.1f}%;transform:translateX(-50%)">{t}</span>'
                    for f, t in ((100, "100 Hz"), (1000, "1 kHz"), (10000, "10 kHz")))
    legend = (_tr("<div class=\"tt-legend\"><span><i style=\"background:{0}\"></i>EQ 调整（上 = 提升，下 = 衰减，满格 ±{1:.0f} dB）</span></div>", ACCENT, span))
    return (f'<div class="tt-panel">{legend}{svg}'
            f'<div class="tt-axis" style="position:relative;height:18px;display:block">{ticks}</div></div>')


def dual_tempo_svg(before, after, target: float, width: int = 1000, height: int = 170, free=()) -> str:
    """Original vs locked tempo on the same axes. Smoothed with a ~4 s moving median (beat
    detection jitters by a few ms); lines break at gaps instead of bridging them; sections
    kept as they are (not locked) are shaded and carry no line."""
    xb, yb = before
    xa, ya = after
    if not xb:
        return empty_panel(_tr("锁定后显示速度曲线"), height + 40)

    def smooth(xs, ys, win=6.0, gap=2.5, trim=1.5, min_len=5.0):
        """Trimmed mean over `win` seconds (beat times come in 20 ms steps, so a median
        staircases); split at gaps; drop the unreliable edges next to gaps and tiny pieces."""
        xs, ys = np.asarray(xs, float), np.asarray(ys, float)
        if len(xs) == 0:
            return []
        segs, start = [], 0
        for k in range(1, len(xs) + 1):
            if k == len(xs) or xs[k] - xs[k - 1] > gap:
                sx, sy = xs[start:k], ys[start:k]
                start = k
                if len(sx) < 4:
                    continue
                keep = (sx >= sx[0] + (trim if sx[0] > 1.0 else 0)) & (sx <= sx[-1] - (trim if k < len(xs) else 0))
                sx, sy = sx[keep], sy[keep]
                if len(sx) < 4 or sx[-1] - sx[0] < min_len:
                    continue
                sm = []
                for x in sx:
                    w = sy[(sx >= x - win / 2) & (sx <= x + win / 2)]
                    lo_, hi_ = np.percentile(w, [15, 85])
                    w = w[(w >= lo_) & (w <= hi_)] if len(w) > 4 else w
                    sm.append(float(w.mean()))
                segs.append((list(sx), sm))
        return segs

    sb, sa = smooth(xb, yb), smooth(xa, ya) if xa else []
    allv = [v for _, ys in sb + sa for v in ys] + [target]
    lo, hi = float(np.percentile(allv, 2)), float(np.percentile(allv, 98))
    lo, hi = min(lo, target), max(hi, target)
    span = max(hi - lo, target * 0.12)  # at least ±6%, so beat-tracker jitter on a steady song reads as flat
    mid = (hi + lo) / 2
    lo, hi = mid - span * 0.6, mid + span * 0.6
    x1 = max(list(xb) + list(xa) + [b for _, b in free] + [1.0])
    px = lambda x: x / x1 * width  # noqa: E731
    py = lambda v: height - (min(max(v, lo), hi) - lo) / (hi - lo) * height  # noqa: E731

    def path(xs, ys):
        return "M" + " L".join(f"{px(x):.1f},{py(v):.1f}" for x, v in zip(xs, ys))

    shade = "".join(f'<rect x="{px(a):.1f}" y="0" width="{max(1.0, px(b) - px(a)):.1f}" height="{height}" '
                    f'fill="#4A4743" fill-opacity="0.35"></rect>' for a, b in free)
    parts = [_tr("<svg viewBox=\"0 0 {0} {1}\" preserveAspectRatio=\"none\" class=\"tt-curve\" role=\"img\" aria-label=\"速度曲线：原曲和锁定后\">", width, height),
             shade,
             f'<line x1="0" y1="{py(target):.1f}" x2="{width}" y2="{py(target):.1f}" stroke="#4A4743" '
             f'stroke-dasharray="5 6"></line>']
    for xs, ys in sb:
        parts.append(f'<path d="{path(xs, ys)}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
                     f'vector-effect="non-scaling-stroke"></path>')
    for xs, ys in sa:
        parts.append(f'<path d="{path(xs, ys)}" fill="none" stroke="{GOOD}" stroke-width="2.5" '
                     f'vector-effect="non-scaling-stroke"></path>')
    parts.append("</svg>")
    ticks = "".join(f"<span>{_fmt_time(x1 * q / 3)}</span>" for q in range(4))
    head = (_tr("<div class=\"tt-panel-head\"><span>速度曲线</span><span class=\"tt-legend\"><span><i style=\"background:{0}\"></i>原曲</span><span><i style=\"background:{1}\"></i>锁定后（实测）</span>", ACCENT, GOOD)
            + (_tr("<span><i style=\"background:#4A4743\"></i>保留原样（没锁）</span>") if free else '') +
            _tr("<span style=\"color:{0}\">虚线 = {1:g} BPM · 范围 {2:.1f}–{3:.1f}</span></span></div>", FAINT, target, lo, hi))
    return f'<div class="tt-panel">{head}{"".join(parts)}<div class="tt-axis">{ticks}</div></div>'


def smoothed_range(curve, w: int = 16):
    """Min / max of a tempo curve after ~16-beat smoothing (what a listener hears as tempo)."""
    ys = np.asarray(curve[1], float)
    if len(ys) == 0:
        return 0.0, 0.0
    if len(ys) >= w:
        ys = np.convolve(ys, np.ones(w) / w, mode="valid")
    return float(ys.min()), float(ys.max())


def report_html(lines, title: str = _tr("报告")) -> str:
    items = []
    for ln in lines:
        if not ln.strip():
            continue
        color = MUTED
        if ln.startswith(_tr("诊断")) or _tr("完成") in ln:
            color = GOOD
        if ln.startswith((_tr("注意"), _tr("不锁定"), _tr("出错"))):
            color = WARN
        items.append(f'<li><i style="background:{color}"></i><span>{esc(ln)}</span></li>')
    return f'<div class="tt-panel tt-report"><div class="tt-panel-head"><span>{esc(title)}</span></div><ul>{"".join(items)}</ul></div>'


def error_html(msg: str) -> str:
    return f'<div class="tt-panel tt-error">{esc(msg)}</div>'


def svg_chart(xs, ys, title: str, y_unit: str, min_span: float = 0.0,
              empty_text: str = _tr("暂无数据")) -> str:
    """Single-series line chart in the dark look (used for MIDI tempo maps)."""
    W, H, L, R, T, B = 640, 230, 56, 14, 34, 34
    if not xs:
        return empty_panel(empty_text, H)
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    mid = (y0 + y1) / 2
    span = max(y1 - y0, min_span) * 1.15 or 1.0
    y0, y1 = mid - span / 2, mid + span / 2
    if x1 == x0:
        x1 = x0 + 1

    def px(x): return L + (x - x0) / (x1 - x0) * (W - L - R)
    def py(y): return T + (y1 - y) / (y1 - y0) * (H - T - B)

    def ticks(a, b, n=5):
        raw = (b - a) / n
        mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
        step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=mag)
        t = math.ceil(a / step) * step
        out = []
        while t <= b + 1e-9:
            out.append(round(t, 6))
            t += step
        return out

    parts = [f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block;font-family:{MONO_FONT};font-size:11px">',
             f'<text x="{L}" y="18" font-size="13" fill="{TEXT_HI}">{esc(title)}</text>']
    for t in ticks(y0, y1):
        parts.append(f'<line x1="{L}" x2="{W - R}" y1="{py(t):.1f}" y2="{py(t):.1f}" stroke="#3C3A36" />')
        parts.append(f'<text x="{L - 6}" y="{py(t) + 4:.1f}" text-anchor="end" fill="{FAINT}">{t:g}</text>')
    for t in ticks(x0, x1, 8):
        parts.append(f'<text x="{px(t):.1f}" y="{H - B + 16}" text-anchor="middle" fill="{FAINT}">{t:g}</text>')
    parts.append(_tr("<text x=\"{0}\" y=\"{1}\" text-anchor=\"end\" fill=\"{2}\">时间（秒）</text>", W - R, H - 4, FAINT))
    parts.append(f'<text x="12" y="{T - 8}" fill="{FAINT}">{esc(y_unit)}</text>')
    pts = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(xs, ys))
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round" />')
    parts.append("</svg>")
    return f'<div class="tt-panel">{"".join(parts)}</div>'


CSS = _tr("\n.gradio-container {{ max-width: none !important; padding: 0 !important; background: {0} !important; }}\n.gradio-container, .gradio-container * {{ font-family: 'Segoe UI','Microsoft YaHei','PingFang SC','Noto Sans CJK SC',system-ui,sans-serif; }}\nfooter {{ display: none !important; }}\n#tt-shell {{ gap: 0 !important; min-height: 100vh; flex-wrap: wrap; }}\n#tt-side {{ background: {1}; border-right: 1px solid #2E2C29; padding: 24px 16px !important;\n           flex: 0 0 250px !important; max-width: 250px !important; min-width: 220px !important; gap: 22px !important;\n           align-self: stretch !important; min-height: 100vh; }}\n.tt-html {{ padding: 0 !important; border: none !important; background: transparent !important; box-shadow: none !important; }}\n.tt-html .html-container, .tt-html > .prose {{ padding: 0 !important; }}\n#tt-main {{ padding: 28px 36px 40px !important; gap: 18px !important; flex: 999 1 640px !important; min-width: 0 !important; }}\n.tt-logo {{ display: flex; align-items: center; gap: 10px; padding: 0 8px; color: {2}; }}\n.tt-logo span {{ font-family: {3} !important; font-size: 19px; font-weight: 700; color: {4}; }}\n#tt-nav {{ background: transparent !important; border: none !important; padding: 0 !important; }}\n#tt-nav .wrap {{ display: flex; flex-direction: column; gap: 4px; }}\n#tt-nav label {{ background: transparent !important; border: none !important; box-shadow: none !important;\n                 color: #A3A09A !important; padding: 10px 12px 10px 18px !important; border-radius: 8px !important;\n                 font-size: 14px !important; position: relative; cursor: pointer; width: 100%; }}\n#tt-nav label input {{ display: none !important; }}\n#tt-nav label:hover {{ background: #242320 !important; color: {5} !important; }}\n#tt-nav label.selected, #tt-nav label:has(input:checked) {{ background: #2B2926 !important; color: {6} !important; }}\n#tt-nav label.selected::after, #tt-nav label:has(input:checked)::after {{ content: \"\"; position: absolute; left: 6px; top: 50%;\n                 width: 3px; height: 18px; margin-top: -9px; border-radius: 2px; background: {7}; }}\n#tt-nav label:nth-child(1) {{ margin-top: 24px; }}\n#tt-nav label:nth-child(4) {{ margin-top: 42px; }}\n#tt-nav label:nth-child(1)::before, #tt-nav label:nth-child(4)::before {{ position: absolute; left: 12px; top: -22px;\n                 font-size: 11px; letter-spacing: .12em; color: {8}; }}\n#tt-nav label:nth-child(1)::before {{ content: \"音频处理\"; }}\n#tt-nav label:nth-child(4)::before {{ content: \"MIDI 对齐\"; }}\n.tt-status {{ background: {9}; border: 1px solid {10}; border-radius: 10px; padding: 14px; display: flex;\n              flex-direction: column; gap: 8px; font-size: 12px; color: {11}; }}\n.tt-status div {{ display: flex; justify-content: space-between; gap: 10px; }}\n.tt-head h1 {{ margin: 0 0 6px; font-size: 28px; font-weight: 700; color: {12}; }}\n.tt-head p {{ margin: 0; font-size: 14px; color: {13}; }}\n.tt-stats {{ display: flex; flex-wrap: wrap; gap: 14px; }}\n.tt-stat {{ flex: 1 1 150px; min-width: 0; background: {14}; border: 1px solid {15}; border-radius: 12px;\n            padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; }}\n.tt-stat-label {{ font-size: 12px; color: {16}; letter-spacing: .04em; }}\n.tt-stat-value {{ font-family: {17} !important; font-size: 30px; font-weight: 600; line-height: 1.1; white-space: nowrap; }}\n.tt-stat-value.tt-long {{ font-size: 19px; }}\n.tt-stat-value small {{ font-size: 14px; color: {18}; font-weight: 500; margin-left: 6px; }}\n.tt-stat-note {{ font-size: 12px; color: #8A877F; }}\n.tt-panel {{ background: {19}; border: 1px solid {20}; border-radius: 12px; padding: 16px 20px;\n             display: flex; flex-direction: column; gap: 10px; color: {21}; }}\n.tt-panel-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px; font-size: 14px;\n                  color: {22}; font-weight: 500; }}\n.tt-legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: {23}; font-weight: 400; }}\n.tt-legend span {{ display: flex; align-items: center; gap: 6px; }}\n.tt-legend i {{ display: inline-block; width: 12px; height: 3px; border-radius: 2px; }}\n.tt-wave {{ width: 100%; height: 120px; display: block; }}\n.tt-wavewrap {{ position: relative; cursor: pointer; }}\n.tt-phlabel {{ position: absolute; top: -2px; transform: translateX(6px); white-space: nowrap;\n  font: 600 11px/1.4 {24}, system-ui, sans-serif; color: #fff; background: rgba(14,15,18,.85);\n  border: 1px solid #4A4743; border-radius: 4px; padding: 1px 6px; pointer-events: none; display: none; }}\n.tt-timbre {{ width: 100%; border-collapse: collapse; font-size: 14px; border: none !important; background: transparent !important; }}\n.tt-timbre tr, .tt-timbre thead, .tt-timbre tbody {{ background: transparent !important; border: none !important; }}\n.tt-timbre th {{ border-left: none !important; border-right: none !important; border-top: none !important; background: transparent !important; text-align: left; color: {25}; font-weight: 500; padding: 6px 10px; border-bottom: 1px solid {26}; white-space: nowrap; }}\n.tt-timbre td {{ border-left: none !important; border-right: none !important; border-top: none !important; background: transparent !important; padding: 8px 10px; border-bottom: 1px solid {27}; color: {28}; vertical-align: top; }}\n.tt-tstem {{ white-space: nowrap; color: {29} !important; }}\n.tt-tmain {{ color: {30} !important; font-weight: 600; white-space: nowrap; }}\n.tt-timbre td:nth-child(3) {{ white-space: nowrap; }}\n.tt-timbre td.tt-down {{ color: #7CC4FF; }}\n.tt-timbre td.tt-up {{ color: #D97757; }}\n.tt-tnote {{ color: {31}; font-size: 13px; margin: 0 0 8px; }}\n.tt-tscroll {{ overflow-x: auto; }}\n.tt-keytag {{ position: absolute; bottom: 2px; transform: translateX(4px); white-space: nowrap;\n  font: 600 11px/1.4 system-ui, sans-serif; color: {32}; pointer-events: none;\n  background: rgba(14,15,18,.85); border-radius: 4px; padding: 0 5px; }}\n.tt-phlabel.tt-right {{ transform: translateX(calc(-100% - 6px)); }}\n.tt-curve {{ width: 100%; height: 170px; display: block; }}\n.tt-axis {{ display: flex; justify-content: space-between; font-size: 11px; color: {33}; font-family: {34} !important; }}\n.tt-report ul {{ margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }}\n.tt-report li {{ display: flex; gap: 10px; font-size: 13px; line-height: 1.6; color: #CFCBC3; }}\n.tt-report li i {{ flex: none; width: 7px; height: 7px; border-radius: 50%; margin-top: 8px; }}\n.tt-empty {{ display: flex; align-items: center; justify-content: center; color: {35}; font-size: 13px;\n             border: 1px dashed #45423E; border-radius: 12px; background: {36}; }}\n.tt-error {{ color: {37}; border-color: #5A3A2C; }}\n.tt-card {{ background: {38} !important; border: 1px solid {39} !important; border-radius: 12px !important; }}\n#tt-main .prose, #tt-main .md {{ color: {40}; }}\n#tt-main .prose h3 {{ color: {41}; }}\n", BG, BG, ACCENT, NUM_FONT, TEXT_HI, TEXT_HI, TEXT_HI, ACCENT, FAINT, PANEL, LINE, MUTED, TEXT_HI, MUTED, PANEL, LINE, MUTED, NUM_FONT, MUTED, PANEL, LINE, TEXT, TEXT_HI, MUTED, NUM_FONT, MUTED, LINE, LINE, TEXT_HI, MUTED, ACCENT, MUTED, GOOD, FAINT, MONO_FONT, FAINT, PANEL, WARN, PANEL, LINE, TEXT, TEXT_HI)


def style_switch_html(items, start_s: float = 0.0, advice=None) -> str:
    """Instant style A/B: one play button, one button per version; switching keeps the position.
    `items` = [(label, mp3 path)], all loudness-matched excerpts. Audio is embedded (data URIs)."""
    import base64
    from html import escape as esc
    if not items:
        return empty_panel(_tr("点「一键试听全部风格」，这里可以一键切换对比"), 120)
    btns, auds, notes = [], [], []
    rec = advice.style_label if advice is not None else None
    labels = [it[0] for it in items]
    first = labels.index(rec) if rec in labels else (1 if len(items) > 1 else 0)
    for i, it in enumerate(items):
        label, path = it[0], it[1]
        warns = it[2] if len(it) > 2 else []
        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        on = " tt-on" if i == first else ""
        tag = (" ★" if label == rec else "") + (" ⚠" if warns else "")
        tip = esc(_tr("；").join(warns)) if warns else ""
        btns.append(f'<button class="tt-sw-btn{on}" data-i="{i}" data-label="{esc(label)}" title="{tip}">'
                    f'{esc(label)}{tag}</button>')
        if warns:
            notes.append(f"<li><b>{esc(label)}</b>：{esc(_tr('；').join(warns))}</li>")
        auds.append(f'<audio class="tt-sw-a" data-i="{i}" preload="auto" src="data:audio/mpeg;base64,{b64}"></audio>')
    return (_tr("<div class=\"tt-panel tt-sw\" translate=\"no\"><div class=\"tt-panel-head\"><span>风格对比试听（{0} 起最响的 30 秒，响度全部对齐到 -14 LUFS）</span><span style=\"color:{1}\">播放时点任意风格，从同一位置无缝切换</span></div><div class=\"tt-sw-row\"><button class=\"tt-sw-play\">▶</button><div class=\"tt-sw-bar\"><div class=\"tt-sw-fill\"></div></div><span class=\"tt-sw-time\">0:00</span></div><div class=\"tt-sw-btns\">{2}</div>", _fmt_time(start_s), FAINT, "".join(btns))
            + (f'<div class="tt-sw-ai">🤖 {esc(advice.line())}</div>' if advice is not None else "")
            + (f'<ul class="tt-sw-warn">{"".join(notes)}</ul>' if notes else "")
            + f'{"".join(auds)}</div>')


STYLE_SWITCH_CSS = """
.tt-sw-row{display:flex;align-items:center;gap:12px;margin:10px 0 12px}
.tt-sw-play{width:42px;height:42px;border-radius:50%;border:none;background:#D97757;color:#111;font-size:16px;cursor:pointer;flex:none}
.tt-sw-bar{flex:1;height:8px;border-radius:4px;background:#3A3835;cursor:pointer;position:relative;overflow:hidden}
.tt-sw-fill{position:absolute;left:0;top:0;bottom:0;width:0;background:#D97757}
.tt-sw-time{font-variant-numeric:tabular-nums;color:#9A968F;min-width:40px}
.tt-sw-btns{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.tt-sw-btn{margin:0 !important;padding:0 16px;height:36px;line-height:36px;vertical-align:middle;border-radius:8px;border:1px solid #4A4743;background:#2B2926;color:#DDD;cursor:pointer;font-size:14px}
.tt-sw-btn:hover{border-color:#D97757}
.tt-sw-warn li, .tt-sw-warn b{color:#E08A6A !important}
.tt-sw-ai{margin-top:12px;color:#CFCBC4 !important;font-size:14px;line-height:1.6}
.tt-sw-warn{margin:8px 0 0;padding-left:20px;color:#E08A6A !important;font-size:13px;line-height:1.6}
.tt-sw-btn.tt-on{background:#D97757;color:#111;border-color:#D97757;font-weight:600}
"""


PLAYHEAD_JS = _tr("\n<meta name=\"google\" content=\"notranslate\">\n<script>\ndocument.documentElement.lang = \"zh-CN\";\ndocument.documentElement.setAttribute(\"translate\", \"no\");\n</script>\n<script>\n(() => {\n  // gradio's waveform players create their <audio> inside a shadow root; catch them on play()\n  const media = [];\n  const play = HTMLMediaElement.prototype.play;\n  HTMLMediaElement.prototype.play = function () {\n    if (!media.includes(this)) media.push(this);\n    last = this;\n    return play.apply(this, arguments);\n  };\n  let last = null;\n  const owner = (el) => {\n    let e = el;\n    while (e) {\n      if (e.id === \"tt-before\" || e.id === \"tt-after\") return e.id;\n      e = e.parentElement || (e.getRootNode && e.getRootNode().host) || null;\n    }\n    return null;\n  };\n  const interp = (x, xs, ys) => {\n    if (!xs.length) return x;\n    if (x <= xs[0]) return ys[0] + (x - xs[0]);\n    const n = xs.length - 1;\n    if (x >= xs[n]) return ys[n] + (x - xs[n]);\n    let lo = 0, hi = n;\n    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }\n    const f = (x - xs[lo]) / ((xs[lo + 1] - xs[lo]) || 1);\n    return ys[lo] + f * (ys[lo + 1] - ys[lo]);\n  };\n  const fmt = (t) => { t = Math.max(0, t); const m = Math.floor(t / 60), s = Math.floor(t % 60); return m + \":\" + String(s).padStart(2, \"0\"); };\n  const box = () => document.querySelector(\".tt-wavebox\");\n  let cacheEl = null, map = null;\n  const getMap = (b) => {\n    if (b !== cacheEl) { cacheEl = b; try { map = JSON.parse(b.dataset.map); } catch (e) { map = null; } }\n    return map;\n  };\n  const tick = () => {\n    const b = box();\n    if (b) {\n      const m = getMap(b);\n      const line = b.querySelector(\".tt-ph\"), label = b.querySelector(\".tt-phlabel\");\n      const live = media.filter((x) => x.isConnected && owner(x));\n      const cur = live.find((x) => !x.paused) || (last && live.includes(last) ? last : null);\n      if (m && line && cur) {\n        const who = owner(cur), t = cur.currentTime;\n        const tout = who === \"tt-before\" ? interp(t, m.src, m.dst) : t;\n        const frac = Math.min(1, Math.max(0, tout / m.dur));\n        const vb = line.ownerSVGElement.viewBox.baseVal;\n        const x = frac * vb.width;\n        line.setAttribute(\"x1\", x); line.setAttribute(\"x2\", x);\n        line.style.display = \"\";\n        line.setAttribute(\"stroke\", who === \"tt-before\" ? \"#7FB2FF\" : \"#FFFFFF\");\n        label.style.display = \"block\";\n        label.style.left = (frac * 100) + \"%\";\n        label.textContent = who === \"tt-before\"\n          ? \"A 原曲 \" + fmt(t) + \" → 锁定后 \" + fmt(tout)\n          : \"B 锁定后 \" + fmt(t);\n        label.classList.toggle(\"tt-right\", frac > 0.75);\n      } else if (line) { line.style.display = \"none\"; if (label) label.style.display = \"none\"; }\n    }\n    requestAnimationFrame(tick);\n  };\n  requestAnimationFrame(tick);\n  // click the overview waveform: seek the last used player (A or B) to the same musical spot\n  document.addEventListener(\"click\", (ev) => {\n    const wrap = ev.target.closest && ev.target.closest(\".tt-wavewrap\");\n    if (!wrap) return;\n    const b = wrap.closest(\".tt-wavebox\"), m = getMap(b);\n    const live = media.filter((x) => x.isConnected && owner(x));\n    const cur = live.find((x) => !x.paused) || (last && live.includes(last) ? last : null);\n    if (!m || !cur) return;\n    const r = wrap.getBoundingClientRect();\n    const tout = (ev.clientX - r.left) / r.width * m.dur;\n    cur.currentTime = owner(cur) === \"tt-before\" ? Math.max(0, interp(tout, m.dst, m.src)) : tout;\n  });\n})();\n</script>\n<script>\n(() => {\n  // style comparison: one visible transport, hidden <audio> per version, switch keeps the position\n  const parts = (box) => ({\n    auds: [...box.querySelectorAll(\".tt-sw-a\")],\n    btns: [...box.querySelectorAll(\".tt-sw-btn\")],\n  });\n  const active = (box) => {\n    const b = box.querySelector(\".tt-sw-btn.tt-on\") || box.querySelector(\".tt-sw-btn\");\n    return box.querySelector(`.tt-sw-a[data-i=\"${b.dataset.i}\"]`);\n  };\n  document.addEventListener(\"click\", (ev) => {\n    const box = ev.target.closest && ev.target.closest(\".tt-sw\");\n    if (!box) return;\n    const { auds, btns } = parts(box);\n    const cur = active(box);\n    const btn = ev.target.closest(\".tt-sw-btn\");\n    if (btn) {\n      const next = box.querySelector(`.tt-sw-a[data-i=\"${btn.dataset.i}\"]`);\n      if (next === cur) return;\n      const playing = !cur.paused, t = cur.currentTime;\n      auds.forEach((a) => a.pause());\n      btns.forEach((b) => b.classList.toggle(\"tt-on\", b === btn));\n      next.currentTime = t;\n      if (playing) next.play();\n      // also pick the same style for the export below (the original / reference rows have no radio)\n      const radio = document.querySelector(`input[type=\"radio\"][value=\"${btn.dataset.label}\"]`);\n      if (radio && !radio.checked) radio.click();\n      return;\n    }\n    if (ev.target.closest(\".tt-sw-play\")) {\n      if (cur.paused) { auds.forEach((a) => a !== cur && a.pause()); cur.play(); } else cur.pause();\n      return;\n    }\n    const bar = ev.target.closest(\".tt-sw-bar\");\n    if (bar && cur.duration) {\n      const r = bar.getBoundingClientRect();\n      cur.currentTime = (ev.clientX - r.left) / r.width * cur.duration;\n    }\n  });\n  const fmt = (t) => Math.floor(t / 60) + \":\" + String(Math.floor(t % 60)).padStart(2, \"0\");\n  const loop = () => {\n    document.querySelectorAll(\".tt-sw\").forEach((box) => {\n      const cur = active(box);\n      if (!cur) return;\n      const fill = box.querySelector(\".tt-sw-fill\"), time = box.querySelector(\".tt-sw-time\");\n      const play = box.querySelector(\".tt-sw-play\");\n      if (cur.duration) fill.style.width = (cur.currentTime / cur.duration * 100) + \"%\";\n      time.textContent = fmt(cur.currentTime || 0);\n      play.textContent = cur.paused ? \"▶\" : \"❚❚\";\n      if (cur.ended) { cur.currentTime = 0; }\n    });\n    requestAnimationFrame(loop);\n  };\n  requestAnimationFrame(loop);\n})();\n</script>\n")


# B2 design (Claude gray + clay): tile buttons, segmented sliders, rounder cards, clay nav pill.
B2_CSS = """
#tt-main .block, .tt-card { border-radius: 16px !important; }
#tt-main button.primary { border-radius: 999px !important; box-shadow: 0 6px 22px rgba(217,119,87,.28); font-weight: 600; }
#tt-main button.primary:hover { box-shadow: 0 6px 26px rgba(217,119,87,.45); }
#tt-nav label.selected, #tt-nav label:has(input:checked) { background: #2B2926 !important;
  box-shadow: inset 0 0 0 1px #D97757, 0 0 14px rgba(217,119,87,.18) !important; border-radius: 12px !important; }
#tt-nav label.selected::after, #tt-nav label:has(input:checked)::after { display: none; }
/* tiles: radios / checkbox groups as big buttons */
.tt-tiles .wrap { display: grid !important; grid-template-columns: repeat(auto-fit, minmax(104px, 1fr)); gap: 10px !important; }
.tt-tiles label { display: flex !important; flex-direction: column; align-items: center; justify-content: center;
  min-height: 64px; padding: 10px 8px !important; border-radius: 14px !important; background: #2B2926 !important;
  border: 1px solid #3A3835 !important; color: #E8E6E3 !important; font-weight: 600; text-align: center;
  cursor: pointer; transition: all .15s; box-shadow: none !important; }
.tt-tiles label:hover { border-color: #5A5752 !important; }
.tt-tiles label input { display: none !important; }
.tt-tiles label.selected, .tt-tiles label:has(input:checked) { border-color: #D97757 !important;
  background: #3A2620 !important; color: #F4F2EE !important; box-shadow: 0 0 16px rgba(217,119,87,.22) !important; }
.tt-tiles-solid label.selected, .tt-tiles-solid label:has(input:checked) { background: #D97757 !important;
  color: #fff !important; box-shadow: 0 6px 22px rgba(217,119,87,.4) !important; }
.tt-tiles-style label::after { font-size: 11px; font-weight: 400; opacity: .7; margin-top: 3px; }
.tt-tiles-style label:nth-child(1)::after { content: "AI"; }
.tt-tiles-style label:nth-child(2)::after { content: "Balanced"; }
.tt-tiles-style label:nth-child(3)::after { content: "Full"; }
.tt-tiles-style label:nth-child(4)::after { content: "Crisp"; }
.tt-tiles-style label:nth-child(5)::after { content: "Vintage"; }
.tt-tiles-style label:nth-child(6)::after { content: "Impact"; }
.tt-tiles-style label:nth-child(7)::after { content: "Airy"; }
.tt-tiles-style label:nth-child(8)::after { content: "Epic"; }
/* sliders as segmented level bars (20 cells) */
#tt-main input[type=range] { -webkit-appearance: none; appearance: none; height: 12px !important; border-radius: 3px;
  background: linear-gradient(to right, #D97757 var(--range_progress), #363431 var(--range_progress)) !important;
  -webkit-mask: repeating-linear-gradient(to right, #000 0 calc(5% - 3px), transparent calc(5% - 3px) 5%);
          mask: repeating-linear-gradient(to right, #000 0 calc(5% - 3px), transparent calc(5% - 3px) 5%); }
#tt-main input[type=range]::-webkit-slider-runnable-track { background: transparent !important; }
#tt-main input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 14px; height: 14px; opacity: 0; }
"""
B2_CSS += """
.tt-tiles-2line label span { white-space: pre-line; line-height: 1.35; }
.tt-tiles-2line .wrap { grid-template-columns: repeat(3, 1fr) !important; }
.tt-topstats .tt-stats { gap: 10px; height: 100%; }
.tt-topstats .tt-stat { flex: 1 1 120px; padding: 16px 14px; }
.tt-topstats .tt-stat:first-child { border-color: #D97757; box-shadow: 0 0 18px rgba(217,119,87,.15); }
#m-audio { min-height: 0 !important; }
"""
B2_CSS += """
.tt-meter { display: flex; gap: 3px; margin-top: 8px; }
.tt-meter i { flex: 1 1 0; height: 6px; border-radius: 3px; background: #363431; }
.tt-meter i.tt-on { background: #D97757; box-shadow: 0 0 6px rgba(217,119,87,.45); }
.tt-meter.tt-meter-dim i.tt-on { background: #CFCBC3; box-shadow: none; }
.tt-stat { transition: border-color .2s; }
.tt-stat:hover { border-color: #4A4743; }
"""
B2_CSS += """
#tt-main .reset-button { display: none !important; }
#tt-main .head input[type=number] { border: none !important; background: transparent !important; box-shadow: none !important;
  text-align: right; color: #F4F2EE !important; font-weight: 600; }
#tt-main .head *:has(> input[type=number]) { border: none !important; background: transparent !important; box-shadow: none !important; }
.tt-headrow { align-items: center !important; }
.tt-export { align-self: center; min-height: 52px; font-size: 16px !important; }
"""
B2_CSS += """
/* top row: compact song card, result cards stretch to the same height */
.tt-songcard { gap: 8px !important; }
.tt-songcard > .block, .tt-songcard .form { border: none !important; background: transparent !important; box-shadow: none !important; }
.tt-songcard .tt-tiles label { min-height: 50px; padding: 6px !important; font-size: 13px; }
#m-audio .wrap { font-size: 13px !important; }
.tt-topstats, .tt-topstats > div, .tt-topstats .tt-html, .tt-topstats .html-container, .tt-topstats .prose { height: 100% !important; }
.tt-topstats .tt-stats { height: 100%; align-items: stretch; flex-wrap: nowrap; }
.tt-topstats .tt-stat { min-height: 150px; justify-content: flex-start; gap: 10px; padding: 18px 16px; }
.tt-topstats .tt-stat-value { font-size: 34px; }
/* the "listen to all styles" button keeps its normal height */
.tt-cmp { flex: 0 0 auto !important; min-height: 46px !important; max-height: 52px; }
"""
B2_CSS += """
/* upload box: compact, no scrollbar */
#m-audio, #m-audio * { scrollbar-width: none; }
#m-audio ::-webkit-scrollbar { display: none; }
#m-audio .wrap { gap: 2px !important; line-height: 1.3; }
/* glow like the design: soft top light on cards, glowing selected items */
.tt-card, .tt-stat { background: linear-gradient(180deg, #292725 0%, #222120 100%) !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.05) !important; }
.tt-topstats .tt-stat:first-child { border-color: rgba(235,163,131,.55) !important;
  background: radial-gradient(120% 90% at 30% 0%, rgba(217,119,87,.16), transparent 60%), linear-gradient(180deg, #2B2624, #222120) !important;
  box-shadow: 0 0 28px rgba(217,119,87,.16), inset 0 1px 0 rgba(255,255,255,.06) !important; }
.tt-topstats .tt-stat:first-child .tt-stat-value { text-shadow: 0 0 18px rgba(217,119,87,.55); }
.tt-tiles label.selected, .tt-tiles label:has(input:checked) { border-color: rgba(235,163,131,.7) !important;
  background: radial-gradient(100% 120% at 50% 0%, rgba(217,119,87,.22), rgba(58,38,32,.9) 70%) !important;
  box-shadow: 0 0 20px rgba(217,119,87,.25), inset 0 1px 0 rgba(255,255,255,.07) !important; }
.tt-tiles-solid label.selected, .tt-tiles-solid label:has(input:checked) {
  background: linear-gradient(180deg, #E0866A, #D06C4C) !important; border-color: #EBA383 !important;
  box-shadow: 0 6px 26px rgba(217,119,87,.45), inset 0 1px 0 rgba(255,255,255,.25) !important; }
/* sliders: darker empty cells, lit cells glow */
#tt-main input[type=range] { background: linear-gradient(to right, #E0866A 0, #D97757 var(--range_progress), #2A2826 var(--range_progress)) !important; }
#tt-main div:has(> input[type=range]) { filter: drop-shadow(0 0 4px rgba(217,119,87,.45)); }
/* A/B listening: glowing play button, thicker bar, glowing chosen version */
.tt-sw-play { background: linear-gradient(180deg, #E0866A, #D06C4C) !important; color: #fff !important;
  box-shadow: 0 0 22px rgba(217,119,87,.5), inset 0 1px 0 rgba(255,255,255,.25) !important; }
.tt-sw-bar { height: 8px !important; border-radius: 4px !important; background: #2A2826 !important; }
.tt-sw-fill { background: linear-gradient(90deg, #EBA383, #D97757) !important; border-radius: 4px !important;
  box-shadow: 0 0 10px rgba(217,119,87,.6); }
.tt-sw-btn { border-radius: 999px !important; background: #2B2926 !important; border: 1px solid #3A3835 !important; }
.tt-sw-btn.tt-on { background: linear-gradient(180deg, #E0866A, #D06C4C) !important; color: #fff !important; border-color: #EBA383 !important;
  box-shadow: 0 0 18px rgba(217,119,87,.45), inset 0 1px 0 rgba(255,255,255,.25) !important; }
/* loading: one line saying what is happening, shimmering like Claude thinking; no bar, no percent */
.progress-bar, .eta-bar, .meta-text, .timer { display: none !important; }
.tt-think { font-size: 14px !important; font-weight: 500; letter-spacing: .02em;
  background: linear-gradient(90deg, #8A877F 0%, #8A877F 35%, #F4F2EE 50%, #8A877F 65%, #8A877F 100%);
  background-size: 250% 100%; -webkit-background-clip: text; background-clip: text; color: transparent !important;
  animation: tt-shimmer 1.8s linear infinite; }
@keyframes tt-shimmer { from { background-position: 100% 0; } to { background-position: -150% 0; } }
"""

# Rewrites gradio's progress line into a single "doing X..." line (no percent, no step counter).
B2_JS = """
<script>
(() => {
  const NOW = "\\u6b63\\u5728";   // the word for "now doing"
  const tidy = (s) => {
    s = s.replace(/\\s*-\\s*[\\d.]+\\s*%\\s*$/, "").replace(/\\s*\\d+\\s*\\/\\s*\\d+\\s*(steps?)?\\s*$/i, "").trim();
    const i = Math.max(s.lastIndexOf("\\uff1a"), s.lastIndexOf(": "));
    if (i >= 0 && i < s.length - 1) s = s.slice(i + 1).trim();
    if (/[\\u4e00-\\u9fff]/.test(s) && !s.startsWith(NOW)) s = NOW + s;
    if (!/(\\u2026|\\.\\.\\.)$/.test(s)) s += /[\\u4e00-\\u9fff]/.test(s) ? "\\u2026" : "...";
    return s;
  };
  const run = () => {
    document.querySelectorAll(".progress-level-inner, .meta-text-center, .progress-text").forEach((el) => {
      const raw = el.textContent || "";
      if (!raw.trim() || el.dataset.ttDone === raw) return;
      const out = tidy(raw);
      el.textContent = out; el.dataset.ttDone = out; el.classList.add("tt-think");
    });
  };
  // hide gradio's elapsed-time counter ("0.0s", "3.2/40.0s")
  const timers = () => document.querySelectorAll(".wrap *").forEach((el) => {
    if (!el.children.length && /^\\s*[\\d.]+\\s*(\\/\\s*[\\d.]+\\s*)?s(\\.\\.\\.)?\\s*$/.test(el.textContent || "")) el.classList.add("tt-hidden-timer");
  });
  setInterval(() => { run(); timers(); }, 150);
})();
</script>
"""
B2_CSS += """
/* one surface per card: parts inside a card take no background, border or corner of their own */
.tt-card .block, .tt-card .form, .tt-card fieldset, .tt-card .wrap.default { background: transparent !important;
  border: none !important; box-shadow: none !important; }
.tt-card .block { border-radius: 0 !important; }
.tt-card [data-testid="block-label"] { background: transparent !important; border: none !important; }
#m-audio table, #m-audio tr, #m-audio td, #m-audio th, #m-audio .file-preview-holder, #m-audio button,
#m-audio .upload-container, #m-audio .wrap { background: transparent !important; }
#m-audio tr { border: none !important; }
.tt-card .tt-empty { background: transparent !important; border: 1px dashed #3A3835 !important; }
/* loading: no bar frame, no timer */
.progress-bar-wrap, .progress-level > :not(.progress-level-inner) { display: none !important; }
.tt-hidden-timer { display: none !important; }
"""
B2_CSS += """
/* while working: nothing dims, the status line sits under the block, unfinished cards get a turning light */
#tt-main .pending { opacity: 1 !important; animation: none !important; }
#tt-main .wrap.translucent, #tt-main .wrap.default { background: transparent !important; backdrop-filter: none !important; }
#tt-main .wrap.default:not(.hide) { top: auto !important; bottom: -30px !important; height: 26px !important;
  left: 0 !important; right: 0 !important; justify-content: center !important; pointer-events: none; z-index: 5; }
#tt-main .block:has(> .wrap.default:not(.hide)), #tt-main .tt-html:has(.wrap.default:not(.hide)) { margin-bottom: 30px; overflow: visible !important; }
@property --tt-a { syntax: "<angle>"; initial-value: 0deg; inherits: false; }
.tt-stat.tt-pending { position: relative; }
.tt-stat.tt-pending::before { content: ""; position: absolute; inset: -1px; border-radius: inherit; padding: 1px;
  background: conic-gradient(from var(--tt-a), transparent 0 65%, rgba(235,163,131,.9) 82%, transparent 100%);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite: xor;
          mask: linear-gradient(#000 0 0) content-box exclude, linear-gradient(#000 0 0);
  animation: tt-spin 2.4s linear infinite; pointer-events: none; }
@keyframes tt-spin { to { --tt-a: 360deg; } }
.tt-stat.tt-pending .tt-stat-note { background: linear-gradient(90deg, #8A877F 0%, #8A877F 35%, #F4F2EE 50%, #8A877F 65%, #8A877F 100%);
  background-size: 250% 100%; -webkit-background-clip: text; background-clip: text; color: transparent !important;
  animation: tt-shimmer 1.8s linear infinite; }
"""
B2_CSS += """
/* resizing: things shrink in step instead of wrapping into odd shapes */
.tt-topstats { container-type: inline-size; }
.tt-topstats .tt-stats { flex-wrap: nowrap !important; }
.tt-topstats .tt-stat { flex: 1 1 0 !important; min-width: 0 !important; padding: 16px clamp(8px, 1.6cqi, 16px) !important; }
.tt-topstats .tt-stat-value { font-size: clamp(18px, 3.3cqi, 34px) !important; }
.tt-topstats .tt-stat-value small { font-size: clamp(10px, 1.3cqi, 14px); margin-left: 3px; }
.tt-stat-label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tt-stat-note { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.tt-tiles-style { container-type: inline-size; }
.tt-tiles-style .wrap { grid-template-columns: repeat(8, minmax(0, 1fr)) !important; }
@container (max-width: 760px) { .tt-tiles-style .wrap { grid-template-columns: repeat(4, minmax(0, 1fr)) !important; } }
.tt-tiles label { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.tt-tiles-2line label span { white-space: pre-line; }
"""
B2_CSS += """
/* use the whole window: no centered max-width, no outer margins */
.gradio-container, .gradio-container > .main, .gradio-container .contain, .gradio-container .wrap.fill-width {
  max-width: none !important; margin: 0 !important; }
.gradio-container > .main, .gradio-container .contain { padding: 0 !important; }
/* small window: the sidebar gives up width first */
@media (max-width: 1500px) {
  #tt-side { flex: 0 0 200px !important; max-width: 200px !important; min-width: 200px !important; padding: 20px 10px !important; }
  #tt-main { padding: 24px 24px 32px !important; }
  .tt-status { padding: 10px; font-size: 11px; }
}
/* short option rows (speed: auto / half / double) always stay on one line */
.tt-tiles:not(.tt-tiles-style):not(.tt-tiles-2line) .wrap { grid-template-columns: repeat(auto-fit, minmax(60px, 1fr)) !important; }
"""

# Switching the metronome swaps the files in players A and B. ttKeepPlace.save() notes where both
# players are; restore() waits for the new files, goes back to the same spot and keeps playing.
KEEP_PLACE_HEAD = """
<script>
(() => {
  const IDS = ["tt-before", "tt-after"];
  // gradio keeps the real <audio> in a shadow root, next to an empty one
  const player = (root) => {
    if (!root) return null;
    for (const e of root.querySelectorAll("*")) {
      if (e.tagName === "AUDIO" && e.currentSrc) return e;
      const hit = e.shadowRoot && player(e.shadowRoot);
      if (hit) return hit;
    }
    return null;
  };
  const get = (id) => player(document.getElementById(id));
  let saved = {}, round = 0;
  window.ttKeepPlace = {
    save() {
      IDS.forEach((id) => {
        const a = get(id);
        // switched again before the new file was ready: keep the first note
        if (a && !(saved[id] && saved[id].waiting)) saved[id] = { t: a.currentTime, on: !a.paused, src: a.currentSrc, waiting: true };
      });
    },
    restore() {
      const mine = ++round;
      IDS.forEach((id) => {
        const s = saved[id];
        if (!s) return;
        let left = 200, calm = 0;
        const wait = () => {
          if (mine !== round) return;
          const a = get(id);
          if (a && a.currentSrc !== s.src && a.readyState >= 2) {
            // gradio rewinds a freshly loaded player to 0 on its own: put it back until it has settled
            if (!calm || a.currentTime < s.t - 0.2) {
              a.currentTime = s.t;
              if (s.on) a.play().catch(() => {});
            }
            if (++calm < 12) setTimeout(wait, 50);
            else s.waiting = false;
          } else if (--left > 0) setTimeout(wait, 50);
          else s.waiting = false;
        };
        wait();
      });
    },
  };
})();
</script>
"""
