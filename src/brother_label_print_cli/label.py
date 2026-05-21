import logging
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

logger = logging.getLogger(__name__)


def _contains_korean(text: str) -> bool:
    return any(
        "\u1100" <= char <= "\u11ff" or "\u3130" <= char <= "\u318f" or "\uac00" <= char <= "\ud7af"
        for char in text
    )


def _load_font_candidate(size_px: int, candidates: list[tuple[str, tuple[int, ...]]]):
    for path, indexes in candidates:
        for index in indexes:
            try:
                return ImageFont.truetype(path, size_px, index=index)
            except OSError:
                continue
    return ImageFont.load_default()


def _load_font_with_fc_match(
    size_px: int,
    families: list[str],
    *,
    bold: bool,
):
    style = "Bold" if bold else "Regular"
    for family in families:
        try:
            result = subprocess.run(
                ["fc-match", "-f", "%{file}\n", f"{family}:style={style}"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None

        font_path = result.stdout.strip()
        if not font_path:
            continue

        try:
            return ImageFont.truetype(font_path, size_px)
        except OSError:
            continue

    return None


def _load_korean_font(size_px: int, *, bold: bool):
    explicit_candidates = (
        _korean_bold_font_candidates() if bold else _korean_regular_font_candidates()
    )
    font = _load_font_candidate(size_px, explicit_candidates)
    if getattr(font, "path", None) is not None:
        return font

    matched_font = _load_font_with_fc_match(
        size_px,
        ["Noto Sans CJK KR", "Noto Sans KR", "NanumGothic", "Malgun Gothic"],
        bold=bold,
    )
    if matched_font is not None:
        return matched_font

    logger.warning("한글 폰트를 찾지 못해 기본 폰트를 사용합니다.")
    return font


def _select_text_font(text: str, latin_font, korean_font):
    if _contains_korean(text):
        if not _font_has_visible_glyphs(korean_font, text):
            raise ValueError(
                "한글을 출력할 수 있는 폰트를 찾지 못했습니다. "
                "Noto Sans KR 또는 NanumGothic 계열 폰트를 설치해주세요."
            )
        return korean_font
    return latin_font


def _draw_text(
    base_image: Image.Image,
    position: tuple[int, int],
    text: str,
    font,
    *,
    strengthen: bool = False,
) -> None:
    draw = ImageDraw.Draw(base_image)
    if not strengthen:
        draw.text(position, text, font=font, fill=0)
        return

    mask = Image.new("L", base_image.size, color=0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.text(position, text, font=font, fill=255)
    mask = mask.filter(ImageFilter.MaxFilter(3))
    base_image.paste(0, mask=mask)


def _font_has_visible_glyphs(font, text: str) -> bool:
    if not text.strip():
        return True

    canvas_width = max(getattr(font, "size", 32) * max(len(text), 1) * 2, 128)
    canvas_height = max(getattr(font, "size", 32) * 2, 128)
    image = Image.new("L", (canvas_width, canvas_height), color=0)
    draw = ImageDraw.Draw(image)
    draw.text((8, 8), text, font=font, fill=255)

    non_zero_pixels = sum(image.histogram()[1:])
    visible_chars = sum(1 for char in text if not char.isspace())
    return non_zero_pixels >= max(visible_chars * 200, 400)


def _latin_bold_font_candidates() -> list[tuple[str, tuple[int, ...]]]:
    return [
        ("/System/Library/Fonts/Helvetica.ttc", (1,)),
        ("/System/Library/Fonts/HelveticaNeue.ttc", (1, 0)),
        ("/System/Library/Fonts/ArialHB.ttc", (0,)),
        ("C:/Windows/Fonts/arialbd.ttf", (0,)),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", (0,)),
    ]


def _latin_regular_font_candidates() -> list[tuple[str, tuple[int, ...]]]:
    return [
        ("/System/Library/Fonts/Helvetica.ttc", (0,)),
        ("/System/Library/Fonts/HelveticaNeue.ttc", (0, 1)),
        ("C:/Windows/Fonts/arial.ttf", (0,)),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", (0,)),
    ]


def _korean_bold_font_candidates() -> list[tuple[str, tuple[int, ...]]]:
    return [
        ("/System/Library/Fonts/AppleSDGothicNeo.ttc", (3, 2, 1, 0)),
        ("C:/Windows/Fonts/malgunbd.ttf", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansKR-Bold.otf", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansKR-Regular.otf", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansKR-Bold.otf", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansKR-Regular.otf", (0,)),
        ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", (0,)),
        ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", (0,)),
    ]


def _korean_regular_font_candidates() -> list[tuple[str, tuple[int, ...]]]:
    return [
        ("/System/Library/Fonts/AppleSDGothicNeo.ttc", (0, 1, 2, 3)),
        ("C:/Windows/Fonts/malgun.ttf", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", (0,)),
        ("/usr/share/fonts/opentype/noto/NotoSansKR-Regular.otf", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", (0,)),
        ("/usr/share/fonts/truetype/noto/NotoSansKR-Regular.otf", (0,)),
        ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", (0,)),
    ]


@dataclass(frozen=True)
class CableLabelData:
    text: str

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("text must not be empty")


@dataclass(frozen=True)
class PDULabelData:
    pdu_name: str

    def __post_init__(self) -> None:
        if not self.pdu_name.strip():
            raise ValueError("pdu_name must not be empty")


class CableLabelGenerator:
    """Brother FLe-2511 45mm x 21mm cable flag label renderer."""

    DPI = 360
    PX_PER_MM = DPI / 25.4

    LENGTH_MM = 45
    WIDTH_MM = 21
    HORIZONTAL_PADDING_MM = 5
    VERTICAL_PADDING_MM = 0.8
    DIE_CUT_SAFE_PADDING_MM = 2.8

    def __init__(self, *, bold: bool | None = None, bold_text: bool | None = None):
        self.bold_text = bold_text if bold_text is not None else (True if bold is None else bold)
        self.length_px = round(self.LENGTH_MM * self.PX_PER_MM)
        self.width_px = round(self.WIDTH_MM * self.PX_PER_MM)
        self.half_width_px = self.width_px // 2
        self._load_fonts()

    def _load_fonts(self) -> None:
        latin_candidates = (
            _latin_bold_font_candidates() if self.bold_text else _latin_regular_font_candidates()
        )
        self.font_text = _load_font_candidate(self._mm(2.8), latin_candidates)
        self.font_text_ko = _load_korean_font(self._mm(2.8), bold=self.bold_text)

    def generate(self, data: CableLabelData) -> Image.Image:
        lines = [line.strip() for line in data.text.splitlines() if line.strip()]
        image = Image.new("L", (self.length_px, self.width_px), color=255)

        top_panel = Image.new("L", (self.length_px, self.half_width_px), color=255)
        self._draw_flag_side(top_panel, lines)
        image.paste(top_panel, (0, 0))
        image.paste(top_panel.rotate(180), (0, self.width_px - self.half_width_px))
        return image

    def generate_preview(self, data: CableLabelData) -> bytes:
        image = self.generate(data)
        preview = image.resize((image.width * 2, image.height * 2), Image.Resampling.NEAREST)
        buffer = BytesIO()
        preview.save(buffer, format="PNG")
        buffer.seek(0)
        return buffer.getvalue()

    def save_preview(self, text: str, path: Path) -> Path:
        image = self.generate(CableLabelData(text))
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return path

    def _draw_flag_side(self, panel: Image.Image, lines: list[str]) -> None:
        draw = ImageDraw.Draw(panel)
        safe_left, safe_top, safe_right, safe_bottom = self._get_panel_safe_box(panel)
        safe_width = safe_right - safe_left
        safe_height = safe_bottom - safe_top
        font = self._get_fitted_font(lines, safe_width, safe_height)
        line_gap = self._mm(0.7)
        bboxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
        heights = [bbox[3] - bbox[1] for bbox in bboxes]
        total_height = sum(heights) + (line_gap * max(len(lines) - 1, 0))
        y = safe_top + max(0, (safe_height - total_height) // 2)

        for line, bbox, height in zip(lines, bboxes, heights, strict=True):
            text_width = bbox[2] - bbox[0]
            x = safe_left + max(0, (safe_width - text_width) // 2) - bbox[0]
            _draw_text(
                panel,
                (x, y - bbox[1]),
                line,
                font,
                strengthen=self.bold_text and _contains_korean(line),
            )
            y += height + line_gap

    def _get_panel_safe_box(self, panel: Image.Image) -> tuple[int, int, int, int]:
        horizontal_padding = self._mm(self.HORIZONTAL_PADDING_MM)
        vertical_padding = (
            max(
                self._mm(self.VERTICAL_PADDING_MM),
                self._mm(self.DIE_CUT_SAFE_PADDING_MM),
            )
            + 1
        )
        return (
            horizontal_padding,
            vertical_padding,
            panel.width - horizontal_padding,
            panel.height - vertical_padding,
        )

    def _get_fitted_font(self, lines: list[str], available_width: int, available_height: int):
        combined_text = " ".join(lines)
        for size_px in range(self._mm(2.9), self._mm(1.6) - 1, -1):
            font = self._load_text_font(combined_text, size_px)
            font = _select_text_font(combined_text, font, font)
            text_width, text_height = self._measure_lines(lines, font)
            if text_width <= available_width and text_height <= available_height:
                return font

        fallback = self._load_text_font(combined_text, self._mm(1.6))
        return _select_text_font(combined_text, fallback, fallback)

    def _load_text_font(self, text: str, size_px: int):
        if _contains_korean(text):
            return _load_korean_font(size_px, bold=self.bold_text)
        latin_candidates = (
            _latin_bold_font_candidates() if self.bold_text else _latin_regular_font_candidates()
        )
        return _load_font_candidate(size_px, latin_candidates)

    def _measure_lines(self, lines: list[str], font) -> tuple[int, int]:
        measure = Image.new("L", (1, 1), color=255)
        draw = ImageDraw.Draw(measure)
        widths = []
        heights = []
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            widths.append(bbox[2] - bbox[0])
            heights.append(bbox[3] - bbox[1])
        line_gap = self._mm(0.7)
        return max(widths, default=0), sum(heights) + (line_gap * max(len(lines) - 1, 0))

    def _mm(self, mm: float) -> int:
        return round(mm * self.PX_PER_MM)


class PDULabelGenerator:
    """Generate text labels matching the reference bot's PDU label renderer."""

    DPI = 360
    PT_TO_PX = DPI / 72

    WIDTH_PT_BY_TAPE_MM = {
        12: 34,
        24: 64,
        36: 91,
    }
    FONT_SCALE_BY_TAPE_MM = {
        12: 1.0,
        24: 2.0,
        36: 3.0,
    }
    TEXT_HEIGHT_PT = 29.9
    FONT_SIZE_PT = 23.2
    MIN_FONT_SIZE_PT = 14
    MIN_LENGTH_PT = 60
    MAX_LENGTH_PT = 260
    HORIZONTAL_PADDING_PT = 2
    SAFETY_PADDING_PX = 2

    def __init__(
        self,
        tape_width_mm: int = 12,
        *,
        bold: bool | None = None,
        bold_text: bool = True,
    ):
        if bold is not None:
            bold_text = bold
        self.tape_width_mm = tape_width_mm if tape_width_mm in self.WIDTH_PT_BY_TAPE_MM else 12
        self.bold_text = bold_text
        self.font_scale = self.FONT_SCALE_BY_TAPE_MM[self.tape_width_mm]
        self.width_pt = self.WIDTH_PT_BY_TAPE_MM[self.tape_width_mm]
        self.width_px = int(self.width_pt * self.PT_TO_PX)
        self._load_fonts()

    def _load_fonts(self) -> None:
        font_size_px = int(self.FONT_SIZE_PT * self.font_scale * self.PT_TO_PX)
        latin_candidates = (
            _latin_bold_font_candidates() if self.bold_text else _latin_regular_font_candidates()
        )
        self.font_text = _load_font_candidate(font_size_px, latin_candidates)
        self.font_text_ko = _load_korean_font(font_size_px, bold=self.bold_text)

    def generate(self, data: PDULabelData) -> Image.Image:
        text = data.pdu_name.strip()
        text_font = self._get_fitted_text_font(text)
        length_px = self._get_length_px(text, text_font)
        image = Image.new("L", (length_px, self.width_px), color=255)
        text_image = self._render_text_ink_image(
            text,
            text_font,
            strengthen=self.bold_text and _contains_korean(text),
        )
        text_x = max(0, (length_px - text_image.width) // 2)
        text_y = max(0, (self.width_px - text_image.height) // 2)
        image.paste(text_image, (text_x, text_y))
        return image

    def generate_preview(self, data: PDULabelData) -> bytes:
        image = self.generate(data)
        preview = image.resize((image.width * 2, image.height * 2), Image.Resampling.NEAREST)
        buffer = BytesIO()
        preview.save(buffer, format="PNG")
        buffer.seek(0)
        return buffer.getvalue()

    def _get_fitted_text_font(self, text: str):
        max_length_px = self._pt(self.MAX_LENGTH_PT * self.font_scale)
        horizontal_padding_px = self._pt(self.HORIZONTAL_PADDING_PT * self.font_scale) + int(
            self.SAFETY_PADDING_PX * self.font_scale
        )
        available_width = max_length_px - (horizontal_padding_px * 2)

        base_size_px = int(self.FONT_SIZE_PT * self.font_scale * self.PT_TO_PX)
        min_size_px = int(self.MIN_FONT_SIZE_PT * self.font_scale * self.PT_TO_PX)
        font = _select_text_font(text, self.font_text, self.font_text_ko)
        if self._measure_text_width(text, font) <= available_width:
            return font

        for size_px in range(base_size_px - 1, min_size_px - 1, -1):
            fitted_font = self._load_text_font(text, size_px)
            fitted_font = _select_text_font(text, fitted_font, fitted_font)
            if self._measure_text_width(text, fitted_font) <= available_width:
                return fitted_font

        fallback_font = self._load_text_font(text, min_size_px)
        return _select_text_font(text, fallback_font, fallback_font)

    def _get_length_px(self, text: str, text_font) -> int:
        text_width = self._measure_text_width(text, text_font)
        horizontal_padding_px = self._pt(self.HORIZONTAL_PADDING_PT * self.font_scale) + int(
            self.SAFETY_PADDING_PX * self.font_scale
        )
        length_px = text_width + (horizontal_padding_px * 2)
        min_length_px = self._pt(self.MIN_LENGTH_PT * self.font_scale)
        max_length_px = self._pt(self.MAX_LENGTH_PT * self.font_scale)
        return max(min_length_px, min(length_px, max_length_px))

    def _render_text_ink_image(
        self,
        text: str,
        font,
        *,
        strengthen: bool,
    ) -> Image.Image:
        bbox = self._get_text_bbox(text, font)
        padding = max(getattr(font, "size", 32), 32)
        layer_width = max((bbox[2] - bbox[0]) + (padding * 2), 1)
        layer_height = max((bbox[3] - bbox[1]) + (padding * 2), 1)
        layer = Image.new("L", (layer_width, layer_height), color=255)
        draw_x = padding - bbox[0]
        draw_y = padding - bbox[1]
        _draw_text(layer, (draw_x, draw_y), text, font, strengthen=strengthen)

        pixels = layer.load()
        ink_columns = [
            x for x in range(layer.width) if any(pixels[x, y] < 220 for y in range(layer.height))
        ]
        ink_rows = [
            y for y in range(layer.height) if any(pixels[x, y] < 220 for x in range(layer.width))
        ]
        if not ink_columns or not ink_rows:
            return Image.new("L", (1, 1), color=255)

        ink_left = ink_columns[0]
        ink_top = ink_rows[0]
        ink_right = ink_columns[-1] + 1
        ink_bottom = ink_rows[-1] + 1
        return layer.crop((ink_left, ink_top, ink_right, ink_bottom))

    def _load_text_font(self, text: str, size_px: int):
        if _contains_korean(text):
            return _load_korean_font(size_px, bold=self.bold_text)
        latin_candidates = (
            _latin_bold_font_candidates() if self.bold_text else _latin_regular_font_candidates()
        )
        return _load_font_candidate(size_px, latin_candidates)

    def _measure_text_width(self, text: str, font) -> int:
        measure = Image.new("L", (1, 1), color=255)
        draw = ImageDraw.Draw(measure)
        bbox = draw.textbbox((0, 0), text, font=font)
        return bbox[2] - bbox[0]

    def _get_text_bbox(self, text: str, font) -> tuple[int, int, int, int]:
        measure = Image.new("L", (1, 1), color=255)
        draw = ImageDraw.Draw(measure)
        return draw.textbbox((0, 0), text, font=font)

    def _pt(self, pt: float) -> int:
        return int(pt * self.PT_TO_PX)


class TextLabelGenerator:
    """Compatibility wrapper for the CLI text-label API."""

    def __init__(self, tape_width_mm: int = 12, *, bold: bool = True):
        self._generator = PDULabelGenerator(tape_width_mm=tape_width_mm, bold_text=bold)

    @property
    def tape_width_mm(self) -> int:
        return self._generator.tape_width_mm

    @property
    def height_px(self) -> int:
        return self._generator.width_px

    def generate(self, text: str) -> Image.Image:
        if not text.strip():
            raise ValueError("text must not be empty")
        return self._generator.generate(PDULabelData(text))

    def save_preview(self, text: str, path: Path) -> Path:
        image = self.generate(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return path
