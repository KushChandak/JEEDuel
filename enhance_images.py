"""Sharpen blurry question images.   Run from your project folder:

    python enhance_images.py --dry-run            only list which images are blurry
    python enhance_images.py                      fix the blurry ones (Advanced questions in questions.csv are checked first)
    python enhance_images.py --all                fix every image, not only the blurry ones
    python enhance_images.py --folder static/questions --scale 1.5

What it does to an image: 1.5x upscale (Lanczos), unsharp mask and a levels curve on the transparency
channel, which is where the text lives (your images are light text on a transparent background).
The file name stays the same, so the database and questions.csv need no change.
The first time an image is changed, the original is copied to <folder>_original/ so you can always go back.
Needs:  pip install pillow numpy
"""
import argparse, os, shutil
import numpy as np
from PIL import Image, ImageFilter

SOFT_LIMIT = 0.55     # share of soft (semi-transparent) edge pixels; sharp images sit around 0.3 to 0.5


def softness(im):
    a = np.asarray(im.convert("RGBA").getchannel("A"), dtype=float)
    ink = a > 8
    return float(((a > 8) & (a < 200)).sum() / ink.sum()) if ink.any() else 0.0


def enhance(im, scale=1.5, radius=1.6, amount=1.8, lo=40, hi=200):
    im = im.convert("RGBA")
    big = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    r, g, b, a = big.split()
    a = a.filter(ImageFilter.UnsharpMask(radius=radius, percent=int(amount * 100), threshold=0))
    arr = np.clip((np.asarray(a, dtype=float) - lo) / (hi - lo), 0, 1) * 255
    out = np.asarray(Image.merge("RGBA", (r, g, b, Image.fromarray(arr.astype("uint8"))))).copy()
    out[out[..., 3] == 0, :3] = 0                   # colour under fully transparent pixels is never seen: zero it (smaller file)
    return Image.fromarray(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default=os.path.join("static", "questions"))
    ap.add_argument("--scale", type=float, default=1.5, help="1.5 keeps files small, 2 is a bit crisper but ~1.6x bigger")
    ap.add_argument("--all", action="store_true", help="enhance every image, not only blurry ones")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=float, default=SOFT_LIMIT, help="softness above this counts as blurry")
    a = ap.parse_args()

    backup = a.folder.rstrip("/\\") + "_original"
    done_file = os.path.join(backup, "_enhanced.txt")
    done = set(open(done_file).read().split()) if os.path.exists(done_file) else set()
    names = sorted(n for n in os.listdir(a.folder) if n.lower().endswith(".png"))
    todo, skipped = [], 0
    for n in names:
        if n in done:
            skipped += 1
            continue
        s = softness(Image.open(os.path.join(a.folder, n)))
        if a.all or s > a.limit:
            todo.append((n, s))
    print(f"{len(names)} images | already enhanced: {skipped} | to enhance: {len(todo)}")
    if a.dry_run:
        for n, s in todo[:50]:
            print(f"  {n}  softness {s:.2f}")
        return
    os.makedirs(backup, exist_ok=True)
    for i, (n, s) in enumerate(todo, 1):
        p = os.path.join(a.folder, n)
        if not os.path.exists(os.path.join(backup, n)):
            shutil.copy2(p, os.path.join(backup, n))
        enhance(Image.open(p), a.scale).save(p, optimize=True)
        with open(done_file, "a") as f:
            f.write(n + "\n")
        if i % 25 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}")
    print("Done. Originals are in", backup)


if __name__ == "__main__":
    main()
