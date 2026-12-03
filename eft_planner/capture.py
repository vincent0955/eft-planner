"""Get a screenshot without typing a path: from the clipboard or the game's screenshot folder."""

import hashlib
import os
import time
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def default_screens_dir():
    """Escape from Tarkov saves PrtScn screenshots in Documents\\Escape from Tarkov\\Screenshots."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    for docs in (home / "Documents", home / "OneDrive" / "Documents"):
        d = docs / "Escape from Tarkov" / "Screenshots"
        if d.is_dir():
            return d
    return None


def grab_clipboard(save_to):
    """Save the clipboard image (Win+Shift+S, PrtScn, or an image file copied in Explorer)
    to `save_to` and return (path, fingerprint). Returns (None, None) if there's no image."""
    try:
        from PIL import ImageGrab
    except ImportError:
        raise SystemExit("Clipboard support needs Pillow: pip install -r requirements.txt")
    try:
        clip = ImageGrab.grabclipboard()
    except Exception:  # clipboard busy or unsupported on this system
        return None, None
    if clip is None:
        return None, None
    if isinstance(clip, list):  # files copied in Explorer
        files = [Path(f) for f in clip if Path(f).suffix.lower() in IMAGE_EXTS]
        if not files:
            return None, None
        return files[0], f"file:{files[0]}:{files[0].stat().st_mtime}"
    save_to = Path(save_to)
    save_to.parent.mkdir(parents=True, exist_ok=True)
    clip.convert("RGB").save(save_to)
    return save_to, hashlib.sha1(clip.tobytes()).hexdigest()


def newest_image(folder, newer_than=0.0):
    """Newest image file in `folder` modified after `newer_than` (epoch seconds), or None."""
    if not folder or not Path(folder).is_dir():
        return None
    best = None
    for f in Path(folder).iterdir():
        if f.suffix.lower() in IMAGE_EXTS and f.is_file():
            m = f.stat().st_mtime
            if m > newer_than and (best is None or m > best[1]):
                best = (f, m)
    return best[0] if best else None


def watch(on_image, clip_path, screens_dir=None, interval=1.0):
    """Call on_image(path) for every new clipboard image or new file in screens_dir. Ctrl+C stops."""
    _, last_clip = grab_clipboard(clip_path)  # ignore whatever was already on the clipboard
    last_file_time = time.time()
    while True:
        time.sleep(interval)
        path, fp = grab_clipboard(clip_path)
        if path and fp != last_clip:
            last_clip = fp
            on_image(path)
            continue
        f = newest_image(screens_dir, last_file_time)
        if f:
            time.sleep(0.5)  # let the game finish writing the file
            last_file_time = f.stat().st_mtime
            on_image(f)
