"""HTML / SVG pieces for the web UI ("studio dark" look). No gradio import here."""
from __future__ import annotations

import html
import math

import html
import json

import numpy as np
import soundfile as sf

# palette
BG = "#0E0F12"
PANEL = "#16181D"
LINE = "#262931"
TEXT = "#E8E6E3"
TEXT_HI = "#F4F2EE"
MUTED = "#9C998F"
FAINT = "#75726C"
ACCENT = "#F5A524"
GOOD = "#5FD39A"
WARN = "#F08A5D"

NUM_FONT = "'Bahnschrift','Segoe UI','Helvetica Neue',sans-serif"
MONO_FONT = "Consolas,'JetBrains Mono',Menlo,monospace"

METRONOME_ICON = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
                  'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
                  '<path d="M9 3h6l4 18H5L9 3z"></path><path d="M12 15l5-9"></path>'
                  '<path d="M7.5 15h9"></path></svg>')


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


def stats_html(items) -> str:
    """items: [(label, value, unit, note, accent: bool)]"""
    cells = []
    for label, value, unit, note, accent in items:
        cells.append(
            f'<div class="tt-stat"><span class="tt-stat-label">{esc(label)}</span>'
            f'<span class="tt-stat-value{" tt-long" if len(str(value)) > 6 else ""}" '
            f'style="color:{ACCENT if accent else TEXT_HI}">{esc(value)}'
            f'<small>{esc(unit)}</small></span><span class="tt-stat-note">{esc(note)}</span></div>')
    return f'<div class="tt-stats">{"".join(cells)}</div>'


EMPTY_STATS = stats_html([
    ("DAW 工程速度设成", "—", "BPM", "锁定后显示", True),
    ("原曲速度漂移", "—", "BPM", "原曲每一段的速度范围", False),
    ("锁定后拍点误差", "—", "ms", "越小越准", False),
    ("小节对齐", "—", "", "小节第一拍对上小节线", False),
    ("调性", "—", "", "锁定后显示", False),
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
        return empty_panel("波形读取失败", height)
    mono = np.abs(y.mean(axis=1))
    dur = len(mono) / sr
    bins = 260
    edges = np.linspace(0, len(mono), bins + 1).astype(int)
    peaks = np.array([mono[a:b].max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])])
    peaks = peaks / (peaks.max() + 1e-9)
    px = lambda t: t / dur * width  # noqa: E731
    parts = [f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="tt-wave" '
             f'role="img" aria-label="锁定后的波形、拍子网格和保留原样的段落">']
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
    for t, name in key_changes or []:                   # key changes (locked-file time)
        x = px(t)
        parts.append(f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{height}" stroke="{GOOD}" '
                     f'stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"></line>')
    # playhead, moved by PLAYHEAD_JS while player A or B plays
    parts.append(f'<line class="tt-ph" x1="0" y1="0" x2="0" y2="{height}" stroke="#FFFFFF" '
                 f'stroke-width="2.5" vector-effect="non-scaling-stroke" style="display:none"></line>')
    parts.append("</svg>")
    ticks = "".join(f"<span>{_fmt_time(dur * q / 4)}</span>" for q in range(5))
    legend = (f'<div class="tt-legend"><span><i style="background:{ACCENT};opacity:.6"></i>拍子网格（亮线 = 小节线）</span>'
              f'<span><i style="background:#3A3D45"></i>保留原样的段落</span>'
              + (f'<span><i style="background:{GOOD}"></i>转调</span>' if key_changes else '') +
              f'<span><i style="background:#fff"></i>播放位置（A、B 都会同步，点波形可跳转）</span></div>')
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
            main, alt, ch = "几乎没有声音", "", ""
        else:
            main = esc(t.name)
            alt = esc(t.candidates[1][0]) if len(t.candidates) > 1 and " / " not in t.name else ""
            ch = "，".join(f"{fmt_time(x)} 像 {esc(lab)}" for x, lab in t.changes[:4])
        rows.append(f"<tr><td class='tt-tstem'>{esc(stem)}</td><td class='tt-tmain'>{main}</td>"
                    f"<td>{alt}</td><td>{ch}</td></tr>")
    return (f"<div class='tt-panel'><div class='tt-panel-head'><span>每条分轨的音色（听感像什么）</span></div>"
            f"<p class='tt-tnote'>导入 DAW 时，在你自己的音源库里找同类音色就行；MIDI 轨道名和 GM 音色已按此设置。</p>"
            f"<div class='tt-tscroll'><table class='tt-timbre'><thead><tr><th>分轨</th><th>听感最像</th><th>其次</th>"
            f"<th>听起来不一样的段落</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>")


