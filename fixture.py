"""Generate original dialogue-free video and known highlight windows."""
import argparse
from pathlib import Path

import av
from PIL import Image, ImageDraw

from stage0 import atomic_json


def draw_scene(index, frame):
    colors = ["#d6c5a8", "#351c48", "#718ebb", "#f0b259"]
    image = Image.new("RGB", (320, 180), colors[index])
    draw = ImageDraw.Draw(image)
    if index == 0:
        draw.rectangle((0, 128, 320, 180), fill="#b0a589")
        draw.rectangle((85, 100, 235, 113), fill="#604735")
        for x in (100, 220):
            draw.rectangle((x, 113, x + 6, 157), fill="#604735")
        draw.rectangle((155, 80, 173, 100), fill="#eee7dc")
    elif index == 1:
        x = 24 + frame * 17 % 212
        for y in range(15, 180, 24):
            draw.line((0, y, 320, y - 22), fill="#bd83d6", width=2)
        for position, color in [(x, "#f38545"), (272 - x, "#67cce5")]:
            draw.ellipse((position, 55, position + 25, 80), fill=color)
            draw.line((position + 12, 73, position + 20, 126, position - 10, 154),
                      fill=color, width=12)
            draw.line((position + 13, 89, position + 49, 72), fill=color, width=8)
    elif index == 2:
        draw.ellipse((100, 25, 221, 153), fill="#e4ad9b")
        draw.polygon([(95, 87), (107, 37), (149, 21), (215, 35),
                      (229, 90), (171, 52), (124, 90)], fill="#292242")
        draw.line((130, 91, 155, 97), fill="#292242", width=4)
        draw.line((174, 97, 198, 91), fill="#292242", width=4)
        draw.arc((154, 110, 176, 132), 195, 345, fill="#512e4d", width=3)
        draw.ellipse((141, 101 + frame // 12, 146, 111 + frame // 12), fill="#ddf5ff")
    else:
        draw.ellipse((130, 26, 193, 88), fill="#fff4b6")
        draw.polygon([(0, 163), (81, 59), (145, 131), (231, 43), (320, 132),
                      (320, 180), (0, 180)], fill="#57385b")
        draw.polygon([(0, 170), (116, 109), (175, 146), (320, 109), (320, 180),
                      (0, 180)], fill="#30233f")
    return image


def create(path, width=320, height=180, codec="mpeg4", cycles=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), "w") as output:
        stream = output.add_stream(codec, rate=12)
        stream.width, stream.height, stream.pix_fmt = width, height, "yuv420p"
        for _ in range(cycles):
            for scene in range(4):
                for frame in range(36):
                    rgb = draw_scene(scene, frame).resize((width, height))
                    output.mux(stream.encode(av.VideoFrame.from_image(rgb)))
        output.mux(stream.encode(None))
    labels = ["action", "quiet emotion", "cinematic"]
    atomic_json(path.with_suffix(".annotations.json"), [
        {"start_s": start, "end_s": start + 3, "label": label}
        for cycle in range(cycles)
        for start, label in zip((cycle * 12 + 3, cycle * 12 + 6, cycle * 12 + 9), labels)
    ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=180)
    parser.add_argument("--codec", default="mpeg4")
    parser.add_argument("--cycles", type=int, default=1)
    args = parser.parse_args()
    create(args.output, args.width, args.height, args.codec, args.cycles)
