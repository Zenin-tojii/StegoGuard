import ctypes
import time
from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
WATCH_DIR = BASE_DIR / "watch"
OUT_DIR = BASE_DIR / "sanitized_out"

def notify_user(title, message):
    try:
        from winotify import Notification
        toast = Notification(app_id="StegoGuard", title=title, msg=message)
        toast.show()
    except Exception:
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x30)

def scan_lsb_text(img_path):
    img = Image.open(img_path).convert("RGB")
    bits = []
    for r, g, b in img.getdata():
        bits.append(str(r & 1))
        bits.append(str(g & 1))
        bits.append(str(b & 1))
        if len(bits) >= 8192:
            break
    raw = "".join(bits)
    chars = bytearray()
    found_null = False
    for i in range(0, len(raw) - 7, 8):
        byte = int(raw[i:i+8], 2)
        if byte == 0:
            found_null = True
            break
        chars.append(byte)
    text = chars.decode("utf-8", errors="ignore")
    printable = "".join(ch for ch in text if ch.isprintable() and ord(ch) < 127)
    suspicious = found_null and len(printable) >= 4
    return suspicious, printable

def sterilize_file(src_path, dst_path):
    img = Image.open(src_path).convert("RGB")
    cleaned = [(r & ~1, g & ~1, b & ~1) for r, g, b in img.getdata()]
    out = Image.new("RGB", img.size)
    out.putdata(cleaned)
    out.save(dst_path, format="PNG")

def process_image(src_path):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    detected, snippet = scan_lsb_text(src_path)
    out_path = OUT_DIR / f"clean_{src_path.name}"
    sterilize_file(src_path, out_path)
    still_detected, _ = scan_lsb_text(out_path)
    if detected:
        msg = f"Payload stripped from {src_path.name} -> {out_path.name} (Marker: {snippet[:30]})"
        print("ALERT:", msg)
        notify_user("StegnoGuard: Payload Sterilized", msg)
    else:
        print(f"CLEAN: {src_path.name} -> {out_path.name} (Payload detected: {detected})")
    print("Post-sterilization detected:", still_detected)

def watch_folder(poll_sec=1.5):
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seen = set()
    print(f"Watching {WATCH_DIR} for incoming PNG files...")
    while True:
        for file_path in WATCH_DIR.glob("*.png"):
            key = (file_path.name, file_path.stat().st_mtime_ns)
            if key not in seen:
                seen.add(key)
                time.sleep(0.4)
                try:
                    process_image(file_path)
                except Exception as e:
                    print("Error processing:", file_path.name, e)
        time.sleep(poll_sec)

if __name__ == "__main__":
    watch_folder()