def eq_svg(eq_db, width: int = 1000, height: int = 150) -> str:
    """EQ correction per 1/3 octave as a line around 0 dB."""
    from .master import REF_CENTRES
    if not eq_db:
        return empty_panel("母带后显示 EQ 调整", height + 40)
    lo, hi = np.log2(25), np.log2(20000)
    px = lambda f: (np.log2(f) - lo) / (hi - lo) * width  # noqa: E731
    span = max(4.0, max(abs(v) for v in eq_db))
    py = lambda v: height / 2 - v / span * (height / 2 - 12)  # noqa: E731
    pts = " ".join(f"{px(f):.1f},{py(v):.1f}" for f, v in zip(REF_CENTRES, eq_db))
    grid = "".join(f'<line x1="{px(f):.1f}" y1="0" x2="{px(f):.1f}" y2="{height}" stroke="{LINE}"></line>'
                   for f in (100, 1000, 10000))
    zero = f'<line x1="0" y1="{height / 2}" x2="{width}" y2="{height / 2}" stroke="#3A3D45"></line>'
    svg = (f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="tt-wave" style="height:{height}px" '
           f'role="img" aria-label="EQ 调整曲线">{grid}{zero}'
           f'<polyline points="{pts}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
           f'vector-effect="non-scaling-stroke"></polyline></svg>')
    ticks = "".join(f'<span style="position:absolute;left:{px(f) / width * 100:.1f}%;transform:translateX(-50%)">{t}</span>'
                    for f, t in ((100, "100 Hz"), (1000, "1 kHz"), (10000, "10 kHz")))
    legend = (f'<div class="tt-legend"><span><i style="background:{ACCENT}"></i>EQ 调整（上 = 提升，下 = 衰减，'
              f'满格 ±{span:.0f} dB）</span></div>')
    return (f'<div class="tt-panel">{legend}{svg}'
            f'<div class="tt-axis" style="position:relative;height:18px;display:block">{ticks}</div></div>')


def dual_tempo_svg(before, after, target: float, width: int = 1000, height: int = 170, free=()) -> str:
    """Original vs locked tempo on the same axes. Smoothed with a ~4 s moving median (beat
    detection jitters by a few ms); lines break at gaps instead of bridging them; sections
    kept as they are (not locked) are shaded and carry no line."""
    xb, yb = before
    xa, ya = after
    if not xb:
        return empty_panel("锁定后显示速度曲线", height + 40)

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
    span = max(hi - lo, target * 0.04)
    mid = (hi + lo) / 2
    lo, hi = mid - span * 0.6, mid + span * 0.6
    x1 = max(list(xb) + list(xa) + [b for _, b in free] + [1.0])
    px = lambda x: x / x1 * width  # noqa: E731
    py = lambda v: height - (min(max(v, lo), hi) - lo) / (hi - lo) * height  # noqa: E731

    def path(xs, ys):
        return "M" + " L".join(f"{px(x):.1f},{py(v):.1f}" for x, v in zip(xs, ys))

    shade = "".join(f'<rect x="{px(a):.1f}" y="0" width="{max(1.0, px(b) - px(a)):.1f}" height="{height}" '
                    f'fill="#3A3D45" fill-opacity="0.35"></rect>' for a, b in free)
    parts = [f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="tt-curve" '
             f'role="img" aria-label="速度曲线：原曲和锁定后">',
             shade,
             f'<line x1="0" y1="{py(target):.1f}" x2="{width}" y2="{py(target):.1f}" stroke="#3A3E48" '
             f'stroke-dasharray="5 6"></line>']
    for xs, ys in sb:
        parts.append(f'<path d="{path(xs, ys)}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
                     f'vector-effect="non-scaling-stroke"></path>')
    for xs, ys in sa:
        parts.append(f'<path d="{path(xs, ys)}" fill="none" stroke="{GOOD}" stroke-width="2.5" '
                     f'vector-effect="non-scaling-stroke"></path>')
    parts.append("</svg>")
    ticks = "".join(f"<span>{_fmt_time(x1 * q / 3)}</span>" for q in range(4))
    head = (f'<div class="tt-panel-head"><span>速度曲线</span><span class="tt-legend">'
            f'<span><i style="background:{ACCENT}"></i>原曲</span>'
            f'<span><i style="background:{GOOD}"></i>锁定后（实测）</span>'
            + (f'<span><i style="background:#3A3D45"></i>保留原样（没锁）</span>' if free else '') +
            f'<span style="color:{FAINT}">虚线 = {target:g} BPM · 范围 {lo:.1f}–{hi:.1f}</span></span></div>')
    return f'<div class="tt-panel">{head}{"".join(parts)}<div class="tt-axis">{ticks}</div></div>'


