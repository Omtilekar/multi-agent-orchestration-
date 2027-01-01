"""Draws docs/images/local-inference.svg from bench/compare_results.json: uv run python bench/chart.py"""
import json
from pathlib import Path

HERE = Path(__file__).parent
W, H, LEFT, RIGHT, TOP, BOTTOM = 860, 500, 64, 30, 96, 56
X_MAX, Y_MIN, Y_MAX = 300, 55, 100
INK, SOFT, GRID = "#191919", "#666666", "#ececec"
# name: label, and where it goes: dx, dy, anchor
POINTS = {
    "bonsai-2:9b": ("9B, 2-bit (our model)", 9, -10, "start"), "bonsai-2:4b": ("4B, 2-bit", 11, 4, "start"),
    "bonsai-2:2b": ("2B, 2-bit", 0, -13, "middle"), "bonsai-2:27b": ("27B, 2-bit", 11, 4, "start"),
    "qwen3.5:9b-q4_K_M": ("9B, 4-bit", 0, 22, "middle"), "qwen3.5:4b-q4_K_M": ("4B, 4-bit", 9, 20, "start"),
    "qwen3.5:4b-q8_0": ("4B, 8-bit", 0, -13, "middle"), "qwen3.5:2b-q4_K_M": ("2B, 4-bit", 11, 4, "start"),
    "qwen3.5:2b-q8_0": ("2B, 8-bit", 0, -13, "middle"), "qwen3.5:2b-bf16": ("2B, 16-bit", 0, 22, "middle"),
}
COLORS = {"bonsai": "#257de0", "qwen3.5": "#f47230"}


def quality(m):
    """The share of right answers in the parts of the evals that every model could do."""
    parts = [m["routing"]["right"], m["chat"]["follow_ups"], m["chat"]["passed_on"], m["feedback"]["like_marked_with"],
             m["feedback"]["others_with"], m["memory"]["changed_with"], m["memory"]["others_with"]]
    return 100 * sum(p[0] for p in parts) / sum(p[1] for p in parts)


def main():
    models = json.loads((HERE / "compare_results.json").read_text(encoding="utf-8"))["models"]
    x = lambda v: LEFT + v / X_MAX * (W - LEFT - RIGHT)
    y = lambda v: TOP + (Y_MAX - v) / (Y_MAX - Y_MIN) * (H - TOP - BOTTOM)
    text = lambda px, py, s, size=13, color=INK, anchor="start", weight=400: (
        f'<text x="{px:.0f}" y="{py:.0f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>')
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Segoe UI, system-ui, sans-serif" role="img" '
           'aria-label="Speed and quality of ten local models. The numbers are in the table of the report.">',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
           text(20, 30, "The same model at different sizes and compression levels", 18, weight=600),
           text(20, 52, "Right answers of our agents on made-up questions and mail, and writing speed. RTX 5060 laptop, 8 GB.", 13, SOFT)]
    for i, (label, color) in enumerate((("Bonsai 2 (ternary weights)", COLORS["bonsai"]), ("Qwen3.5 (4, 8 or 16 bits)", COLORS["qwen3.5"]))):
        out += [f'<circle cx="{26 + i * 220}" cy="74" r="5" fill="{color}"/>', text(38 + i * 220, 78, label, 13)]
    for v in range(60, 101, 10):
        out += [f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y(v):.0f}" y2="{y(v):.0f}" stroke="{GRID}"/>', text(LEFT - 8, y(v) + 4, f"{v}%", 12, SOFT, "end")]
    for v in range(0, X_MAX + 1, 50):
        out.append(text(x(v), H - BOTTOM + 20, v, 12, SOFT, "middle"))
    out.append(text((LEFT + W - RIGHT) / 2, H - 12, "Tokens written per second", 13, SOFT, "middle"))
    for name, (label, dx, dy, anchor) in POINTS.items():
        px, py = x(models[name]["speed"]["write_tok_s_short"]), y(quality(models[name]))
        out += [f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{COLORS["bonsai" if "bonsai" in name else "qwen3.5"]}" stroke="#ffffff" stroke-width="2"/>',
                text(px + dx, py + dy, label, 13, anchor=anchor, weight=600 if "our" in label else 400)]
    (HERE.parent / "docs/images/local-inference.svg").write_text("\n".join([*out, "</svg>"]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
