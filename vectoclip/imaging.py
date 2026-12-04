"""Bounded display conversion for analysis and thumbnails, separate from export."""
import numpy as np
from PIL import Image
from av.video.reformatter import Colorspace, ColorRange


PQ = 16
HLG = 18
BT2020_TO_709 = np.array([[1.66049, -.58764, -.07285], [-.12455, 1.13290, -.00835],
                          [-.01815, -.10058, 1.11873]], dtype=np.float32)


def analysis_frame(frame, edge, scaler):
    ratio = min(1, edge / max(frame.width, frame.height))
    size = {"width": max(1, round(frame.width * ratio)), "height": max(1, round(frame.height * ratio))}
    if frame.color_trc in (PQ, HLG):
        rgb = scaler.reformat(frame, **size, format="rgb48le", src_colorspace=Colorspace.BT2020,
                              dst_color_range=ColorRange.JPEG).to_ndarray().astype(np.float32) / 65535
        if frame.color_trc == PQ:
            power = np.power(rgb, 1 / 78.84375)
            rgb = np.power(np.maximum(power - .8359375, 0) / (18.8515625 - 18.6875 * power),
                           1 / .1593017578) * (10000 / 203)
        else:
            rgb = np.where(rgb <= .5, rgb * rgb / 3,
                           (np.exp((rgb - .55991073) / .17883277) + .28466892) / 12)
            rgb *= 1000 / 203
        rgb = np.maximum(0, rgb @ BT2020_TO_709.T) if frame.color_primaries == 9 else rgb
        rgb /= 1 + np.max(rgb, axis=2, keepdims=True)
        rgb = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * np.power(rgb, 1 / 2.4) - .055)
        image = Image.fromarray(np.rint(np.clip(rgb, 0, 1) * 255).astype(np.uint8))
    else:
        image = Image.fromarray(scaler.reformat(frame, **size, format="rgb24").to_ndarray())
    turns = frame.rotation % 360
    if turns in (90, 180, 270):
        image = image.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180,
                                 270: Image.Transpose.ROTATE_270}[turns])
    elif turns:
        raise ValueError("This analysis supports display rotation in right-angle increments")
    return image