def smoothed_range(curve, w: int = 16):
    """Min / max of a tempo curve after ~16-beat smoothing (what a listener hears as tempo)."""
    ys = np.asarray(curve[1], float)
    if len(ys) == 0:
        return 0.0, 0.0
    if len(ys) >= w:
        ys = np.convolve(ys, np.ones(w) / w, mode="valid")
    return float(ys.min()), float(ys.max())


def report_html(lines, title: str = "报告") -> str:
    items = []
    for ln in lines:
        if not ln.strip():
            continue
        color = MUTED
        if ln.startswith("诊断") or "完成" in ln:
            color = GOOD
        if ln.startswith(("注意", "不锁定", "出错")):
            color = WARN
        items.append(f'<li><i style="background:{color}"></i><span>{esc(ln)}</span></li>')
    return f'<div class="tt-panel tt-report"><div class="tt-panel-head"><span>{esc(title)}</span></div><ul>{"".join(items)}</ul></div>'


def error_html(msg: str) -> str:
    return f'<div class="tt-panel tt-error">{esc(msg)}</div>'


def svg_chart(xs, ys, title: str, y_unit: str, min_span: float = 0.0,
              empty_text: str = "暂无数据") -> str:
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
        parts.append(f'<line x1="{L}" x2="{W - R}" y1="{py(t):.1f}" y2="{py(t):.1f}" stroke="#2C2F37" />')
        parts.append(f'<text x="{L - 6}" y="{py(t) + 4:.1f}" text-anchor="end" fill="{FAINT}">{t:g}</text>')
    for t in ticks(x0, x1, 8):
        parts.append(f'<text x="{px(t):.1f}" y="{H - B + 16}" text-anchor="middle" fill="{FAINT}">{t:g}</text>')
    parts.append(f'<text x="{W - R}" y="{H - 4}" text-anchor="end" fill="{FAINT}">时间（秒）</text>')
    parts.append(f'<text x="12" y="{T - 8}" fill="{FAINT}">{esc(y_unit)}</text>')
    pts = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in zip(xs, ys))
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round" />')
    parts.append("</svg>")
    return f'<div class="tt-panel">{"".join(parts)}</div>'


