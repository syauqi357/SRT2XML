"""Double-click, pick a sequence preset, choose SRT files. The XML is saved next to each SRT."""
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from types import SimpleNamespace
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

FONT = "arial.ttf"  # Arial Regular
SIZE = 0.042        # text size, relative to the short side (0.042 = 45 px on 1080p)
STROKE = 0.08       # stroke thickness, relative to text size
BOTTOM = 0.90       # where the text ends (0 = top, 1 = bottom)

TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")


def seconds(hours, minutes, secs, millis):
    return int(hours) * 3600 + int(minutes) * 60 + int(secs) + int(millis.ljust(3, "0")[:3]) / 1000


def read_srt(path):
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    captions = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for index, line in enumerate(lines):
            match = TIME.search(line)
            if match:
                parts = match.groups()
                body = "\n".join(lines[index + 1:])
                body = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", body).strip()  # drop <i>, {\an8}
                if body:
                    captions.append((seconds(*parts[:4]), seconds(*parts[4:]), body))
                break
    return sorted(captions, key=lambda caption: caption[0])


def rate(fps):
    timebase = round(fps)
    ntsc = "TRUE" if abs(fps - timebase) > 0.001 else "FALSE"
    return f"<rate><timebase>{timebase}</timebase><ntsc>{ntsc}</ntsc></rate>"


def render(body, settings, target):
    """Draw one caption as a full-frame transparent PNG with a black stroke."""
    short = min(settings.width, settings.height)
    size = round(short * SIZE)
    stroke = max(1, round(size * STROKE))
    font = ImageFont.truetype(FONT, size)
    image = Image.new("RGBA", (settings.width, settings.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    lines = []
    for paragraph in body.split("\n"):  # wrap lines that are too wide
        line = ""
        for word in paragraph.split():
            trial = f"{line} {word}".strip()
            if line and draw.textlength(trial, font=font) > settings.width * 0.85:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    draw.multiline_text((settings.width / 2, settings.height * BOTTOM), "\n".join(lines), font=font,
                        fill="white", stroke_width=stroke, stroke_fill="black",
                        anchor="md", align="center", spacing=size * 0.2)
    image.save(target)


def clip(number, start, end, png, settings):
    length = end - start
    url = png.resolve().as_uri().replace("file:///", "file://localhost/")
    return f"""<clipitem id="caption-{number}">
<name>{escape(png.name)}</name><duration>{length}</duration>{rate(settings.fps)}
<in>0</in><out>{length}</out><start>{start}</start><end>{end}</end>
<stillframe>TRUE</stillframe><alphatype>straight</alphatype>
<file id="file-{number}"><name>{escape(png.name)}</name><pathurl>{escape(url)}</pathurl>
{rate(settings.fps)}<duration>{length}</duration>
<media><video><samplecharacteristics><width>{settings.width}</width><height>{settings.height}</height>
</samplecharacteristics></video></media></file>
</clipitem>"""


def build(captions, settings):
    folder = Path(settings.srt).with_name(Path(settings.srt).stem + "_captions")
    folder.mkdir(exist_ok=True)
    clips, previous_end = [], 0
    for index, (start_time, end_time, body) in enumerate(captions):
        start = max(round(start_time * settings.fps), previous_end)
        end = round(end_time * settings.fps)
        if index + 1 < len(captions):  # trim overlaps so clips never collide
            end = min(end, round(captions[index + 1][0] * settings.fps))
        end = max(end, start + 1)
        previous_end = end
        png = folder / f"caption_{index + 1:04}.png"
        render(body, settings, png)
        clips.append(clip(index + 1, start, end, png, settings))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
<sequence id="captions">
<name>{escape(Path(settings.srt).stem)} captions</name><duration>{previous_end}</duration>{rate(settings.fps)}
<media><video>
<format><samplecharacteristics>{rate(settings.fps)}
<width>{settings.width}</width><height>{settings.height}</height>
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
            settings = SimpleNamespace(srt=name, width=width, height=height, fps=fps)
            captions = read_srt(name)
            if not captions:
                raise ValueError("no captions found")
            out = Path(name).with_suffix(".xml")
            out.write_text(build(captions, settings), encoding="utf-8")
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
                  command=lambda wide=width, tall=height, rate_fps=fps: convert(wide, tall, rate_fps)).pack(padx=30, pady=3)
    tk.Label(root, text="Arial Regular, white, black stroke").pack(pady=(6, 12))
    root.mainloop()


if __name__ == "__main__":
    main()