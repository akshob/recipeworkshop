"""Generate the original Recipe Workshop iOS icon with Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw


def cubic(start, a, b, end):
    return [
        tuple(
            (1 - t) ** 3 * start[i]
            + 3 * (1 - t) ** 2 * t * a[i]
            + 3 * (1 - t) * t**2 * b[i]
            + t**3 * end[i]
            for i in range(2)
        )
        for t in (step / 48 for step in range(49))
    ]


image = Image.new("RGB", (2048, 2048), "#233e2d")
draw = ImageDraw.Draw(image)


def scaled(points):
    return [(round(x * 2), round(y * 2)) for x, y in points]


draw.ellipse((298, 298, 1750, 1750), outline="#a4ad73", width=9)
draw.ellipse((348, 348, 1700, 1700), outline="#e0cb90", width=22)
start, tip = (285, 697), (725, 298)
leaf = cubic(start, (273, 447), (482, 283), tip) + cubic(tip, (749, 553), (556, 763), start)
draw.polygon(scaled(leaf), fill="#dce1ac")
stem = cubic((260, 747), (405, 647), (515, 487), (653, 367))
draw.line(scaled(stem), fill="#233e2d", width=21)
for points in [
    ((408, 614), (390, 538), (406, 484), (430, 441)),
    ((475, 542), (544, 560), (595, 528), (619, 498)),
    ((525, 483), (514, 445), (527, 409), (547, 382)),
]:
    draw.line(scaled(cubic(*points)), fill="#52694c", width=9)

target = Path(__file__).resolve().parents[1] / "Resources/Assets.xcassets/AppIcon.appiconset/AppIcon.png"
image.resize((1024, 1024), Image.Resampling.LANCZOS).save(target, optimize=True)
