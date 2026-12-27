"""Render a silent side-by-side video from the measured linear frame stacks."""
import argparse
import csv
from functools import lru_cache
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from motion import FRAMES, METHODS, TRACKS, camera

W, H = 1536, 960
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
TEXT, MUTED = "#eff4fa", "#a6b6c8"
COLORS = ("#d4e1f1", "#efac78", "#86b8f9", "#66ead3")
LEFT = (54, 418, 782, 1146)
SCENES = [
    ("painted_metal_shutter", "正视涂漆金属卷帘", "near"),
    ("metal_plate", "斜视金属板", "oblique"),
    ("blue_metal_plate", "侧光下的蓝色金属板", "off"),
    ("brown_leather", "斜视棕色皮革", "oblique"),
    ("corrugated_iron", "正视波纹铁皮", "near"),
]


@lru_cache(None)
def font(size, bold):
    weight = "Bold" if bold else "Regular"
    return ImageFont.truetype(str(FONT_DIR / ("NotoSansCJK-" + weight + ".ttc")), size, index=2)


def label(draw, xy, text, size, color=TEXT, bold=False, anchor="lm"):
    draw.text(xy, text, font=font(size, bold), fill=color, anchor=anchor)


def palette(colors):
    colors = np.array(colors, dtype=float)
    positions = np.linspace(0, 255, len(colors))
    return np.column_stack([np.interp(np.arange(256), positions, c) for c in colors.T]).astype("u1")


LIGHT = palette([(12, 19, 28), (52, 74, 97), (126, 148, 165), (206, 217, 219), (255, 251, 235)])
ERROR = palette([(10, 17, 30), (37, 61, 104), (118, 72, 138), (219, 92, 91), (255, 184, 96),
                 (255, 246, 176)])


def mapped(values, lut):
    return lut[np.round(np.clip(values, 0, 1)*255).astype("u1")]


def picture(data):
    return Image.fromarray(data).resize((336, 288), resample=Image.Resampling.NEAREST)


