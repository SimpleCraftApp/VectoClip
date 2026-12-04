"""Generate original media compatibility fixtures. Generated media stays local."""
import argparse
from pathlib import Path
import shutil

from vectoclip.media_backend import Backend


def generate(backend, root, *, small=False):
    root.mkdir(parents=True, exist_ok=True)

    def write(name, args):
        path = root / name
        if not path.exists():
            backend.command([*args, "-n", path], progress=lambda _: None)
        return path

    low = "320x180" if small else "1280x720"
    basic = ["-f", "lavfi", "-i", f"testsrc2=s={low}:r=30:d=8"]
    aac = ["-c:a", "aac", "-b:a", "96k"]
    h264 = ["-c:v", "libx264", "-preset", "fast", "-g", "30", "-sc_threshold", "0", "-threads", "4"]
    sdr = ["-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-color_range", "tv"]
    audio = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=8",
             "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=8"]
    source = write("h264-tracks.mp4", [*basic, *audio, "-map", "0:v", "-map", "1:a", "-map", "2:a",
                                      *h264, *sdr, *aac, "-metadata:s:a:0", "language=eng",
                                      "-metadata:s:a:1", "language=hin"])
    subs = root / "sample.srt"
    if not subs.exists():
        subs.write_text("1\n00:00:01,000 --> 00:00:03,800\nOriginal fixture cue\n", encoding="utf-8")
    write("h264-subtitle.mkv", ["-i", source, "-i", subs, "-map", "0", "-map", "1:s", "-c", "copy"])
    write("rotated.mov", ["-display_rotation", "90", "-i", source, "-map", "0:v:0", "-c", "copy"])
    write("anamorphic.mkv", [*basic, "-vf", "setsar=4/3,setparams=range=full", *h264, *sdr[:-2],
                             "-color_range", "pc"])
    write("two-video.mkv", ["-i", source, "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=4",
                           "-map", "0:v:0", "-map", "1:v:0", "-map", "0:a:0", *h264, *sdr, *aac])
    write("vfr.mkv", [*basic, "-vf", "select='not(mod(n,3))+not(mod(n,7))'",
                      "-fps_mode", "vfr", *h264, *sdr])
    write("offset.ts", ["-i", source, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", "-output_ts_offset", "15"])
    write("mpeg4.avi", [*basic, "-an", "-c:v", "mpeg4", "-q:v", "5"])
    write("sync.mp4", ["-f", "lavfi", "-i",
                       "color=c=black:s=320x180:r=30:d=4,drawbox=color=white:t=fill:enable='between(t,1,1.1)'",
                       "-f", "lavfi", "-i",
                       "aevalsrc='if(between(t,1,1.1),0.6*sin(2*PI*440*t),0)':s=48000:d=4",
                       *h264, *sdr, *aac])
    for name, encoder in (("vp8.webm", "libvpx"), ("vp9.webm", "libvpx-vp9"), ("av1.webm", "libaom-av1")):
        write(name, [*basic, "-an", "-t", "3", "-c:v", encoder,
                     "-deadline", "realtime", "-cpu-used", "8" if encoder != "libvpx" else "5"]
              if encoder != "libaom-av1" else [*basic, "-an", "-t", "3", "-c:v", encoder,
                                               "-usage", "realtime", "-cpu-used", "8"])
    hd = "320x180" if small else "1920x1080"
    mastering = ("master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)"
                 "L(10000000,50):max-cll=1000,400")
    for name, transfer, metadata in (("hdr10.mkv", "smpte2084", ":" + mastering),
                                      ("hlg.mkv", "arib-std-b67", "")):
        write(name, ["-f", "lavfi", "-i", f"testsrc2=s={hd}:r=24:d=4", "-pix_fmt", "yuv420p10le",
                     "-vf", f"setparams=color_primaries=bt2020:color_trc={transfer}:colorspace=bt2020nc:range=limited",
                     "-c:v", "libx265", "-preset", "fast", "-x265-params",
                     f"pools=4:log-level=error:colorprim=bt2020:transfer={transfer}:colormatrix=bt2020nc" + metadata,
                     "-color_primaries", "bt2020", "-colorspace", "bt2020nc", "-color_range", "tv",
                     "-color_trc", transfer])
    if not small:
        for name, size, rate, length in (("1440p.mp4", "2560x1440", 60, 4),
                                         ("4k60.mp4", "3840x2160", 60, 14),
                                         ("5k.mp4", "5120x2880", 24, 1)):
            write(name, ["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={length}",
                         *h264, *sdr, "-crf", "16"])
    damaged = root / "truncated.ts"
    if not damaged.exists():
        original = root / "offset.ts"
        with original.open("rb") as stream, damaged.open("xb") as output:
            output.write(stream.read(original.stat().st_size * 2 // 3 + 53))
    unusable = root / "broken.mp4"
    if not unusable.exists():
        unusable.write_bytes(b"Original invalid media sample\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", default=shutil.which("ffmpeg"))
    parser.add_argument("--ffprobe", default=shutil.which("ffprobe"))
    parser.add_argument("--small", action="store_true")
    args = parser.parse_args()
    backend = Backend.load({"ffmpeg": args.ffmpeg, "ffprobe": args.ffprobe,
                           "temporary": args.output.parent / "temporary"})
    generate(backend, args.output, small=args.small)


if __name__ == "__main__":
    main()
