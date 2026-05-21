import curses
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from brother_label_print_cli.cache import CachedPrinter, PrinterCache
from brother_label_print_cli.discovery import discover_default_networks, discover_printers
from brother_label_print_cli.label import CableLabelData, CableLabelGenerator, TextLabelGenerator
from brother_label_print_cli.options import CutMode, PrintOptions
from brother_label_print_cli.printer import PTouchPrinter


@dataclass(frozen=True)
class MenuItem:
    label: str
    description: str
    action: Callable[["TuiApp"], None]


class TuiApp:
    def __init__(self, screen, cache: PrinterCache):
        self.screen = screen
        self.cache = cache
        self.message = "방향키로 이동하고 Enter로 선택하세요."
        self.running = True
        self.selected = 0
        refresh_default_printer_status(self.cache)
        self.items = self.build_current_menu_items()

    def run(self) -> None:
        _set_cursor_visibility(0)
        self.screen.keypad(True)
        while self.running:
            self.refresh_menu_items()
            self.draw()
            key = self.screen.getch()
            if key in {ord("q"), ord("Q"), 27}:
                self.running = False
            elif key in {curses.KEY_UP, ord("k"), ord("K")}:
                self.selected = (self.selected - 1) % len(self.items)
            elif key in {curses.KEY_DOWN, ord("j"), ord("J")}:
                self.selected = (self.selected + 1) % len(self.items)
            elif key in {curses.KEY_ENTER, 10, 13}:
                self.items[self.selected].action(self)

    def refresh_menu_items(self) -> None:
        self.items = self.build_current_menu_items()
        if self.selected >= len(self.items):
            self.selected = max(0, len(self.items) - 1)

    def build_current_menu_items(self) -> list[MenuItem]:
        return build_menu_items_for_printers(self.cache.load())

    def draw(self) -> None:
        self.screen.erase()
        height, width = self.screen.getmaxyx()
        printers = self.cache.load()
        active = printers[0] if printers else None

        self._add(1, 2, "Brother Label Print", curses.A_BOLD)
        self._add(2, 2, "Enter: 선택  ↑/↓: 이동  q: 종료")
        if active:
            tape = f"{active.tape_width_mm}mm" if active.tape_width_mm else "테이프 알 수 없음"
            self._add(4, 2, f"기본 프린터: {active.host}:{active.port} ({tape})")
        else:
            self._add(4, 2, "기본 프린터: 없음. 먼저 프린터를 탐색하거나 직접 지정하세요.")

        start_y = 6
        for index, item in enumerate(self.items):
            marker = ">" if index == self.selected else " "
            attr = curses.A_REVERSE if index == self.selected else curses.A_NORMAL
            self._add(start_y + index, 4, f"{marker} {item.label}", attr)

        current = self.items[self.selected]
        self._add(start_y + len(self.items) + 2, 2, current.description)
        self._add(height - 2, 2, self.message[: max(width - 4, 1)])
        self.screen.refresh()

    def prompt(self, title: str, default: str = "") -> str:
        _set_cursor_visibility(1)
        self.screen.erase()
        self._add(2, 2, title, curses.A_BOLD)
        if default:
            self._add(4, 2, "입력 후 Enter를 누르세요. 빈 값이면 기본값을 사용합니다.")
        else:
            self._add(4, 2, "입력 후 Enter를 누르세요. 빈 값이면 취소됩니다.")
        self._add(6, 2, "> ")
        if default:
            self._add(6, 4, default)
        self.screen.move(6, 4 + len(default))
        curses.echo()
        raw = self.screen.getstr(6, 4, 160)
        curses.noecho()
        _set_cursor_visibility(0)
        value = raw.decode("utf-8", errors="ignore").strip()
        return value or default

    def pause(self, message: str = "계속하려면 아무 키나 누르세요.") -> None:
        self.message = message
        self.draw()
        self.screen.getch()

    def show_lines(self, title: str, lines: list[str]) -> None:
        self.screen.erase()
        self._add(2, 2, title, curses.A_BOLD)
        self._add(3, 2, "계속하려면 아무 키나 누르세요.")
        height, _ = self.screen.getmaxyx()
        for index, line in enumerate(lines[: max(height - 6, 0)]):
            self._add(5 + index, 4, line)
        if len(lines) > max(height - 6, 0):
            self._add(height - 2, 2, f"... {len(lines) - max(height - 6, 0)}개 더 있음")
        self.screen.refresh()
        self.screen.getch()

    def choose_printer(
        self,
        predicate: Callable[[CachedPrinter], bool] | None = None,
        *,
        empty_message: str = "캐시된 프린터가 없습니다.",
    ) -> CachedPrinter | None:
        printers = self.cache.load()
        if predicate is not None:
            printers = [printer for printer in printers if predicate(printer)]
        if not printers:
            self.message = empty_message
            return None

        selected = 0
        while True:
            self.screen.erase()
            self._add(2, 2, "프린터 선택", curses.A_BOLD)
            self._add(3, 2, "Enter: 선택  ↑/↓: 이동  q: 취소")
            for index, printer in enumerate(printers):
                tape = (
                    f"{printer.tape_width_mm}mm" if printer.tape_width_mm else "테이프 알 수 없음"
                )
                attr = curses.A_REVERSE if index == selected else curses.A_NORMAL
                self._add(5 + index, 4, f"{printer.host}:{printer.port} ({tape})", attr)
            self.screen.refresh()
            key = self.screen.getch()
            if key in {ord("q"), ord("Q"), 27}:
                return None
            if key in {curses.KEY_UP, ord("k"), ord("K")}:
                selected = (selected - 1) % len(printers)
            elif key in {curses.KEY_DOWN, ord("j"), ord("J")}:
                selected = (selected + 1) % len(printers)
            elif key in {curses.KEY_ENTER, 10, 13}:
                return printers[selected]

    def _add(self, y: int, x: int, text: str, attr: int = curses.A_NORMAL) -> None:
        height, width = self.screen.getmaxyx()
        if y >= height or x >= width:
            return
        self.screen.addnstr(y, x, text, max(width - x - 1, 0), attr)

    def open_settings(self) -> None:
        selected = 0
        items = [
            MenuItem(
                "프린터 탐색",
                "현재 네트워크에서 Brother 프린터를 찾고 기본 프린터로 저장합니다.",
                discover,
            ),
            MenuItem(
                "캐시된 프린터 보기",
                "저장된 프린터 목록과 감지된 매체 정보를 확인합니다.",
                show_cached_printers,
            ),
            MenuItem("뒤로", "메인 화면으로 돌아갑니다.", lambda app: None),
        ]
        while True:
            self.screen.erase()
            printers = self.cache.load()
            active = printers[0] if printers else None

            self._add(1, 2, "설정", curses.A_BOLD)
            self._add(2, 2, "Enter: 선택  ↑/↓: 이동  q: 뒤로")
            self._add(4, 2, _format_default_printer(active))

            for index, item in enumerate(items):
                marker = ">" if index == selected else " "
                attr = curses.A_REVERSE if index == selected else curses.A_NORMAL
                self._add(6 + index, 4, f"{marker} {item.label}", attr)

            self._add(10, 2, items[selected].description)
            self.screen.refresh()

            key = self.screen.getch()
            if key in {ord("q"), ord("Q"), 27}:
                return
            if key in {curses.KEY_UP, ord("k"), ord("K")}:
                selected = (selected - 1) % len(items)
            elif key in {curses.KEY_DOWN, ord("j"), ord("J")}:
                selected = (selected + 1) % len(items)
            elif key in {curses.KEY_ENTER, 10, 13}:
                if items[selected].label == "뒤로":
                    return
                items[selected].action(self)


