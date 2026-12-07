"""Which maximum of a lift curve is the stall: the candidate condition and the template match."""

from pathlib import Path

import yaml

from _svg import Svg

from aero_kernel.solvers.stall_math import (
    StallTemplate,
    local_extrema,
    main_extremum,
    template_score,
)

CAPTION = (
    "Which maximum of the lift curve is the stall. Scanning from alpha = 0 upwards, a local maximum "
    "is a candidate (filled or open circle) if it is higher than every maximum before it, or if the "
    "curve climbs back to it by at least q of the dip behind a higher one; a bump that climbs back "
    "less is none (cross). Each candidate is scored by how well the curve from a before to b behind "
    "it follows the template 'rise, maximum, sharp fall'; the highest score is the stall (filled). "
    "Five illustrative curves (hand examples, not computed polars), picked by the kernel's own "
    "function on a 0.25 deg sweep with the canon's values."
)

STEP = 0.25  # deg, the sweep spacing of the kernel
ALPHA_LO, ALPHA_HI = -4.0, 25.0
CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"

# Hand examples: knots of a monotone cubic through (alpha in deg, C_L).
CASES = (
    (
        "1  One maximum, sharp fall",
        "The usual case: one candidate.",
        ((-4, -0.2), (0, 0.25), (8, 1.0), (12, 1.25), (14, 1.0), (18, 0.82), (25, 0.78)),
    ),
    (
        "2  A shoulder before the stall",
        "The curve rises on behind the shoulder: low score.",
        (
            (-4, -0.15),
            (0, 0.3),
            (6, 0.92),
            (7, 0.95),
            (8, 0.945),
            (10, 1.05),
            (15, 1.32),
            (17, 1.05),
            (20, 0.9),
            (25, 0.85),
        ),
    ),
    (
        "3  A higher hump before the crash",
        "The curve climbs back to the later maximum: it wins.",
        (
            (-4, -0.1),
            (0, 0.35),
            (5, 1.2),
            (7, 1.45),
            (9.5, 1.3),
            (13, 1.4),
            (15, 1.0),
            (19, 0.85),
            (25, 0.8),
        ),
    ),
    (
        "4  A plateau after the stall",
        "Higher, but barely falls behind it: low score.",
        (
            (-4, -0.2),
            (0, 0.2),
            (7, 0.75),
            (9.5, 0.86),
            (12, 0.74),
            (15, 0.76),
            (22, 0.885),
            (23.5, 0.875),
            (25, 0.874),
        ),
    ),
    (
        "5  A bump inside the descent",
        "It climbs back too little: no candidate.",
        (
            (-4, -0.2),
            (0, 0.3),
            (5, 1.1),
            (7, 1.40),
            (9.5, 1.22),
            (10.75, 1.245),
            (14, 1.0),
            (18, 0.93),
            (25, 0.92),
        ),
    ),
)


def template() -> StallTemplate:
    """The kernel's template on the sweep, from the canon's config values."""
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    return StallTemplate.on_grid(
        STEP,
        rise_deg=config["opt_stall_template_rise_deg"]["value"],
        fall_deg=config["opt_stall_template_fall_deg"]["value"],
        rise_weight=config["opt_stall_template_rise_weight"]["value"],
        recovery=config["opt_stall_candidate_recovery_fraction"]["value"],
    )


def pchip(knots: tuple[tuple[float, float], ...], x: float) -> float:
    """A monotone cubic through the knots (Fritsch-Carlson): no overshoot, extrema at knots only."""
    xs = [float(k[0]) for k in knots]
    ys = [float(k[1]) for k in knots]
    h = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(len(h))]
    m = [d[0]]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] <= 0:
            m.append(0.0)
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m.append((w1 + w2) / (w1 / d[i - 1] + w2 / d[i]))
    m.append(d[-1])
    i = max(j for j in range(len(h)) if xs[j] <= x) if x < xs[-1] else len(h) - 1
    t = (x - xs[i]) / h[i]
    return (
        (2 * t**3 - 3 * t**2 + 1) * ys[i]
        + (t**3 - 2 * t**2 + t) * h[i] * m[i]
        + (-2 * t**3 + 3 * t**2) * ys[i + 1]
        + (t**3 - t**2) * h[i] * m[i + 1]
    )


