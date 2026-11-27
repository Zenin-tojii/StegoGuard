from pathlib import Path
from PIL import Image

BASE_DIR = Path(__file__).resolve().parent

def hide_text(input_name, output_name, secret):
    img = Image.open(BASE_DIR / input_name).convert("RGB")
    data = secret.encode("utf-8") + b"\x00"
    bits = "".join(f"{byte:08b}" for byte in data)
    pixels = list(img.getdata())
    if len(bits) > len(pixels) * 3:
        raise ValueError("Image too small for payload")
    new_pixels = []
    idx = 0
    for r, g, b in pixels:
        vals = [r, g, b]
        for i in range(3):
            if idx < len(bits):
                vals[i] = (vals[i] & ~1) | int(bits[idx])
                idx += 1
        new_pixels.append(tuple(vals))
    out = Image.new("RGB", img.size)
    out.putdata(new_pixels)
    out.save(BASE_DIR / output_name, format="PNG")

if __name__ == "__main__":
    hide_text("clean.png", "test_stego.png", "TEST_PAYLOAD_MARKER_01")
    print("Created test_stego.png in", BASE_DIR)