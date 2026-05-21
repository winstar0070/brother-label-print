from brother_label_print_cli.cache import CachedPrinter, PrinterCache
from brother_label_print_cli.printer import PrinterMediaStatus
from brother_label_print_cli.tui import (
    _format_default_printer,
    _prompt_bool,
    _prompt_cut_mode,
    _prompt_float,
    build_menu_items,
    build_menu_items_for_printers,
    check_printer_status,
    is_fle_media,
    refresh_default_printer_status,
    supports_text_label,
)


def test_tui_menu_has_expected_first_screen_actions():
    labels = [
        item.label
        for item in build_menu_items(
            has_printers=True,
            text_available=False,
            fle_available=True,
        )
    ]

    assert labels[:2] == [
        "FLe 케이블 플래그 출력",
        "FLe 미리보기 PNG 저장",
    ]
    assert "텍스트 라벨 출력" not in labels
    assert "프린터 상태 확인" in labels
    assert "캐시된 프린터 보기" in labels
    assert labels[-1] == "종료"


def test_tui_menu_without_printer_only_guides_discovery():
    labels = [item.label for item in build_menu_items(has_printers=False)]

    assert labels == ["캐시된 프린터 보기", "설정", "종료"]


def test_tui_menu_hides_fle_actions_when_fle_media_is_not_loaded():
    labels = [
        item.label
        for item in build_menu_items(
            has_printers=True,
            text_available=True,
            fle_available=False,
        )
    ]

    assert "FLe 케이블 플래그 출력" not in labels
    assert "FLe 미리보기 PNG 저장" not in labels
    assert "텍스트 라벨 출력" in labels
    assert "설정" in labels
    assert "캐시된 프린터 보기" in labels
    assert "프린터 상태 확인" in labels


def test_tui_menu_uses_all_cached_printers_for_capabilities():
    labels = [
        item.label
        for item in build_menu_items_for_printers(
            [
                CachedPrinter.create(host="fle", tape_width_mm=21, media_type=0x13),
                CachedPrinter.create(host="text", tape_width_mm=36, media_type=1),
            ]
        )
    ]

    assert "텍스트 라벨 출력" in labels
    assert "FLe 케이블 플래그 출력" in labels


def test_media_helpers_follow_brother_bot_capability_rules():
    fle = CachedPrinter.create(host="printer", tape_width_mm=21, media_type=0x13)
    text = CachedPrinter.create(host="printer", tape_width_mm=36, media_type=1)
    unsupported = CachedPrinter.create(host="printer", tape_width_mm=18, media_type=1)

    assert is_fle_media(fle)
    assert not is_fle_media(text)
    assert not supports_text_label(fle)
    assert supports_text_label(text)
    assert not supports_text_label(unsupported)


def test_refresh_default_printer_status_updates_cached_tape(monkeypatch, tmp_path):
    cache = PrinterCache(tmp_path / "printers.json")
    cache.upsert_many([CachedPrinter.create(host="192.168.192.133")])

    class FakePrinter:
        def __init__(self, host, port, tape_width_mm):
            self.host = host
            self.port = port
            self.tape_width_mm = tape_width_mm

        def get_media_status(self):
            return PrinterMediaStatus(tape_width_mm=36, media_type=1)

    monkeypatch.setattr("brother_label_print_cli.tui.PTouchPrinter", FakePrinter)

    refreshed = refresh_default_printer_status(cache)

    assert refreshed is not None
    assert refreshed.tape_width_mm == 36
    assert cache.first().tape_width_mm == 36


def test_check_printer_status_updates_cache(monkeypatch, tmp_path):
    cache = PrinterCache(tmp_path / "printers.json")
    cache.upsert_many([CachedPrinter.create(host="192.168.192.133")])

    class FakePrinter:
        def __init__(self, host, port, tape_width_mm):
            self.host = host
            self.port = port
            self.tape_width_mm = tape_width_mm

        def check_connection(self):
            return True, "연결 성공"

        def get_media_status(self):
            return PrinterMediaStatus(tape_width_mm=21, media_type=0x13)

    class FakeApp:
        def __init__(self, cache):
            self.cache = cache
            self.messages = []
            self.refreshed = False

        def choose_printer(self):
            return self.cache.first()

        def pause(self, message):
            self.messages.append(message)

        def refresh_menu_items(self):
            self.refreshed = True

    monkeypatch.setattr("brother_label_print_cli.tui.PTouchPrinter", FakePrinter)
    app = FakeApp(cache)

    check_printer_status(app)

    assert cache.first().tape_width_mm == 21
    assert cache.first().media_type == 0x13
    assert app.refreshed
    assert "테이프 폭: 21mm" in app.messages[-1]


def test_format_default_printer_summary():
    printer = CachedPrinter.create(host="192.168.192.133", tape_width_mm=36)

    assert _format_default_printer(printer) == "기본 프린터: 192.168.192.133:9100 (36mm)"
    assert _format_default_printer(None) == "기본 프린터: 없음"


class PromptApp:
    def __init__(self, value):
        self.value = value

    def prompt(self, title, default=""):
        return self.value or default


def test_tui_option_prompts_match_cli_defaults():
    assert _prompt_bool(PromptApp(""), "굵게 출력할까요? (Y/n)", True)
    assert not _prompt_bool(PromptApp("n"), "굵게 출력할까요? (Y/n)", True)
    assert _prompt_float(PromptApp("-4.5"), "FLe 가로 보정(mm)", -6.0) == -4.5
    assert _prompt_float(PromptApp("bad"), "FLe 가로 보정(mm)", -6.0) == -6.0
    assert _prompt_cut_mode(PromptApp("half_cut")).value == "half_cut"
    assert _prompt_cut_mode(PromptApp("bad")).value == "auto_cut"
