# -*- coding: utf-8 -*-
"""仮スプライト生成（PIL描画）。

巡ねこ仕様メモ（~/workspace/megurin-cat-kit/spec.md）に合わせた仮絵：
毛は濃い紫 #563f5c 単色、目は黄色 #f3dc59 のジト目、アホ毛2本、
右耳に金リング2つ、しっぽは普通の猫しっぽ。
本番スプライトは Blender レンダーで同じファイル名に差し替える（SPRITES.md 参照）。
"""
import math
import os
from PIL import Image, ImageDraw

W, H = 320, 240
GROUND = 214
FUR = (86, 63, 92)        # #563f5c
FUR_DARK = (64, 47, 70)
FUR_LIGHT = (109, 84, 115)
EYE = (243, 220, 89)      # #f3dc59
GOLD = (217, 164, 65)
NOSE = (196, 120, 130)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sprites")


def tail(draw, base, sway, up=False):
    """しっぽを太い折れ線で描く。swayで先端が左右に揺れる。"""
    x0, y0 = base
    if up:
        pts = [(x0, y0), (x0 - 26, y0 - 26), (x0 - 20 + sway, y0 - 58)]
    else:
        pts = [(x0, y0), (x0 - 34, y0 - 10), (x0 - 44 + sway, y0 - 30)]
    draw.line(pts, fill=FUR, width=13, joint="curve")
    ex, ey = pts[-1]
    draw.ellipse([ex - 7, ey - 7, ex + 7, ey + 7], fill=FUR)


def ear(draw, cx, cy, flip=False, rings=False):
    s = -1 if flip else 1
    draw.polygon([(cx - 13, cy + 6), (cx + 13, cy + 6), (cx + 3 * s, cy - 26)], fill=FUR)
    draw.polygon([(cx - 6, cy + 2), (cx + 7, cy + 2), (cx + 2 * s, cy - 15)], fill=FUR_LIGHT)
    if rings:
        for i in range(2):
            rx = cx + 10 + i * 2
            ry = cy + 2 + i * 5
            draw.ellipse([rx - 4, ry - 5, rx + 4, ry + 5], outline=GOLD, width=2)


def eye_open(draw, cx, cy, happy=False, closed=False):
    if closed:
        draw.arc([cx - 9, cy - 5, cx + 9, cy + 6], start=0, end=180, fill=EYE, width=3)
        return
    if happy:
        draw.arc([cx - 9, cy - 8, cx + 9, cy + 5], start=180, end=360, fill=EYE, width=3)
        return
    # ジト目：上まぶたが平らな半開き
    draw.ellipse([cx - 9, cy - 6, cx + 9, cy + 8], fill=EYE)
    draw.rectangle([cx - 10, cy - 9, cx + 10, cy - 1], fill=FUR)
    draw.ellipse([cx - 2, cy + 0, cx + 3, cy + 6], fill=(30, 25, 35))


def ahoge(draw, cx, cy, sway):
    draw.arc([cx - 12 + sway, cy - 16, cx + 2 + sway, cy + 2], start=200, end=330, fill=FUR_DARK, width=3)
    draw.arc([cx + 0 + sway, cy - 14, cx + 13 + sway, cy + 2], start=200, end=330, fill=FUR_DARK, width=3)


def legs_stand(draw, phase=0, dangling=False):
    """脚4本。phase 0..3 で歩行、dangling=True でぶら下がり。"""
    hip_f = (196, GROUND - 44)
    hip_b = (104, GROUND - 44)
    if dangling:
        for hx, hy in (hip_b, hip_f):
            draw.line([(hx, hy), (hx + 2, hy + 30)], fill=FUR, width=10)
            draw.ellipse([hx - 4, hy + 26, hx + 10, hy + 36], fill=FUR)
        return
    offs = [(10, 0), (-8, -4), (-10, 0), (8, -4)]
    pairs = [(hip_b, offs[phase % 4]), (hip_f, offs[(phase + 2) % 4]),
             (hip_b, offs[(phase + 1) % 4]), (hip_f, offs[(phase + 3) % 4])]
    for (hx, hy), (ox, oy) in pairs:
        draw.line([(hx, hy), (hx + ox, GROUND + oy - 2)], fill=FUR, width=10)
        draw.ellipse([hx + ox - 6, GROUND + oy - 6, hx + ox + 9, GROUND + oy + 2], fill=FUR)


