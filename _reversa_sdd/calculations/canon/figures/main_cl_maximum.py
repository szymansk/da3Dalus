"""Which maximum of a lift curve is the stall: the record condition and the template match."""

from pathlib import Path

import yaml

from _svg import Svg

from aero_kernel.solvers.stall_math import StallTemplate, main_extremum, template_score

CAPTION = (
    "Which maximum of the lift curve is the stall. Scanning from alpha = 0 upwards, only a local "
    "maximum higher than every maximum before it is a candidate (filled or open circle); a lower one "
    "is none (cross). Each candidate is scored by how well the curve from a before to b behind it "
    "follows the template 'rise, maximum, sharp fall'; the highest score is the stall (filled). "
    "Four illustrative curves (hand examples, not computed polars), picked by the kernel's own "
    "function on a 0.25 deg sweep with the canon's template values."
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
        "The later maximum is lower: no candidate.",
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
)


def template() -> StallTemplate:
    """The kernel's template on the sweep, from the canon's config values."""
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    return StallTemplate.on_grid(
        STEP,
        rise_deg=config["opt_stall_template_rise_deg"]["value"],
        fall_deg=config["opt_stall_template_fall_deg"]["value"],
        rise_weight=config["opt_stall_template_rise_weight"]["value"],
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
) -> list[tuple[int, str, float]]:
    """Every local maximum above alpha = 0: (index, 'stall' | 'candidate' | 'lower', score)."""
    start = min(range(len(alphas)), key=lambda k: abs(alphas[k]))
    pick = main_extremum(cl, maximum=True, template=tmpl, start=start)
    marks, record = [], float("-inf")
    for k in range(start + 1, len(cl) - 1):
        if cl[k - 1] <= cl[k] > cl[k + 1]:
            score = template_score(cl, k, tmpl)
            if k == pick:
                marks.append((k, "stall", score))
            elif cl[k] > record:
                marks.append((k, "candidate", score))
            else:
                marks.append((k, "lower", score))
            record = max(record, cl[k])
    return marks


def panel(svg: Svg, x0: float, y0: float, case: tuple, tmpl: StallTemplate) -> None:
    """One example: the curve, its maxima and the template window of the stall."""
    title, note, knots = case
    alphas, cl = sweep(knots)
    w, h = 400.0, 170.0
    c_lo, c_hi = -0.3, 1.8

    def px(a: float, c: float) -> tuple[float, float]:
        return x0 + (a - ALPHA_LO) / (ALPHA_HI - ALPHA_LO) * w, y0 + h - (c - c_lo) / (
            c_hi - c_lo
        ) * h

    svg.text(x0, y0 - 26, title, "fg-h")
    svg.text(x0, y0 - 10, note, "fg-m")
    marks = classify(alphas, cl, tmpl)
    for k, kind, _ in marks:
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
    for k, kind, score in marks:
        x, y = px(alphas[k], cl[k])
        if kind == "stall":
            svg.circle(x, y, 5.5, "fg-accf")
            svg.text(x, y - 12, f"stall {alphas[k]:g} deg, score {score:.2f}", "fg-acct", "middle")
        elif kind == "candidate":
            svg.circle(x, y, 5, "fg-box")
            svg.circle(x, y, 5, "fg-acc")
            svg.text(x, y - 12, f"candidate, score {score:.2f}", "fg-m", "middle")
        else:
            svg.line(x - 5, y - 5, x + 5, y + 5, "fg-bad")
            svg.line(x - 5, y + 5, x + 5, y - 5, "fg-bad")
            svg.text(x + 12, y - 22, "lower than before: none", "fg-badt")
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
    svg = Svg(900, 840, "Which maximum is the stall", CAPTION)
    template_panel(svg, 30, 50, tmpl)
    panel(svg, 470, 50, CASES[0], tmpl)
    panel(svg, 30, 330, CASES[1], tmpl)
    panel(svg, 470, 330, CASES[2], tmpl)
    panel(svg, 30, 610, CASES[3], tmpl)
    tx = 470
    svg.text(tx, 600, "Legend", "fg-h")
    svg.circle(tx + 6, 624, 5.5, "fg-accf")
    svg.text(tx + 20, 628, "the stall: best score among the candidates", "fg-t")
    svg.circle(tx + 6, 648, 5, "fg-box")
    svg.circle(tx + 6, 648, 5, "fg-acc")
    svg.text(tx + 20, 652, "candidate: higher than every maximum before it", "fg-t")
    svg.line(tx + 1, 667, tx + 11, 677, "fg-bad")
    svg.line(tx + 1, 677, tx + 11, 667, "fg-bad")
    svg.text(tx + 20, 676, "lower than or equal to one before it: no candidate", "fg-t")
    svg.rect(tx, 690, 12, 12, "fg-gap")
    svg.text(tx + 20, 700, "the template window around the stall", "fg-t")
    svg.text(tx, 734, "Why a lower later maximum never counts: the stall", "fg-m")
    svg.text(tx, 750, "speed is the smallest speed that still carries the", "fg-m")
    svg.text(tx, 766, "weight, and the higher maximum before it reaches", "fg-m")
    svg.text(tx, 782, "that at a lower speed.", "fg-m")
    return svg.render()