class Sheet:
    def __init__(self, folder, number, selected):
        name, title, track = SCENES[number]
        stack = np.log1p(np.load(folder / name / (track+".npy")))[:, :4]
        v, light, _ = TRACKS[track]
        low, high = np.quantile(stack[:, 0], [.005, .995])
        self.signal = mapped((stack-low)/max(.01, high-low), LIGHT)
        residual = stack[:, 1:] - stack[:, :1]
        cap = max(.01, np.quantile(np.abs(residual), .995))
        self.heat = mapped(np.abs(residual)/cap, ERROR)
        series = np.sqrt(np.mean(residual**2, axis=(2, 3)))
        rms = np.sqrt(np.mean(series**2, axis=0))
        delta = np.sqrt(np.mean(np.diff(residual, axis=0)**2, axis=(0, 2, 3)))

        self.canvas = Image.new("RGB", (W, H), "#0e1520")
        d = ImageDraw.Draw(self.canvas)
        label(d, (54, 42), "GlintBake", 29, COLORS[3], True)
        label(d, (234, 44), "0.2    /    BC5 + BC7    /    CPU 材质测试", 20, MUTED)
        label(d, (1482, 43), f"0{number+1}    /    0{len(SCENES)}", 21, MUTED, True, "rm")
        label(d, (54, 104), title, 36, TEXT, True)
        label(d, (1482, 106), f"视角  {v}°      光源  {light}°      •      Poly Haven  /  {name}",
              20, MUTED, anchor="rm")
        d.line((54, 150, 1482, 150), "#344457", 2)
        for j, (x, title) in enumerate(zip(LEFT, ("逐纹素积分", "bEngine 原生", "vMF", "GlintBake 拟合"))):
            label(d, (x, 186), title, 24, COLORS[j], True)
            if j and METHODS[j-1] == selected:
                d.rounded_rectangle((x+217, 169, x+335, 204), radius=5, fill="#17463f")
                label(d, (x+276, 186), "自动选用", 18, "#91f2db", True, "mm")
            if j:
                label(d, (x, 548), f"高光  {rms[j-1]:.4f}", 20, COLORS[j], True)
                label(d, (x+336, 548), f"帧间  {delta[j-1]:.4f}", 20, TEXT, anchor="rm")
        label(d, (54, 548), "逐帧高光误差", 20, TEXT, True)
        label(d, (390, 548), "越低越好", 18, MUTED, anchor="rm")
        self.curves = 1.12*series.max()
        self.points = []
        for step in range(4):
            value = self.curves * (1-step/3)
            y = 593 + step*50
            d.line((118, y, 389, y), "#2a3d52", 1)
            label(d, (54, y), f"{value:.3f}", 16, MUTED)
        for j in range(3):
            points = [(118+round(271*i/(FRAMES-1)), 743-round(150*y/self.curves))
                      for i, y in enumerate(series[:, j])]
            self.points.append(points)
            d.line(points, COLORS[j+1], 3, joint="curve")
        label(d, (54, 793), "右侧为绝对误差", 19, TEXT, True)
        bar = np.broadcast_to(ERROR[None], (13, 256, 3))
        self.canvas.paste(Image.fromarray(bar).resize((336, 12)), (54, 822))
        label(d, (54, 855), "0", 16, MUTED)
        label(d, (390, 855), f"{cap:.3f} 及以上", 16, MUTED, anchor="rm")
        label(d, (1482, 920), "同镜头共用亮度和误差色阶     /     数值为全段对数均方根误差",
              18, MUTED, anchor="rm")

    def frame(self, i):
        frame = self.canvas.copy()
        d = ImageDraw.Draw(frame)
        for j, x in enumerate(LEFT):
            frame.paste(picture(self.signal[i, j]), (x, 218))
            if j:
                frame.paste(picture(self.heat[i, j-1]), (x, 580))
        cursor = self.points[0][i][0]
        d.line((cursor, 583, cursor, 747), MUTED, 1)
        for j, curve in enumerate(self.points):
            x, y = curve[i]
            d.ellipse((x-4, y-4, x+4, y+4), COLORS[j+1])
        lod = camera(i)[2]
        label(d, (54, 920), f"帧  {i+1:02} / {FRAMES}       LOD  {lod:.2f}       每像素宽  {2**lod:.2f} 纹素",
              19, TEXT)
        d.line((54, 888, 1482, 888), "#304256", 3)
        d.line((54, 888, 54+round(1428*i/(FRAMES-1)), 888), COLORS[3], 3)
        return frame


def main():
    global FONT_DIR
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--fonts", type=Path, default=FONT_DIR)
    parser.add_argument("--stills", action="store_true")
    args = parser.parse_args()
    FONT_DIR = args.fonts
    with (args.folder / "imports.csv").open() as f:
        chosen = {r["material"]: r["selected"] for r in csv.DictReader(f) if r["method"] == "auto"}
    args.out.mkdir(parents=True, exist_ok=True)
    movie = None
    if not args.stills:
        movie = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-n", "-f", "rawvideo",
                                  "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "24", "-i", "-",
                                  "-an", "-c:v", "libx264", "-threads", "4", "-preset", "fast",
                                  "-vf", "scale=1152:720:flags=lanczos", "-profile:v", "baseline",
                                  "-level:v", "3.1", "-crf", "20", "-maxrate", "4M", "-bufsize", "8M",
                                  "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                                  str(args.out / "motion.mp4")], stdin=subprocess.PIPE)
    try:
        for j, (name, _, track) in enumerate(SCENES):
            sheet = Sheet(args.folder, j, chosen[name])
            sheet.frame(82).save(args.out / (name + "-" + track + ".png"))
            if movie:
                for i in range(FRAMES):
                    data = sheet.frame(i).tobytes()
                    movie.stdin.write(data)
                for _ in range(24):
                    movie.stdin.write(data)
    finally:
        if movie:
            movie.stdin.close()
            if movie.wait():
                raise RuntimeError("Video encoding failed")


if __name__ == "__main__":
    main()
