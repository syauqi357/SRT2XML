"""Convert an SRT file to FCP7 XML (one text clip per caption) for Premiere Pro.

Usage:  python srt_to_xml.py subs.srt
        python srt_to_xml.py subs.srt --fps 29.97 --width 1080 --height 1920 --font Arial --size 60
"""
import argparse
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def seconds(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


def read_srt(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    captions = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for i, line in enumerate(lines):
            match = TIME.search(line)
            if match:
                g = match.groups()
                body = "\n".join(lines[i + 1:])
                body = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", body).strip()  # drop <i>, {\an8}
                if body:
                    captions.append((seconds(*g[:4]), seconds(*g[4:]), body))
                break
    return sorted(captions, key=lambda c: c[0])


def rate(fps):
    timebase = round(fps)
    ntsc = "TRUE" if abs(fps - timebase) > 0.001 else "FALSE"
    return f"<rate><timebase>{timebase}</timebase><ntsc>{ntsc}</ntsc></rate>"


def param(pid, name, value):
    return f"<parameter><parameterid>{pid}</parameterid><name>{name}</name><value>{value}</value></parameter>"


def clip(n, start, end, body, a):
    length = end - start
    # &#13; is the line break FCP7 expects inside a text generator
    body = escape(body).replace("\n", "&#13;")
    return f"""<generatoritem id="caption-{n}">
<name>Caption {n}</name><duration>{length}</duration>{rate(a.fps)}
<in>0</in><out>{length}</out><start>{start}</start><end>{end}</end>
<enabled>TRUE</enabled><anamorphic>FALSE</anamorphic><alphatype>black</alphatype>
<effect><name>Text</name><effectid>Text</effectid><effectcategory>Text</effectcategory>
<effecttype>generator</effecttype><mediatype>video</mediatype>
{param("str", "Text", body)}
{param("fontname", "Font", escape(a.font))}
{param("fontsize", "Size", a.size)}
{param("fontstyle", "Style", 1)}
{param("fontalign", "Alignment", 2)}
{param("fontcolor", "Font Color", "<alpha>255</alpha><red>255</red><green>255</green><blue>255</blue>")}
{param("origin", "Origin", f"<horiz>0</horiz><vert>{a.y}</vert>")}
</effect>
<sourcetrack><mediatype>video</mediatype></sourcetrack>
</generatoritem>"""


def build(captions, a):
    clips, previous_end = [], 0
    for i, (t0, t1, body) in enumerate(captions):
        start = max(round(t0 * a.fps), previous_end)
        end = round(t1 * a.fps)
        if i + 1 < len(captions):  # trim overlaps so clips never collide
            end = min(end, round(captions[i + 1][0] * a.fps))
        end = max(end, start + 1)
        previous_end = end
        clips.append(clip(i + 1, start, end, body, a))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
<sequence id="captions">
<name>{escape(Path(a.srt).stem)} captions</name><duration>{previous_end}</duration>{rate(a.fps)}
<media><video>
<format><samplecharacteristics>{rate(a.fps)}
<width>{a.width}</width><height>{a.height}</height>
<anamorphic>FALSE</anamorphic><pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance>
</samplecharacteristics></format>
<track>
{chr(10).join(clips)}
</track>
</video></media>
</sequence>
</xmeml>
"""


def main():
    p = argparse.ArgumentParser(description="SRT to Premiere-compatible FCP7 XML")
    p.add_argument("srt")
    p.add_argument("-o", "--output")
    p.add_argument("--fps", type=float, default=30, help="match your sequence: 23.976, 25, 29.97...")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--font", default="Arial")
    p.add_argument("--size", type=int, default=50)
    p.add_argument("--y", type=float, default=0.35, help="vertical offset from center (positive = lower)")
    a = p.parse_args()
    if abs(a.fps - 23.976) < 0.01 or abs(a.fps - 29.97) < 0.01 or abs(a.fps - 59.94) < 0.01:
        a.fps = round(a.fps) * 1000 / 1001
    captions = read_srt(a.srt)
    if not captions:
        sys.exit("No captions found. Is this a valid SRT file?")
    out = Path(a.output or Path(a.srt).with_suffix(".xml"))
    out.write_text(build(captions, a), encoding="utf-8")
    print(f"Wrote {len(captions)} captions to {out}")


if __name__ == "__main__":
    main()