def build_menu_items(
    *,
    has_printers: bool = True,
    text_available: bool = True,
    fle_available: bool = False,
) -> list[MenuItem]:
    discovery_items = [
        MenuItem("캐시된 프린터 보기", "저장된 프린터 목록을 확인합니다.", show_cached_printers),
        MenuItem("설정", "프린터 탐색과 기본 프린터 설정을 관리합니다.", open_settings),
        MenuItem("종료", "CLI를 종료합니다.", quit_app),
    ]
    if not has_printers:
        return discovery_items

    items = []
    if text_available:
        items.extend(
            [
                MenuItem(
                    "텍스트 라벨 출력",
                    "캐시된 프린터를 골라 텍스트 라벨을 바로 출력합니다.",
                    print_text_label,
                ),
                MenuItem(
                    "미리보기 PNG 저장",
                    "텍스트 라벨 이미지를 PNG로 저장해 출력 전에 확인합니다.",
                    save_preview,
                ),
            ]
        )
    if fle_available:
        items.extend(
            [
                MenuItem(
                    "FLe 케이블 플래그 출력",
                    "Brother FLe-2511 케이블 플래그 라벨을 출력합니다.",
                    print_cable_label,
                ),
                MenuItem(
                    "FLe 미리보기 PNG 저장",
                    "케이블 플래그 라벨 이미지를 PNG로 저장합니다.",
                    save_cable_preview,
                ),
            ]
        )

    items.extend(
        [
            MenuItem(
                "프린터 상태 확인",
                "캐시된 프린터의 연결과 장착된 매체 정보를 확인합니다.",
                check_printer_status,
            ),
            MenuItem(
                "캐시된 프린터 보기", "저장된 프린터 목록을 확인합니다.", show_cached_printers
            ),
            MenuItem("설정", "프린터 탐색과 기본 프린터 설정을 관리합니다.", open_settings),
            MenuItem("종료", "CLI를 종료합니다.", quit_app),
        ]
    )
    return items


