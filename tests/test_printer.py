from PIL import Image

from brother_label_print_cli.options import CutMode, PrintOptions
from brother_label_print_cli.printer import PTouchPrinter, _snmp_timeout


def test_prepare_image_pads_to_tape_height():
    printer = PTouchPrinter("192.168.1.10", tape_width_mm=24)
    image = Image.new("L", (100, 100), color=255)

    prepared = printer.prepare_image(image)

    assert prepared.size == (100, 320)


def test_prepare_image_applies_fle_offset():
    printer = PTouchPrinter("192.168.1.10", tape_width_mm=21, fle_horizontal_offset_mm=-6.0)
    image = Image.new("L", (638, 298), color=255)
    image.putpixel((300, 10), 0)

    prepared = printer.prepare_image(image)
    offset_px = round(-6.0 * printer.DPI / 25.4)

    assert prepared.getpixel((300 + offset_px, 10)) == 0
    assert prepared.getpixel((300, 10)) == 255


def test_render_contains_tape_width_and_print_command():
    printer = PTouchPrinter("192.168.1.10", tape_width_mm=12)
    image = Image.new("L", (10, 150), color=255)

    data = list(printer._render(image, PrintOptions()))

    assert any(chunk.startswith(b"\x1biz\x8e\x00\x0c") for chunk in data)
    assert data[-1] == b"\x1a"


def test_half_cut_and_mirror_flags():
    printer = PTouchPrinter("192.168.1.10", tape_width_mm=12)
    image = Image.new("L", (10, 150), color=255)

    data = list(printer._render(image, PrintOptions(cut_mode=CutMode.HALF_CUT, mirror=True)))

    assert b"\x1biM\xc0" in data
    assert b"\x1biK\x0c" in data


def test_media_status_uses_snmp_fallback_when_tcp_status_fails(monkeypatch):
    printer = PTouchPrinter("192.168.1.10")
    monkeypatch.setattr(printer, "_request_status_frame", lambda timeout: None)
    monkeypatch.setattr(
        printer,
        "_snmp_get",
        lambda oid, timeout: "Hex-STRING: 80 20 42 30 70 30 04 00 00 00 24 01 00 00",
    )

    status = printer.get_media_status()

    assert status.tape_width_mm == 36
    assert status.media_type == 1


def test_media_status_snmp_media_name_fallback(monkeypatch):
    printer = PTouchPrinter("192.168.1.10")
    monkeypatch.setattr(printer, "_request_status_frame", lambda timeout: None)

    def fake_snmp_get(oid, timeout):
        if oid == printer.SNMP_OID_MEDIA_STATUS_FRAME:
            return None
        return 'SNMPv2-SMI::mib-2.43.8.2.1.12.1.1 = STRING: "36mm(1.41\\")"'

    monkeypatch.setattr(printer, "_snmp_get", fake_snmp_get)

    status = printer.get_media_status()

    assert status.tape_width_mm == 36
    assert status.media_type is None


def test_snmp_timeout_has_one_second_minimum():
    assert _snmp_timeout(0.3) == 1