CSS = f"""
.gradio-container {{ max-width: none !important; padding: 0 !important; background: {BG} !important; }}
.gradio-container, .gradio-container * {{ font-family: 'Segoe UI','Microsoft YaHei','PingFang SC','Noto Sans CJK SC',system-ui,sans-serif; }}
footer {{ display: none !important; }}
#tt-shell {{ gap: 0 !important; min-height: 100vh; flex-wrap: wrap; }}
#tt-side {{ background: {BG}; border-right: 1px solid #1F2128; padding: 24px 16px !important;
           flex: 0 0 250px !important; max-width: 250px !important; min-width: 220px !important; gap: 22px !important;
           align-self: stretch !important; min-height: 100vh; }}
.tt-html {{ padding: 0 !important; border: none !important; background: transparent !important; box-shadow: none !important; }}
.tt-html .html-container, .tt-html > .prose {{ padding: 0 !important; }}
#tt-main {{ padding: 28px 36px 40px !important; gap: 18px !important; flex: 999 1 640px !important; min-width: 0 !important; }}
.tt-logo {{ display: flex; align-items: center; gap: 10px; padding: 0 8px; color: {ACCENT}; }}
.tt-logo span {{ font-family: {NUM_FONT} !important; font-size: 19px; font-weight: 700; color: {TEXT_HI}; }}
#tt-nav {{ background: transparent !important; border: none !important; padding: 0 !important; }}
#tt-nav .wrap {{ display: flex; flex-direction: column; gap: 4px; }}
#tt-nav label {{ background: transparent !important; border: none !important; box-shadow: none !important;
                 color: #A3A09A !important; padding: 10px 12px 10px 18px !important; border-radius: 8px !important;
                 font-size: 14px !important; position: relative; cursor: pointer; width: 100%; }}
#tt-nav label input {{ display: none !important; }}
#tt-nav label:hover {{ background: #16181D !important; color: {TEXT_HI} !important; }}
#tt-nav label.selected, #tt-nav label:has(input:checked) {{ background: #1C1E24 !important; color: {TEXT_HI} !important; }}
#tt-nav label.selected::after, #tt-nav label:has(input:checked)::after {{ content: ""; position: absolute; left: 6px; top: 50%;
                 width: 3px; height: 18px; margin-top: -9px; border-radius: 2px; background: {ACCENT}; }}
#tt-nav label:nth-child(1) {{ margin-top: 24px; }}
#tt-nav label:nth-child(3) {{ margin-top: 42px; }}
#tt-nav label:nth-child(1)::before, #tt-nav label:nth-child(3)::before {{ position: absolute; left: 12px; top: -22px;
                 font-size: 11px; letter-spacing: .12em; color: {FAINT}; }}
#tt-nav label:nth-child(1)::before {{ content: "音频对齐"; }}
#tt-nav label:nth-child(3)::before {{ content: "MIDI 对齐"; }}
.tt-status {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; padding: 14px; display: flex;
              flex-direction: column; gap: 8px; font-size: 12px; color: {MUTED}; }}
.tt-status div {{ display: flex; justify-content: space-between; gap: 10px; }}
.tt-head h1 {{ margin: 0 0 6px; font-size: 28px; font-weight: 700; color: {TEXT_HI}; }}
.tt-head p {{ margin: 0; font-size: 14px; color: {MUTED}; }}
.tt-stats {{ display: flex; flex-wrap: wrap; gap: 14px; }}
.tt-stat {{ flex: 1 1 150px; min-width: 0; background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px;
            padding: 16px 18px; display: flex; flex-direction: column; gap: 6px; }}
.tt-stat-label {{ font-size: 12px; color: {MUTED}; letter-spacing: .04em; }}
.tt-stat-value {{ font-family: {NUM_FONT} !important; font-size: 30px; font-weight: 600; line-height: 1.1; white-space: nowrap; }}
.tt-stat-value.tt-long {{ font-size: 19px; }}
.tt-stat-value small {{ font-size: 14px; color: {MUTED}; font-weight: 500; margin-left: 6px; }}
.tt-stat-note {{ font-size: 12px; color: #8A877F; }}
.tt-panel {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 12px; padding: 16px 20px;
             display: flex; flex-direction: column; gap: 10px; color: {TEXT}; }}
.tt-panel-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px; font-size: 14px;
                  color: {TEXT_HI}; font-weight: 500; }}
.tt-legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: {MUTED}; font-weight: 400; }}
.tt-legend span {{ display: flex; align-items: center; gap: 6px; }}
.tt-legend i {{ display: inline-block; width: 12px; height: 3px; border-radius: 2px; }}
.tt-wave {{ width: 100%; height: 120px; display: block; }}
.tt-wavewrap {{ position: relative; cursor: pointer; }}
.tt-phlabel {{ position: absolute; top: -2px; transform: translateX(6px); white-space: nowrap;
  font: 600 11px/1.4 {NUM_FONT}, system-ui, sans-serif; color: #fff; background: rgba(14,15,18,.85);
  border: 1px solid #3A3D45; border-radius: 4px; padding: 1px 6px; pointer-events: none; display: none; }}
.tt-timbre {{ width: 100%; border-collapse: collapse; font-size: 14px; border: none !important; background: transparent !important; }}
.tt-timbre tr, .tt-timbre thead, .tt-timbre tbody {{ background: transparent !important; border: none !important; }}
.tt-timbre th {{ border-left: none !important; border-right: none !important; border-top: none !important; background: transparent !important; text-align: left; color: {MUTED}; font-weight: 500; padding: 6px 10px; border-bottom: 1px solid {LINE}; white-space: nowrap; }}
.tt-timbre td {{ border-left: none !important; border-right: none !important; border-top: none !important; background: transparent !important; padding: 8px 10px; border-bottom: 1px solid {LINE}; color: {TEXT_HI}; vertical-align: top; }}
.tt-tstem {{ white-space: nowrap; color: {MUTED} !important; }}
.tt-tmain {{ color: {ACCENT} !important; font-weight: 600; white-space: nowrap; }}
.tt-timbre td:nth-child(3) {{ white-space: nowrap; }}
.tt-tnote {{ color: {MUTED}; font-size: 13px; margin: 0 0 8px; }}
.tt-tscroll {{ overflow-x: auto; }}
.tt-keytag {{ position: absolute; bottom: 2px; transform: translateX(4px); white-space: nowrap;
  font: 600 11px/1.4 system-ui, sans-serif; color: {GOOD}; pointer-events: none;
  background: rgba(14,15,18,.85); border-radius: 4px; padding: 0 5px; }}
.tt-phlabel.tt-right {{ transform: translateX(calc(-100% - 6px)); }}
.tt-curve {{ width: 100%; height: 170px; display: block; }}
.tt-axis {{ display: flex; justify-content: space-between; font-size: 11px; color: {FAINT}; font-family: {MONO_FONT} !important; }}
.tt-report ul {{ margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }}
.tt-report li {{ display: flex; gap: 10px; font-size: 13px; line-height: 1.6; color: #CFCBC3; }}
.tt-report li i {{ flex: none; width: 7px; height: 7px; border-radius: 50%; margin-top: 8px; }}
.tt-empty {{ display: flex; align-items: center; justify-content: center; color: {FAINT}; font-size: 13px;
             border: 1px dashed #333741; border-radius: 12px; background: {PANEL}; }}
.tt-error {{ color: {WARN}; border-color: #5A3A2C; }}
.tt-card {{ background: {PANEL} !important; border: 1px solid {LINE} !important; border-radius: 12px !important; }}
#tt-main .prose, #tt-main .md {{ color: {TEXT}; }}
#tt-main .prose h3 {{ color: {TEXT_HI}; }}
"""


