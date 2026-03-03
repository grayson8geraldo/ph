#!/usr/bin/env python3
"""
PSD Template Replacer — заменяет текст и изображения в PSD-шаблоне.

Использование:
  # Показать все слои шаблона:
  python psd_replacer.py template.psd --list-layers

  # Заменить текст и изображения:
  python psd_replacer.py template.psd -o result.jpg \
      --text "Title=Привет мир" \
      --text "Subtitle=Описание" \
      --image "Photo=photo.jpg"

  # С настройкой качества JPEG:
  python psd_replacer.py template.psd -o result.jpg --quality 95 \
      --text "Name=Иван Иванов"
"""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from psd_tools import PSDImage


def list_layers(psd: PSDImage, indent: int = 0) -> None:
    """Вывести дерево слоёв PSD-файла."""
    for layer in psd:
        prefix = "  " * indent
        kind = layer.kind
        info = f"{prefix}[{kind}] \"{layer.name}\""

        if kind == "type":
            text_preview = layer.text[:50].replace("\r", "\\r")
            info += f"  text=\"{text_preview}\""
            info += f"  pos=({layer.left},{layer.top}) size=({layer.width}x{layer.height})"
        elif kind in ("pixel", "smartobject"):
            info += f"  pos=({layer.left},{layer.top}) size=({layer.width}x{layer.height})"
        elif kind == "group":
            info += " {"

        visible = "visible" if layer.is_visible() else "hidden"
        info += f"  [{visible}]"
        print(info)

        if layer.is_group():
            list_layers(layer, indent + 1)
            print(f"{'  ' * indent}}}")


def get_text_style(layer) -> dict:
    """Извлечь стиль текста из TypeLayer (размер шрифта, цвет)."""
    style = {
        "font_size": 24.0,
        "color": (0, 0, 0),
        "font_name": None,
    }

    try:
        engine_dict = layer.engine_dict
        style_sheet = engine_dict.get("StyleRun", {}).get("RunArray", [{}])
        if style_sheet:
            sheet = style_sheet[0].get("StyleSheet", {}).get("StyleSheetData", {})
            if "FontSize" in sheet:
                style["font_size"] = float(sheet["FontSize"])
            if "FillColor" in sheet:
                fill = sheet["FillColor"].get("Values", [1.0, 0.0, 0.0, 0.0])
                # Values: [alpha, r, g, b] in 0.0-1.0
                if len(fill) >= 4:
                    style["color"] = (
                        int(fill[1] * 255),
                        int(fill[2] * 255),
                        int(fill[3] * 255),
                    )

        resource_dict = layer.resource_dict
        font_set = resource_dict.get("FontSet", [])
        if font_set:
            style["font_name"] = font_set[0].get("Name", None)
    except Exception:
        pass

    # Учитываем трансформацию масштаба
    try:
        transform = layer.transform
        # transform = (xx, xy, yx, yy, tx, ty)
        scale_y = abs(transform[3]) if transform[3] != 0 else 1.0
        style["font_size"] *= scale_y
    except Exception:
        pass

    return style


def find_font(font_name: str | None, font_size: float) -> ImageFont.FreeTypeFont:
    """Найти подходящий шрифт для рендеринга."""
    size = max(1, int(font_size))

    # Попробовать системные шрифты
    font_candidates = []
    if font_name:
        font_candidates.append(font_name)
        # Распространённые вариации имени
        font_candidates.append(font_name.replace("-", " "))
        font_candidates.append(font_name.split("-")[0])

    # Дополнительные шрифты-фолбэки
    font_candidates.extend([
        "DejaVuSans",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "arial.ttf",
        "Arial",
    ])

    for candidate in font_candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, IOError):
            continue

    # Крайний случай — встроенный шрифт
    return ImageFont.load_default()


