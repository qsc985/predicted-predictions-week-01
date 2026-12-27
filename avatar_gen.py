"""Draw the Quiet Favorite Harvest avatar: a wheat sheaf at dawn.

Pure stdlib PNG writer (zlib + struct), 256x256. A deep teal field,
a low amber sun, and three wheat stalks whose grains are small
ellipses leaning outward -- the favourite side, gathered quietly.
"""

import math
import struct
import zlib

SIZE = 256
BG = (16, 52, 58)
SUN = (232, 164, 65)
WHEAT = (240, 198, 110)
STEM = (196, 150, 74)


def inside_ellipse(x, y, cx, cy, rx, ry, angle):
    dx, dy = x - cx, y - cy
    ca, sa = math.cos(angle), math.sin(angle)
    u = dx * ca + dy * sa
    v = -dx * sa + dy * ca
    return (u / rx) ** 2 + (v / ry) ** 2 <= 1.0


def pixel(x, y):
    # Dawn sun low behind the sheaf.
    if (x - 128) ** 2 + (y - 168) ** 2 <= 62 ** 2:
        color = SUN
    else:
        color = BG
    # Three stalks fanning from a common base.
    for lean in (-0.42, 0.0, 0.42):
        base_x, base_y = 128, 238
        top_x = 128 + math.sin(lean) * 150
        top_y = 238 - math.cos(lean) * 150
        # Stem: distance from the stalk line.
        vx, vy = top_x - base_x, top_y - base_y
        t = max(0.0, min(1.0, ((x - base_x) * vx + (y - base_y) * vy)
                         / (vx * vx + vy * vy)))
        dist = math.hypot(x - (base_x + t * vx), y - (base_y + t * vy))
        if dist <= 2.2 and t > 0.25:
            color = STEM
        # Grains: paired ellipses up the top half of each stalk.
        for i in range(6):
            gt = 0.55 + i * 0.085
            gx = base_x + gt * vx
            gy = base_y + gt * vy
            for side in (-1, 1):
                if inside_ellipse(x, y, gx + side * 11, gy - 6,
                                  13, 5.5, lean + side * 0.7):
                    color = WHEAT
    return color


def write_png(path):
    rows = []
    for y in range(SIZE):
        row = bytearray([0])
        for x in range(SIZE):
            row += bytes(pixel(x, y))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


if __name__ == "__main__":
    print("avatar.png", write_png("avatar.png"), "bytes")
