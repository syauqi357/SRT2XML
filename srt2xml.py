"""Double-click, pick a sequence preset, choose SRT files. The XML is saved next to each SRT."""
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from types import SimpleNamespace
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


PRESETS = [  # label, width, height, fps  (add your own here)
    ("Landscape 1920x1080, 30 fps", 1920, 1080, 30),
    ("Landscape 1920x1080, 29.97 fps", 1920, 1080, 30000 / 1001),
    ("Landscape 1920x1080, 25 fps", 1920, 1080, 25),
    ("Landscape 1920x1080, 23.976 fps", 1920, 1080, 24000 / 1001),
    ("Vertical 1080x1920, 30 fps", 1080, 1920, 30),
    ("Vertical 1080x1920, 29.97 fps", 1080, 1920, 30000 / 1001),
]


def convert(width, height, fps):
    files = filedialog.askopenfilenames(title="Choose SRT", filetypes=[("SRT subtitles", "*.srt")])
    results = []
    for name in files:
        try:
            a = SimpleNamespace(srt=name, width=width, height=height, fps=fps,
                                font="Arial", size=50, y=0.35)
            captions = read_srt(name)
            if not captions:
                raise ValueError("no captions found")
            out = Path(name).with_suffix(".xml")
            out.write_text(build(captions, a), encoding="utf-8")
            results.append(f"{out.name}: {len(captions)} captions")
        except Exception as error:
            results.append(f"{Path(name).name}: FAILED ({error})")
    if results:
        messagebox.showinfo("SRT to XML", "\n".join(results))


def main():
    root = tk.Tk()
    root.title("SRT to XML")
    root.resizable(False, False)
    tk.Label(root, text="Pick your sequence:").pack(padx=30, pady=(12, 6))
    for label, width, height, fps in PRESETS:
        tk.Button(root, text=label, width=34,
                  command=lambda w=width, h=height, f=fps: convert(w, h, f)).pack(padx=30, pady=3)
    tk.Label(root, text="Arial Regular, white").pack(pady=(6, 12))
    root.mainloop()


if __name__ == "__main__":
    main()