def render_text_on_image(
    image: Image.Image,
    text: str,
    bbox: tuple[int, int, int, int],
    style: dict,
) -> None:
    """Отрисовать текст поверх изображения в заданной области."""
    draw = ImageDraw.Draw(image)
    font = find_font(style.get("font_name"), style.get("font_size", 24))
    color = style.get("color", (0, 0, 0))

    left, top, right, bottom = bbox
    area_width = right - left
    area_height = bottom - top

    if area_width <= 0 or area_height <= 0:
        return

    # Вычислить размер текста и подогнать шрифт если не влезает
    text_bbox = draw.textbbox((0, 0), text, font=font)
    text_w = text_bbox[2] - text_bbox[0]
    text_h = text_bbox[3] - text_bbox[1]

    # Уменьшаем шрифт, если текст не помещается по ширине
    current_size = style.get("font_size", 24)
    while text_w > area_width and current_size > 8:
        current_size *= 0.9
        font = find_font(style.get("font_name"), current_size)
        text_bbox = draw.textbbox((0, 0), text, font=font)
        text_w = text_bbox[2] - text_bbox[0]
        text_h = text_bbox[3] - text_bbox[1]

    # Центрируем текст вертикально в области, горизонтально — по левому краю
    x = left
    y = top + (area_height - text_h) // 2

    draw.text((x, y), text, fill=color, font=font)


def replace_image_on_canvas(
    canvas: Image.Image,
    replacement_path: str,
    bbox: tuple[int, int, int, int],
) -> None:
    """Вставить изображение-замену в область слоя."""
    left, top, right, bottom = bbox
    area_width = right - left
    area_height = bottom - top

    if area_width <= 0 or area_height <= 0:
        return

    replacement = Image.open(replacement_path).convert("RGBA")

    # Масштабируем с сохранением пропорций (cover)
    ratio_w = area_width / replacement.width
    ratio_h = area_height / replacement.height
    ratio = max(ratio_w, ratio_h)
    new_w = int(replacement.width * ratio)
    new_h = int(replacement.height * ratio)
    replacement = replacement.resize((new_w, new_h), Image.LANCZOS)

    # Обрезаем по центру до нужного размера
    crop_x = (new_w - area_width) // 2
    crop_y = (new_h - area_height) // 2
    replacement = replacement.crop((crop_x, crop_y, crop_x + area_width, crop_y + area_height))

    canvas.paste(replacement, (left, top), replacement)


def process_psd(
    psd_path: str,
    output_path: str,
    text_replacements: dict[str, str],
    image_replacements: dict[str, str],
    quality: int = 90,
) -> None:
    """Обработать PSD-шаблон с заменами и сохранить результат."""
    psd = PSDImage.open(psd_path)

    # Собрать слои, которые нужно заменить
    layers_to_replace = set()
    layer_map: dict[str, object] = {}

    for layer in psd.descendants():
        layer_map[layer.name] = layer
        if layer.name in text_replacements or layer.name in image_replacements:
            layers_to_replace.add(layer.layer_id)

    # Проверить, что все запрошенные слои найдены
    for name in text_replacements:
        if name not in layer_map:
            print(f"Предупреждение: текстовый слой \"{name}\" не найден в PSD", file=sys.stderr)

    for name in image_replacements:
        if name not in layer_map:
            print(f"Предупреждение: слой-изображение \"{name}\" не найден в PSD", file=sys.stderr)

    # Композит без заменяемых слоёв
    def layer_filter(layer):
        if not layer.is_visible():
            return False
        if layer.layer_id in layers_to_replace:
            return False
        return True

    canvas = psd.composite(layer_filter=layer_filter, ignore_preview=True)
    canvas = canvas.convert("RGBA")

    # Наложить замены текста
    for name, new_text in text_replacements.items():
        if name not in layer_map:
            continue
        layer = layer_map[name]
        bbox = (layer.left, layer.top, layer.right, layer.bottom)
        style = get_text_style(layer) if layer.kind == "type" else {"font_size": 24, "color": (0, 0, 0)}
        render_text_on_image(canvas, new_text, bbox, style)
        print(f"Текст заменён: \"{name}\" → \"{new_text}\"")

    # Наложить замены изображений
    for name, img_path in image_replacements.items():
        if name not in layer_map:
            continue
        if not Path(img_path).is_file():
            print(f"Ошибка: файл \"{img_path}\" не найден", file=sys.stderr)
            continue
        layer = layer_map[name]
        bbox = (layer.left, layer.top, layer.right, layer.bottom)
        replace_image_on_canvas(canvas, img_path, bbox)
        print(f"Изображение заменено: \"{name}\" → \"{img_path}\"")

    # Сохранить результат
    output = Path(output_path)
    fmt = output.suffix.lower()

    if fmt in (".jpg", ".jpeg"):
        rgb = Image.new("RGB", canvas.size, (255, 255, 255))
        rgb.paste(canvas, mask=canvas.split()[3] if canvas.mode == "RGBA" else None)
        rgb.save(output, "JPEG", quality=quality)
    elif fmt == ".png":
        canvas.save(output, "PNG")
    elif fmt == ".pdf":
        rgb = Image.new("RGB", canvas.size, (255, 255, 255))
        rgb.paste(canvas, mask=canvas.split()[3] if canvas.mode == "RGBA" else None)
        rgb.save(output, "PDF", quality=quality)
    else:
        canvas.save(output)

    print(f"Результат сохранён: {output} ({canvas.width}x{canvas.height})")


