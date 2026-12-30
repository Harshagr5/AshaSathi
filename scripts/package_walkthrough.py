"""Export only the public simulation and the fictional voice clips it uses."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "frontend/dist"
CLIPS = ("madhuri-concern", "madhuri-reply-1", "hi-confirm", "gu-confirm",
         "hema-schedule", "hema-reply-1", "hema-report", "hema-reply-2",
         "rekha-schedule", "rekha-reply-1", "rekha-report", "rekha-reply-2")


def package(dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest, "w", compression=ZIP_DEFLATED) as archive:
        archive.write(SITE / "demo.html", "index.html")
        for name in ["assets/mark.svg", *(f"assets/showcase-audio-v2/{c}.wav" for c in CLIPS)]:
            archive.write(SITE / name, name)


if __name__ == "__main__":
    package(ROOT / "work/AshaSathi-walkthrough.zip")
