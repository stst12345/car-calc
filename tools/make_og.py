#!/usr/bin/env python3
"""og-image.png (1200×630) 생성 — 배포·SNS·검색 썸네일용"""
import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
W, H = 1200, 630

img = Image.new("RGB", (W, H), "#0d2a50")
d = ImageDraw.Draw(img)
for y in range(H):                      # 세로 그라데이션
    t = y / H
    d.line([(0, y), (W, y)], fill=(int(13 + 11 * t), int(42 + 32 * t), int(80 + 50 * t)))
d.ellipse([900, -140, 1380, 340], fill=(30, 92, 158))
d.ellipse([-120, 430, 300, 850], fill=(18, 58, 107))

f_title = ImageFont.truetype(FONT, 80)
f_sub = ImageFont.truetype(FONT, 40)
f_body = ImageFont.truetype(FONT, 29)
f_small = ImageFont.truetype(FONT, 25)

d.text((80, 88), "자동차 세금 계산기", font=f_title, fill="#ffffff", stroke_width=2, stroke_fill="#ffffff")
d.text((80, 200), "취등록세 · 자동차세 연납 · 할부", font=f_sub, fill="#f6c26b", stroke_width=1, stroke_fill="#f6c26b")

y = 292
for ln in ["차량 가격만 넣으면 납부할 세금이 바로 나옵니다",
           "경차 75만원 · 전기차 140만원 · 다자녀 · 연납 5%"]:
    d.text((80, y), ln, font=f_body, fill="#cfe0f5")
    y += 46

x = 80
for t in ["2026년 지방세법 기준", "회원가입 없음", "무료"]:
    tw = d.textlength(t, font=f_small)
    d.rounded_rectangle([x, 432, x + tw + 40, 486], radius=27, fill="#1b5292")
    d.text((x + 20, 445), t, font=f_small, fill="#ffffff")
    x += tw + 56

d.text((80, 534), "car.1yeol.com", font=f_sub, fill="#f6c26b", stroke_width=1, stroke_fill="#f6c26b")
img.save(ROOT / "og-image.png", optimize=True)
print("og-image.png", img.size)