def parse_kv(value: str) -> tuple[str, str]:
    """Разобрать строку 'key=value'."""
    if "=" not in value:
        raise argparse.ArgumentTypeError(
            f"Неверный формат: \"{value}\". Ожидается \"ИмяСлоя=Значение\""
        )
    key, val = value.split("=", 1)
    return key.strip(), val.strip()


def main():
    parser = argparse.ArgumentParser(
        description="PSD Template Replacer — замена текста и изображений в PSD-шаблоне",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  %(prog)s template.psd --list-layers
  %(prog)s template.psd -o result.jpg --text "Title=Hello" --image "Photo=photo.jpg"
  %(prog)s template.psd -o result.jpg -q 95 --text "Name=Иван"
        """,
    )

    parser.add_argument("psd", help="Путь к PSD-шаблону")
    parser.add_argument("-o", "--output", help="Путь к выходному файлу (jpg/png/pdf)")
    parser.add_argument(
        "-t", "--text",
        action="append",
        default=[],
        metavar="LAYER=VALUE",
        help="Замена текста: \"ИмяСлоя=Новый текст\" (можно указать несколько раз)",
    )
    parser.add_argument(
        "-i", "--image",
        action="append",
        default=[],
        metavar="LAYER=FILE",
        help="Замена изображения: \"ИмяСлоя=путь/к/файлу.jpg\" (можно указать несколько раз)",
    )
    parser.add_argument(
        "-q", "--quality",
        type=int,
        default=90,
        help="Качество JPEG (1-100, по умолчанию 90)",
    )
    parser.add_argument(
        "-l", "--list-layers",
        action="store_true",
        help="Показать все слои PSD и выйти",
    )

    args = parser.parse_args()

    psd_path = Path(args.psd)
    if not psd_path.is_file():
        print(f"Ошибка: файл \"{psd_path}\" не найден", file=sys.stderr)
        sys.exit(1)

    psd = PSDImage.open(str(psd_path))

    if args.list_layers:
        print(f"Слои в \"{psd_path.name}\" ({psd.width}x{psd.height}):\n")
        list_layers(psd)
        return

    if not args.output:
        parser.error("Укажите выходной файл через -o/--output")

    text_replacements = {}
    for item in args.text:
        key, val = parse_kv(item)
        text_replacements[key] = val

    image_replacements = {}
    for item in args.image:
        key, val = parse_kv(item)
        image_replacements[key] = val

    if not text_replacements and not image_replacements:
        parser.error("Укажите хотя бы одну замену через --text или --image")

    process_psd(
        psd_path=str(psd_path),
        output_path=args.output,
        text_replacements=text_replacements,
        image_replacements=image_replacements,
        quality=args.quality,
    )


if __name__ == "__main__":
    main()
