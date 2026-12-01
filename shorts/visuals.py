"""Draw original animated diagrams with Pillow. No stock or downloaded assets."""

from functools import lru_cache
import math
import textwrap

from PIL import Image, ImageDraw, ImageFont


SIZE = (360, 640)
PALETTES = {
    "Kitchen": ("#301b16", "#ffbb80", "#704638"),
    "Nature": ("#162b23", "#a5eb95", "#416452"),
    "Design": ("#261c35", "#ffaaec", "#59476e"),
    "Movement": ("#142a40", "#8cddff", "#38596d"),
    "Focus": ("#101f2d", "#5cf2bf", "#314958"),
    "Learning": ("#251f3b", "#efaaec", "#51446b"),
    "Planning": ("#13283a", "#70d9ff", "#32536b"),
    "Writing": ("#172f29", "#b8ed82", "#416054"),
    "Organization": ("#322427", "#ffba85", "#684c51"),
    "Photography": ("#262437", "#ffce76", "#555071"),
}


@lru_cache
def font(size):
    return ImageFont.truetype("DejaVuSans-Bold.ttf", size)


def diagram(draw, topic, method, scene, p, accent, muted):
    # Convert the demonstration to a gentle ease-out across each scene.
    action = 1 - (1 - p) ** 3
    if topic == "Focus" and method == 0:
        shifts = (-20 * (1 - action), 83 * action, 83, 83)
        x = 149 + shifts[scene]
        draw.rounded_rectangle((94, 263, 268, 365), 10, fill=muted)
        for y in (286, 303, 320):
            draw.line((109, y, 167, y), fill="#b3c5cf", width=3)
        draw.rounded_rectangle((x, 248, x + 45, 340), 8, fill="#0c1520", outline=accent, width=4)
        draw.ellipse((x + 17, 320, x + 28, 331), fill=accent)
    elif topic == "Photography":
        shift = int((scene - 1) * 38 * action)
        for left in (75, 191):
            draw.rounded_rectangle((left, 252, left + 94, 365), 8, outline=accent, width=3)
            draw.ellipse((left + 47 + shift // 3 - 12, 272, left + 47 + shift // 3 + 12, 296),
                         fill=accent if left == 191 else muted)
            ridge = left + 36 + ((-1 if left == 75 else 1) * shift // 2)
            draw.polygon([(left + 4, 357), (ridge, 309), (left + 82, 357)], fill=muted)
        draw.line((172, 310, 188, 310), fill=accent, width=3)
    elif topic in {"Kitchen", "Nature", "Design", "Movement"}:
        # Draw two competing examples and move only the active object.
        for index, left in enumerate((73, 195)):
            lift = round(18 * action) if index == (scene + method) % 2 else 0
            y = 300 - lift
            draw.rounded_rectangle((left, 258, left + 91, 365), 8, outline=muted, width=3)
            if topic == "Kitchen":
                draw.ellipse((left + 11, y + 25, left + 80, y + 46), fill=muted)
                draw.ellipse((left + 21, y + 4, left + 70, y + 29), fill=accent)
            elif topic == "Nature":
                draw.line((left + 43, 347, left + 58, y - 12), fill=accent, width=3)
                draw.ellipse((left + 24, y - 10, left + 63, y + 13), outline=accent, width=3)
            elif topic == "Design":
                draw.polygon(((left + 14, y + 40), (left + 44, y), (left + 75, y + 40)), fill=accent)
            else:
                x = left + 21 + round(16 * action)
                draw.line((left + 15, 345, left + 76, 345), fill=muted, width=3)
                draw.ellipse((x, y + 12, x + 28, y + 40), outline=accent, width=4)
    else:
        for index in range(3):
            x = 82 + index * 73
            y = 281 - (22 * action if index == min(scene, 2) else 0)
            if topic == "Writing":
                x = 96 + index * 18
                y += index * 20
            if topic == "Organization":
                y += (index % 2) * 16
            draw.rounded_rectangle((x, y, x + 63, y + 78), 7, fill=muted,
                                   outline=accent if index == min(scene, 2) else None, width=3)
            for line in range(2):
                draw.line((x + 11, y + 19 + line * 11, x + 44, y + 19 + line * 11),
                          fill="#e3e8ef", width=3)
            if scene >= 2 and index <= scene - 1:
                draw.line((x + 15, y + 55, x + 22, y + 62, x + 40, y + 45), fill=accent, width=4)


def frame(lesson, scene, progress, position):
    progress = max(0.0, min(1.0, progress))
    position = max(0.0, min(1.0, position))
    background, accent, muted = PALETTES[lesson["topic"]]
    image = Image.new("RGB", SIZE, background)
    draw = ImageDraw.Draw(image)
    topic = lesson["topic"]
    if topic == "Photography":
        for x, y, horizontal, vertical in ((45, 220, 1, 1), (315, 220, -1, 1),
                                           (45, 377, 1, -1), (315, 377, -1, -1)):
            draw.line((x + 14 * horizontal, y, x, y, x, y + 14 * vertical), fill=accent, width=2)
    elif topic in {"Nature", "Movement", "Kitchen"}:
        for radius in (90, 121, 152):
            draw.arc((180 - radius, 296 - radius, 180 + radius, 296 + radius), 195, 340,
                     fill=muted, width=1)
    else:
        for y in range(195, 393, 18):
            for x in range(43, 320, 18):
                draw.point((x, y), fill=muted)
    label = topic.upper()
    badge_width = max(73, round(font(9).getlength(label)) + 20)
    draw.rounded_rectangle((33, 39, 33 + badge_width, 60), 10, fill=accent)
    draw.text((33 + badge_width / 2, 49), label, font=font(9), fill=background, anchor="mm")
    for point in range(4):
        x = 286 + 11 * point
        draw.ellipse((x, 47, x + 5, 52), fill=accent if point == scene else muted)
    # Put the visual demonstration first after the opening question.
    title = lesson["headline"] if scene == 0 else lesson["beats"][scene]
    lines = textwrap.wrap(title, 17 if scene == 0 else 20)
    for index, line in enumerate(lines):
        draw.text((180, 102 + index * 36), line, font=font(30 if scene == 0 else 25),
                  fill="#f6f6ef", anchor="mt")
    diagram(draw, lesson["topic"], lesson["method_index"], scene, progress, accent, muted)
    draw.rounded_rectangle((44, 393, 316, 399), 3, fill=muted)
    filled = round(272 * position)
    if filled:
        bounds = (44, 393, 44 + filled, 399)
        # Pillow 10.2 can invert its inner fill when the corners would overlap.
        if filled < 2 * (3 + 1):
            draw.rectangle(bounds, fill=accent)
        else:
            draw.rounded_rectangle(bounds, 3, fill=accent)
    # The colored wipe covers only the diagram, so captions stay legible.
    if scene and progress < 0.08:
        width = round(284 * (1 - progress / 0.08))
        if width:
            draw.rectangle((38, 226, 38 + width, 380), fill=accent)
    if scene == 0:
        pulse = 2 + 2 * math.sin(progress * math.tau)
        draw.line((115, 215, 245, 215), fill=accent, width=round(pulse) + 1)
    return image.tobytes()