def build_menu_items_for_printers(printers: list[CachedPrinter]) -> list[MenuItem]:
    return build_menu_items(
        has_printers=bool(printers),
        text_available=any(supports_text_label(printer) for printer in printers),
        fle_available=any(is_fle_media(printer) for printer in printers),
    )


def run_tui(cache: PrinterCache) -> int:
    curses.wrapper(lambda screen: TuiApp(screen, cache).run())
    return 0


def refresh_default_printer_status(cache: PrinterCache) -> CachedPrinter | None:
    cached = cache.first()
    if cached is None:
        return None
    refreshed = refresh_cached_printer_status(cached)
    cache.upsert_many([refreshed])
    return refreshed


def refresh_cached_printer_status(cached: CachedPrinter) -> CachedPrinter:
    printer = PTouchPrinter(
        cached.host,
        port=cached.port,
        tape_width_mm=cached.tape_width_mm or 12,
    )
    status = printer.get_media_status()
    return CachedPrinter.create(
        host=cached.host,
        port=cached.port,
        model=cached.model or "Brother P-touch",
        tape_width_mm=status.tape_width_mm or cached.tape_width_mm,
        media_type=status.media_type if status.media_type is not None else cached.media_type,
    )


def is_fle_media(printer: CachedPrinter | None) -> bool:
    return printer is not None and printer.media_type == PTouchPrinter.MEDIA_TYPE_FLE_TAPE


def supports_text_label(printer: CachedPrinter | None) -> bool:
    if printer is None:
        return False
    if is_fle_media(printer):
        return False
    return printer.tape_width_mm in {12, 24, 36}


def _set_cursor_visibility(visibility: int) -> None:
    try:
        curses.curs_set(visibility)
    except curses.error:
        pass


def print_text_label(app: TuiApp) -> None:
    cached = app.choose_printer(
        supports_text_label,
        empty_message="텍스트 라벨을 출력할 수 있는 12/24/36mm 프린터가 없습니다.",
    )
    if cached is None:
        return
    text = app.prompt("출력할 텍스트")
    if not text:
        app.message = "출력을 취소했습니다."
        return
    tape = _prompt_int(app, "테이프 폭(mm)", cached.tape_width_mm or 12, {12, 24, 36})
    copies = _prompt_int(app, "출력 매수", 1, set(range(1, 100)))
    bold = _prompt_bool(app, "굵게 출력할까요? (Y/n)", True)
    cut_mode = _prompt_cut_mode(app)
    mirror = _prompt_bool(app, "좌우 반전할까요? (y/N)", False)
    try:
        generator = TextLabelGenerator(tape, bold=bold)
        printer = PTouchPrinter(cached.host, port=cached.port, tape_width_mm=tape)
        printer.print_label(
            generator.generate(text),
            copies=copies,
            options=PrintOptions(cut_mode=cut_mode, mirror=mirror),
        )
    except Exception as exc:
        app.pause(f"출력 실패: {exc}")
        return
    app.pause(f"출력 완료: {text} ({copies}매)")


def print_cable_label(app: TuiApp) -> None:
    cached = app.choose_printer(
        is_fle_media,
        empty_message="FLe 케이블 플래그 프린터가 없습니다.",
    )
    if cached is None:
        return
    text = app.prompt("FLe 케이블 플래그 문구")
    if not text:
        app.message = "출력을 취소했습니다."
        return
    copies = _prompt_int(app, "출력 매수", 1, set(range(1, 100)))
    bold = _prompt_bool(app, "굵게 출력할까요? (Y/n)", True)
    cut_mode = _prompt_cut_mode(app)
    fle_offset = _prompt_float(app, "FLe 가로 보정(mm)", -6.0)
    try:
        generator = CableLabelGenerator(bold=bold)
        printer = PTouchPrinter(
            cached.host,
            port=cached.port,
            tape_width_mm=21,
            fle_horizontal_offset_mm=fle_offset,
        )
        printer.print_label(
            generator.generate(CableLabelData(text)),
            copies=copies,
            options=PrintOptions(cut_mode=cut_mode),
        )
    except Exception as exc:
        app.pause(f"FLe 출력 실패: {exc}")
        return
    app.pause(f"FLe 출력 완료: {text} ({copies}매)")


