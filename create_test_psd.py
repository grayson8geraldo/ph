#!/usr/bin/env python3
"""Создание тестового PSD-файла для проверки psd_replacer."""

from PIL import Image, ImageDraw, ImageFont
from psd_tools import PSDImage


def create_test_psd():
    width, height = 800, 600

    # Создать PSD
    psd = PSDImage.new("RGB", (width, height))

    # Фоновый слой
    bg = Image.new("RGBA", (width, height), (240, 240, 255, 255))
    draw = ImageDraw.Draw(bg)
    # Декоративный прямоугольник
    draw.rectangle([50, 50, 750, 550], outline=(100, 100, 200), width=3)
    bg_layer = psd.create_pixel_layer(bg, "Background")
    psd.append(bg_layer)

    # Слой "Photo" — область для изображения
    photo = Image.new("RGBA", (300, 200), (200, 200, 200, 255))
    draw_photo = ImageDraw.Draw(photo)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
    except (OSError, IOError):
        font = ImageFont.load_default()
    draw_photo.text((80, 90), "[PHOTO]", fill=(150, 150, 150), font=font)
    photo_layer = psd.create_pixel_layer(photo, "Photo", top=100, left=100)
    psd.append(photo_layer)

    # Слой "Title" — заголовок (пиксельный слой с текстом)
    title_img = Image.new("RGBA", (400, 50), (0, 0, 0, 0))
    draw_title = ImageDraw.Draw(title_img)
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
    except (OSError, IOError):
        title_font = ImageFont.load_default()
    draw_title.text((0, 5), "Template Title", fill=(30, 30, 30), font=title_font)
    title_layer = psd.create_pixel_layer(title_img, "Title", top=350, left=100)
    psd.append(title_layer)

    # Слой "Subtitle" — подзаголовок
    sub_img = Image.new("RGBA", (400, 30), (0, 0, 0, 0))
    draw_sub = ImageDraw.Draw(sub_img)
    try:
        sub_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    except (OSError, IOError):
        sub_font = ImageFont.load_default()
    draw_sub.text((0, 5), "Some subtitle here", fill=(100, 100, 100), font=sub_font)
    sub_layer = psd.create_pixel_layer(sub_img, "Subtitle", top=410, left=100)
    psd.append(sub_layer)

    # Сохранить
    psd.save("test_template.psd")
    print("Тестовый PSD создан: test_template.psd")
    print(f"Размер: {width}x{height}")
    print("Слои: Background, Photo, Title, Subtitle")

    # Также создать тестовое изображение-замену
    replacement = Image.new("RGB", (400, 300), (70, 130, 180))
    draw_r = ImageDraw.Draw(replacement)
    draw_r.ellipse([50, 50, 350, 250], fill=(255, 200, 50))
    draw_r.text((120, 130), "NEW!", fill=(255, 255, 255), font=title_font)
    replacement.save("test_photo.jpg", quality=90)
    print("Тестовое фото создано: test_photo.jpg")


if __name__ == "__main__":
    create_test_psd()
