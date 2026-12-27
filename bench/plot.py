"""Draw a compact angular comparison from the executable's linear-light output."""
import csv
from math import asinh
from pathlib import Path
import subprocess
import sys

data = subprocess.check_output([sys.argv[1], "--profiles"], text=True)
rows = list(csv.DictReader(data.splitlines()))
svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 483" role="img">',
       '<title>GGX reflection at equal exposure, in two synthetic material footprints</title>',
       '<desc>Fine grain has a broad highlight. The grooved reference has two peaks '
       'that no single roughness can reproduce.</desc>',
       '<rect width="960" height="483" rx="14" fill="#10161f"/>',
       '<g font-family="Inter,Segoe UI,Arial,sans-serif" fill="#e5ecf3">',
       '<text x="28" y="40" font-size="18" font-weight="600">GlintBake</text>',
       '<text x="930" y="40" font-size="14" fill="#a5b7cb" text-anchor="end">'
       'GGX  /  64 texels to one  /  Fixed exposure</text>',
       '<path d="M28 60H932" stroke="#2a394a"/>']
for x, surface, title in [(156, "sand", "Fine grain"), (558, "grooves", "Twin slopes")]:
    subset = [r for r in rows if r["surface"] == surface]
    svg.append(f'<text x="{x}" y="92" font-size="18" font-weight="600">{title}</text>')
    for i, name in enumerate(["reference", "box", "vmf", "fit", "dual"]):
        y = 108 + i*65
        key = name + surface
        svg.append(f'<defs><linearGradient id="{key}">')
        positions = []
        for j, point in enumerate(subset):
            u = j/(len(subset)-1)
            value = float(point[name])
            # Same response curve and tint in both columns.
            rgb = [round(255*(c*value/(1+c*value))**(1/2.2)) for c in (.88, .51, .28)]
            color = "#%02x%02x%02x" % tuple(rgb)
            if j % 4 == 0:
                svg.append(f'<stop offset="{u:.3f}" stop-color="{color}"/>')
            if j % 2 == 0:
                positions.append(f"{x+u*374:.2f},{y+49-42*asinh(value)/asinh(15):.2f}")
        svg.append('</linearGradient></defs>')
        svg.append(f'<rect x="{x}" y="{y}" width="374" height="53" rx="4" fill="url(#{key})"/>')
        svg.append(f'<polyline points="{" ".join(positions)}" stroke="#192232" stroke-opacity=".65" '
                   'stroke-width="1.6" fill="none"/>')
    for dx, label in [(0,"−40°"), (187,"0°"), (374,"+40°")]:
        align = {0:"start", 187:"middle", 374:"end"}[dx]
        svg.append(f'<text x="{x+dx}" y="456" font-size="14" text-anchor="{align}" fill="#a5b7cb">{label}</text>')
for i, label in enumerate(["Reference", "Box", "vMF", "GGX fit", "Two lobes"]):
    color = "#ffca9a" if i == 4 else "#e5ecf3"
    svg.append(f'<text x="28" y="{141+65*i}" font-size="17" fill="{color}">{label}</text>')
svg.append('<text x="28" y="456" font-size="14" fill="#a5b7cb">Light angle</text></g></svg>')
Path(__file__).resolve().parents[1].joinpath('docs/highlights.svg').write_text("\n".join(svg)+"\n", encoding="utf-8")