def save_preview(app: TuiApp) -> None:
    text = app.prompt("미리보기로 저장할 텍스트")
    if not text:
        app.message = "미리보기 저장을 취소했습니다."
        return
    output = app.prompt("저장 경로", "preview.png")
    tape = _prompt_int(app, "테이프 폭(mm)", 12, {12, 24, 36})
    bold = _prompt_bool(app, "굵게 렌더링할까요? (Y/n)", True)
    try:
        path = TextLabelGenerator(tape, bold=bold).save_preview(text, Path(output).expanduser())
    except Exception as exc:
        app.pause(f"미리보기 저장 실패: {exc}")
        return
    app.pause(f"미리보기 저장: {path}")


def save_cable_preview(app: TuiApp) -> None:
    text = app.prompt("FLe 미리보기 문구")
    if not text:
        app.message = "미리보기 저장을 취소했습니다."
        return
    output = app.prompt("저장 경로", "cable-preview.png")
    bold = _prompt_bool(app, "굵게 렌더링할까요? (Y/n)", True)
    try:
        path = CableLabelGenerator(bold=bold).save_preview(text, Path(output).expanduser())
    except Exception as exc:
        app.pause(f"FLe 미리보기 저장 실패: {exc}")
        return
    app.pause(f"FLe 미리보기 저장: {path}")


def open_settings(app: TuiApp) -> None:
    app.open_settings()


def discover(app: TuiApp) -> None:
    default_network = _default_network_prompt()
    network = app.prompt("탐색할 네트워크 대역", default_network)
    selected_network = None if network in {"자동", "auto", "AUTO"} else network
    app.message = f"{network} 탐색 중..."
    app.draw()
    try:
        printers = discover_printers(selected_network)
        app.cache.upsert_many(printers)
    except Exception as exc:
        app.pause(f"탐색 실패: {exc}")
        return
    app.refresh_menu_items()
    app.pause(f"탐색 완료: {len(printers)}대 발견")


def show_cached_printers(app: TuiApp) -> None:
    printers = app.cache.load()
    if not printers:
        app.pause("프린터 없음")
        return

    lines = []
    for printer in printers:
        media = f", media={printer.media_type}" if printer.media_type is not None else ""
        lines.append(f"{printer.host}:{printer.port} - {_format_tape(printer)}{media}")
    app.show_lines("캐시된 프린터", lines)


def check_printer_status(app: TuiApp) -> None:
    cached = app.choose_printer()
    if cached is None:
        return

    try:
        printer = PTouchPrinter(
            cached.host,
            port=cached.port,
            tape_width_mm=cached.tape_width_mm or 12,
        )
        ok, message = printer.check_connection()
        if not ok:
            app.pause(message)
            return
        media = printer.get_media_status()
    except Exception as exc:
        app.pause(f"상태 확인 실패: {exc}")
        return

    refreshed = CachedPrinter.create(
        host=cached.host,
        port=cached.port,
        model=cached.model or "Brother P-touch",
        tape_width_mm=media.tape_width_mm or cached.tape_width_mm,
        media_type=media.media_type if media.media_type is not None else cached.media_type,
    )
    app.cache.upsert_many([refreshed])
    app.refresh_menu_items()

    media_type = media.media_type if media.media_type is not None else "알 수 없음"
    app.pause(
        f"{message} / 테이프 폭: {media.tape_width_mm or '알 수 없음'}mm / 매체 타입: {media_type}"
    )


def quit_app(app: TuiApp) -> None:
    app.running = False


def _prompt_int(app: TuiApp, title: str, default: int, allowed: set[int]) -> int:
    value = app.prompt(title, str(default))
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed in allowed else default


def _prompt_float(app: TuiApp, title: str, default: float) -> float:
    value = app.prompt(title, str(default))
    try:
        return float(value)
    except ValueError:
        return default


def _prompt_bool(app: TuiApp, title: str, default: bool) -> bool:
    value = app.prompt(title, "Y" if default else "N").strip().lower()
    if value in {"y", "yes", "true", "1", "예", "네"}:
        return True
    if value in {"n", "no", "false", "0", "아니오", "아니요"}:
        return False
    return default


def _prompt_cut_mode(app: TuiApp) -> CutMode:
    choices = ", ".join(mode.value for mode in CutMode)
    value = app.prompt(f"컷 방식 ({choices})", CutMode.AUTO_CUT.value)
    try:
        return CutMode(value)
    except ValueError:
        return CutMode.AUTO_CUT


def _default_network_prompt() -> str:
    networks = discover_default_networks()
    if not networks:
        return "자동"
    return networks[0]


def _format_default_printer(printer: CachedPrinter | None) -> str:
    if printer is None:
        return "기본 프린터: 없음"
    return f"기본 프린터: {printer.host}:{printer.port} ({_format_tape(printer)})"


def _format_tape(printer: CachedPrinter) -> str:
    return f"{printer.tape_width_mm}mm" if printer.tape_width_mm else "테이프 알 수 없음"