def sweep(knots: tuple[tuple[float, float], ...]) -> tuple[list[float], list[float]]:
    """The example curve sampled like the kernel's sweep."""
    count = round((ALPHA_HI - ALPHA_LO) / STEP) + 1
    alphas = [ALPHA_LO + k * STEP for k in range(count)]
    return alphas, [pchip(knots, a) for a in alphas]


def classify(
    alphas: list[float], cl: list[float], tmpl: StallTemplate
) -> list[tuple[int, str, float, float | None]]:
    """Every local maximum above alpha = 0: (index, 'stall' | 'candidate' | 'none', score, recovery).

    The recovery is the share of the dip behind a higher earlier maximum the curve climbs back to the
    maximum, ``None`` where nothing higher lies before it. The stall is the kernel's own pick; the
    classification of the others restates its candidate condition for the labels.
    """
    start = min(range(len(alphas)), key=lambda k: abs(alphas[k]))
    pick = main_extremum(cl, maximum=True, template=tmpl, start=start)
    marks: list[tuple[int, str, float, float | None]] = []
    record_at: int | None = None
    for found in local_extrema(cl[start:], maximum=True):
        k = start + found
        score = template_score(cl, k, tmpl)
        recovery = None
        if record_at is not None and cl[k] <= cl[record_at]:
            valley = min(cl[record_at : k + 1])
            recovery = (cl[k] - valley) / (cl[record_at] - valley)
        if k == pick:
            kind = "stall"
        elif recovery is None or recovery >= tmpl.recovery:
            kind = "candidate"
        else:
            kind = "none"
        marks.append((k, kind, score, recovery))
        if record_at is None or cl[k] > cl[record_at]:
            record_at = k
    return marks


def panel(svg: Svg, x0: float, y0: float, case: tuple, tmpl: StallTemplate) -> None:
    """One example: the curve, its maxima and the template window of the stall."""
    title, note, knots = case
    alphas, cl = sweep(knots)
    w, h = 400.0, 170.0
    c_lo, c_hi = -0.3, 2.0

    def px(a: float, c: float) -> tuple[float, float]:
        return x0 + (a - ALPHA_LO) / (ALPHA_HI - ALPHA_LO) * w, y0 + h - (c - c_lo) / (
            c_hi - c_lo
        ) * h

    svg.text(x0, y0 - 26, title, "fg-h")
    svg.text(x0, y0 - 10, note, "fg-m")
    marks = classify(alphas, cl, tmpl)
    for k, kind, _, _ in marks:
        if kind == "stall":
            a = alphas[k]
            left, _ = px(a - tmpl.rise * STEP, 0)
            right, _ = px(min(a + tmpl.fall * STEP, ALPHA_HI), 0)
            svg.rect(left, y0, right - left, h, "fg-gap")
    svg.line(*px(ALPHA_LO, 0), *px(ALPHA_HI, 0), "fg-thin")
    svg.line(*px(0, c_lo), *px(0, c_hi), "fg-thin")
    svg.text(px(ALPHA_HI, 0)[0], px(0, 0)[1] + 14, "alpha (deg)", "fg-m", "end")
    svg.text(px(0, c_hi)[0] + 5, y0 + 10, "C_L", "fg-m")
    svg.poly([px(a, c) for a, c in zip(alphas, cl, strict=True)], "fg-ln", close=False)
    for k, kind, score, recovery in marks:
        x, y = px(alphas[k], cl[k])
        back = "" if recovery is None else f", climbs back {100 * recovery:.0f} %"
        if kind == "stall":
            svg.circle(x, y, 5.5, "fg-accf")
            svg.text(x + 6, y - 26, f"stall {alphas[k]:g} deg, score {score:.2f}", "fg-acct", "end")
            if back:
                svg.text(x + 6, y - 12, back.lstrip(", "), "fg-m", "end")
        elif kind == "candidate":
            svg.circle(x, y, 5, "fg-box")
            svg.circle(x, y, 5, "fg-acc")
            svg.text(x, y + 20, f"candidate, score {score:.2f}", "fg-m", "middle")
        else:
            svg.line(x - 5, y - 5, x + 5, y + 5, "fg-bad")
            svg.line(x - 5, y + 5, x + 5, y - 5, "fg-bad")
            svg.text(x + 12, y - 22, f"climbs back {100 * recovery:.0f} %: none", "fg-badt")
            svg.text(x + 12, y - 8, f"(alone it would score {score:.2f})", "fg-m")