PLAYHEAD_JS = r"""
<meta name="google" content="notranslate">
<script>
document.documentElement.lang = "zh-CN";
document.documentElement.setAttribute("translate", "no");
</script>
<script>
(() => {
  // gradio's waveform players create their <audio> inside a shadow root; catch them on play()
  const media = [];
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    if (!media.includes(this)) media.push(this);
    last = this;
    return play.apply(this, arguments);
  };
  let last = null;
  const owner = (el) => {
    let e = el;
    while (e) {
      if (e.id === "tt-before" || e.id === "tt-after") return e.id;
      e = e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
    }
    return null;
  };
  const interp = (x, xs, ys) => {
    if (!xs.length) return x;
    if (x <= xs[0]) return ys[0] + (x - xs[0]);
    const n = xs.length - 1;
    if (x >= xs[n]) return ys[n] + (x - xs[n]);
    let lo = 0, hi = n;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }
    const f = (x - xs[lo]) / ((xs[lo + 1] - xs[lo]) || 1);
    return ys[lo] + f * (ys[lo + 1] - ys[lo]);
  };
  const fmt = (t) => { t = Math.max(0, t); const m = Math.floor(t / 60), s = Math.floor(t % 60); return m + ":" + String(s).padStart(2, "0"); };
  const box = () => document.querySelector(".tt-wavebox");
  let cacheEl = null, map = null;
  const getMap = (b) => {
    if (b !== cacheEl) { cacheEl = b; try { map = JSON.parse(b.dataset.map); } catch (e) { map = null; } }
    return map;
  };
  const tick = () => {
    const b = box();
    if (b) {
      const m = getMap(b);
      const line = b.querySelector(".tt-ph"), label = b.querySelector(".tt-phlabel");
      const live = media.filter((x) => x.isConnected && owner(x));
      const cur = live.find((x) => !x.paused) || (last && live.includes(last) ? last : null);
      if (m && line && cur) {
        const who = owner(cur), t = cur.currentTime;
        const tout = who === "tt-before" ? interp(t, m.src, m.dst) : t;
        const frac = Math.min(1, Math.max(0, tout / m.dur));
        const vb = line.ownerSVGElement.viewBox.baseVal;
        const x = frac * vb.width;
        line.setAttribute("x1", x); line.setAttribute("x2", x);
        line.style.display = "";
        line.setAttribute("stroke", who === "tt-before" ? "#7FB2FF" : "#FFFFFF");
        label.style.display = "block";
        label.style.left = (frac * 100) + "%";
        label.textContent = who === "tt-before"
          ? "A 原曲 " + fmt(t) + " → 锁定后 " + fmt(tout)
          : "B 锁定后 " + fmt(t);
        label.classList.toggle("tt-right", frac > 0.75);
      } else if (line) { line.style.display = "none"; if (label) label.style.display = "none"; }
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  // click the overview waveform: seek the last used player (A or B) to the same musical spot
  document.addEventListener("click", (ev) => {
    const wrap = ev.target.closest && ev.target.closest(".tt-wavewrap");
    if (!wrap) return;
    const b = wrap.closest(".tt-wavebox"), m = getMap(b);
    const live = media.filter((x) => x.isConnected && owner(x));
    const cur = live.find((x) => !x.paused) || (last && live.includes(last) ? last : null);
    if (!m || !cur) return;
    const r = wrap.getBoundingClientRect();
    const tout = (ev.clientX - r.left) / r.width * m.dur;
    cur.currentTime = owner(cur) === "tt-before" ? Math.max(0, interp(tout, m.dst, m.src)) : tout;
  });
})();
</script>
"""