def cat_stand(breath=0, tail_sway=0, blink=False, happy=False, phase=None, dangling=False, tail_up=False):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    by = GROUND - 44 + breath
    tail(d, (92, by - 8), tail_sway, up=tail_up)
    if phase is not None:
        legs_stand(d, phase=phase, dangling=dangling)
    else:
        legs_stand(d, dangling=dangling)
    d.ellipse([88, by - 38, 224, by + 14], fill=FUR)                    # 胴
    hx, hy = 224, by - 26                                               # 頭中心
    ear(d, hx - 16, hy - 22)
    ear(d, hx + 14, hy - 24, rings=True)
    d.ellipse([hx - 30, hy - 28, hx + 30, hy + 28], fill=FUR)            # 頭
    ahoge(d, hx - 2, hy - 30, tail_sway // 3)
    eye_open(d, hx + 14, hy - 2, happy=happy, closed=blink)
    d.polygon([(hx + 28, hy + 4), (hx + 34, hy + 7), (hx + 28, hy + 10)], fill=NOSE)
    for i in range(3):                                                  # ひげ
        yy = hy + 4 + i * 5
        d.line([(hx + 24, yy), (hx + 46, yy - 3 + i * 3)], fill=FUR_LIGHT, width=1)
    return img


def cat_sit(blink=False, tail_sway=0):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    tail(d, (120, GROUND - 16), tail_sway)
    d.line([(128, GROUND - 6), (196, GROUND - 6)], fill=FUR, width=12)  # 前足の前に回る尻尾っぽく
    d.ellipse([104, GROUND - 66, 200, GROUND - 2], fill=FUR)            # 胴（座り）
    d.line([(196, GROUND - 58), (198, GROUND - 4)], fill=FUR, width=11) # 前脚
    d.ellipse([190, GROUND - 8, 208, GROUND], fill=FUR)
    d.ellipse([96, GROUND - 20, 150, GROUND], fill=FUR)                 # 後ろ脚の付け根
    hx, hy = 168, GROUND - 92
    ear(d, hx - 24, hy - 20)
    ear(d, hx + 8, hy - 24, rings=True)
    d.ellipse([hx - 30, hy - 28, hx + 30, hy + 28], fill=FUR)
    ahoge(d, hx - 4, hy - 30, 0)
    eye_open(d, hx + 12, hy - 2, closed=blink)
    d.polygon([(hx + 28, hy + 4), (hx + 34, hy + 7), (hx + 28, hy + 10)], fill=NOSE)
    return img


def cat_sleep(z_up=0):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    tail(d, (88, GROUND - 14), 4)
    d.ellipse([84, GROUND - 34, 216, GROUND - 2], fill=FUR)             # 寝そべり胴
    hx, hy = 216, GROUND - 22
    ear(d, hx - 14, hy - 18)
    ear(d, hx + 12, hy - 20, rings=True)
    d.ellipse([hx - 27, hy - 24, hx + 27, hy + 22], fill=FUR)
    ahoge(d, hx - 2, hy - 26, 0)
    eye_open(d, hx + 12, hy - 2, closed=True)
    d.polygon([(hx + 25, hy + 3), (hx + 31, hy + 6), (hx + 25, hy + 9)], fill=NOSE)
    zx, zy = 250, GROUND - 84 - z_up                                        # Zzz
    for i, s in enumerate((10, 14, 19)):
        x = zx + i * 16
        y = zy - i * 14
        d.line([(x, y), (x + s, y), (x, y + s), (x + s, y + s)], fill=(170, 160, 200), width=3)
    return img


def save(img, name):
    img.save(os.path.join(OUT, name))
    print("wrote", name)


def main():
    os.makedirs(OUT, exist_ok=True)
    for old in os.listdir(OUT):
        if old.endswith(".png"):
            os.remove(os.path.join(OUT, old))
    for i, (br, sw, bl) in enumerate([(0, -6, False), (1, 0, False), (0, 6, False), (1, 0, True)]):
        save(cat_stand(breath=br, tail_sway=sw, blink=bl), f"idle_{i}.png")
    for i in range(4):
        save(cat_stand(phase=i, tail_sway=(-6, 0, 6, 0)[i]), f"walk_{i}.png")
    save(cat_sit(), "sit_0.png")
    save(cat_sit(blink=True), "sit_1.png")
    save(cat_sleep(0), "sleep_0.png")
    save(cat_sleep(6), "sleep_1.png")
    save(cat_stand(happy=True, tail_up=True, breath=0), "happy_0.png")
    save(cat_stand(happy=True, tail_up=True, breath=1), "happy_1.png")
    save(cat_stand(dangling=True, tail_sway=4), "drag_0.png")


if __name__ == "__main__":
    main()