def template_panel(svg: Svg, x0: float, y0: float, tmpl: StallTemplate) -> None:
    """The template itself over the offset from a maximum."""
    weights = tmpl.weights()
    raw = [
        tmpl.rise_weight * o / tmpl.rise if o < 0 else -o / tmpl.fall
        for o in range(-tmpl.rise, tmpl.fall + 1)
    ]
    a, b = tmpl.rise * STEP, tmpl.fall * STEP
    w, h = 400.0, 170.0

    def px(offset: float, v: float) -> tuple[float, float]:
        return x0 + (offset + a + 1) / (a + b + 2) * w, y0 + 20 + (-v) / 1.15 * (h - 40)

    svg.text(x0, y0 - 26, "The template: rise, maximum, sharp fall", "fg-h")
    svg.text(
        x0, y0 - 10, "Laid over each candidate; the curve's samples are projected on it.", "fg-m"
    )
    pts = [px(o * STEP, v) for o, v in zip(range(-tmpl.rise, tmpl.fall + 1), raw, strict=True)]
    svg.poly(pts, "fg-acc", close=False)
    svg.circle(*px(0, 0), 5.5, "fg-accf")
    svg.text(px(0, 0)[0], px(0, 0)[1] - 12, "maximum", "fg-acct", "middle")
    y_dim = y0 + h + 4
    svg.dim(px(-a, 0)[0], y_dim, px(0, 0)[0], y_dim, f"a = {a:g} deg", shift=14)
    svg.dim(px(0, 0)[0], y_dim, px(b, 0)[0], y_dim, f"b = {b:g} deg", shift=14)
    svg.text(
        px(-a, 0)[0],
        px(-a, -tmpl.rise_weight)[1] + 16,
        f"rise: {tmpl.rise_weight:g}",
        "fg-m",
        "middle",
    )
    svg.text(px(b, 0)[0], px(b, -1)[1] + 16, "fall: 1", "fg-m", "end")
    svg.text(x0, y0 + h + 44, f"{len(weights)} weights, mean removed, unit norm.", "fg-m")
    svg.text(
        x0,
        y0 + h + 60,
        "Score = sum of weight x (C_L - window mean): the size of the fall counts.",
        "fg-m",
    )


def build() -> str:
    """The figure as SVG text."""
    tmpl = template()
    svg = Svg(900, 1010, "Which maximum is the stall", CAPTION)
    template_panel(svg, 30, 50, tmpl)
    panel(svg, 470, 50, CASES[0], tmpl)
    panel(svg, 30, 330, CASES[1], tmpl)
    panel(svg, 470, 330, CASES[2], tmpl)
    panel(svg, 30, 610, CASES[3], tmpl)
    panel(svg, 470, 610, CASES[4], tmpl)
    q = round(100 * tmpl.recovery)
    y = 880
    svg.text(30, y, "Legend", "fg-h")
    svg.circle(36, y + 24, 5.5, "fg-accf")
    svg.text(50, y + 28, "the stall: best score among the candidates", "fg-t")
    svg.circle(36, y + 48, 5, "fg-box")
    svg.circle(36, y + 48, 5, "fg-acc")
    svg.text(50, y + 52, "candidate: higher than every maximum before it,", "fg-t")
    svg.text(50, y + 68, f"or the curve climbs back at least q = {q} % of the dip to it", "fg-t")
    svg.line(31, y + 83, 41, y + 93, "fg-bad")
    svg.line(31, y + 93, 41, y + 83, "fg-bad")
    svg.text(50, y + 92, f"climbs back less than {q} %: no candidate", "fg-t")
    svg.rect(470, y + 18, 12, 12, "fg-gap")
    svg.text(490, y + 28, "the template window around the stall", "fg-t")
    svg.text(470, y + 52, "Climbs back: (C_L - lowest C_L of the dip) divided by", "fg-m")
    svg.text(470, y + 68, "(higher maximum before - lowest C_L of the dip).", "fg-m")
    svg.text(470, y + 92, "Where a higher maximum lies before the stall, the", "fg-m")
    svg.text(470, y + 108, "solver's window of alpha starts in the dip.", "fg-m")
    return svg.render()
