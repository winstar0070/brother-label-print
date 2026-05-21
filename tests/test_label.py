from PIL import Image

from brother_label_print_cli.label import (
    CableLabelData,
    CableLabelGenerator,
    PDULabelData,
    PDULabelGenerator,
    TextLabelGenerator,
)


def test_text_label_generates_grayscale_image():
    image = TextLabelGenerator(12).generate("PDU-A01")

    assert isinstance(image, Image.Image)
    assert image.mode == "L"
    assert image.height == 170
    assert image.width > 0
    assert image.getbbox() == (0, 0, image.width, image.height)


def test_pdu_label_matches_supported_reference_tape_widths():
    assert PDULabelGenerator(12).generate(PDULabelData("PDU-A01")).height == 170
    assert PDULabelGenerator(24).generate(PDULabelData("PDU-A01")).height == 320
    assert PDULabelGenerator(36).generate(PDULabelData("PDU-A01")).height == 455


def test_korean_text_label_uses_visible_font():
    image = TextLabelGenerator(36).generate("한글 테스트")

    assert image.mode == "L"
    assert min(image.histogram()[:220]) >= 0
    assert sum(image.histogram()[:220]) > 0


def test_empty_text_rejected():
    try:
        TextLabelGenerator(12).generate(" ")
    except ValueError as exc:
        assert "text" in str(exc)
    else:
        raise AssertionError("empty text should fail")


def test_cable_label_generates_fle_dimensions():
    image = CableLabelGenerator().generate(CableLabelData("CORE01 Gi0/1\nPATCH-24"))

    assert isinstance(image, Image.Image)
    assert image.mode == "L"
    assert image.width == 638
    assert image.height == 298


def test_korean_cable_label_has_visible_ink():
    image = CableLabelGenerator().generate(CableLabelData("한글 케이블\nCORE01"))

    assert sum(image.histogram()[:220]) > 0


def test_cable_label_rejects_empty_text():
    try:
        CableLabelData(" ")
    except ValueError as exc:
        assert "text" in str(exc)
    else:
        raise AssertionError("empty cable text should fail")
