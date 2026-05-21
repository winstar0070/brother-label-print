import argparse
import sys
from pathlib import Path

from brother_label_print_cli.cache import CachedPrinter, PrinterCache
from brother_label_print_cli.discovery import discover_default_networks, discover_printers
from brother_label_print_cli.label import CableLabelData, CableLabelGenerator, TextLabelGenerator
from brother_label_print_cli.options import CutMode, PrintOptions
from brother_label_print_cli.printer import PrinterError, PTouchPrinter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brother-label",
        description="Brother Label Print CLI/TUI",
    )
    parser.add_argument("--cache", type=Path, default=None, help="프린터 캐시 파일 경로")

    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("tui", help="방향키로 조작하는 대화형 CLI 실행")

    discover = subparsers.add_parser("discover", help="네트워크에서 프린터를 탐색하고 캐시")
    discover.add_argument("--network", help="예: 192.168.1.0/24. 생략하면 로컬 대역 자동 탐색")
    discover.add_argument("--port", type=int, default=9100)
    discover.add_argument("--timeout", type=float, default=0.5)
    discover.add_argument("--workers", type=int, default=64)

    subparsers.add_parser("printers", help="캐시된 프린터 목록 출력")

    status = subparsers.add_parser("status", help="프린터 연결과 테이프 상태 확인")
    _add_printer_args(status)

    preview = subparsers.add_parser("preview", help="텍스트 라벨 PNG 미리보기 저장")
    preview.add_argument("text")
    preview.add_argument("--output", "-o", type=Path, required=True)
    _add_label_args(preview)

    print_cmd = subparsers.add_parser("print", help="텍스트 라벨 출력")
    print_cmd.add_argument("text")
    print_cmd.add_argument("--copies", type=int, default=1)
    _add_printer_args(print_cmd)
    _add_label_args(print_cmd)
    print_cmd.add_argument(
        "--cut",
        choices=[mode.value for mode in CutMode],
        default=CutMode.AUTO_CUT.value,
    )
    print_cmd.add_argument("--mirror", action="store_true")

    cable = subparsers.add_parser("cable", help="FLe 케이블 플래그 라벨 출력")
    cable.add_argument("text")
    cable.add_argument("--copies", type=int, default=1)
    _add_printer_args(cable)
    cable.add_argument("--regular", action="store_true", help="굵게 출력하지 않음")
    cable.add_argument("--fle-offset", type=float, default=-6.0, help="FLe 가로 보정(mm)")
    cable.add_argument(
        "--cut",
        choices=[mode.value for mode in CutMode],
        default=CutMode.AUTO_CUT.value,
    )

    cable_preview = subparsers.add_parser("cable-preview", help="FLe 케이블 플래그 PNG 저장")
    cable_preview.add_argument("text")
    cable_preview.add_argument("--output", "-o", type=Path, required=True)
    cable_preview.add_argument("--regular", action="store_true", help="굵게 출력하지 않음")

    return parser


def _add_printer_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--printer", help="프린터 IP 또는 호스트명. 생략 시 캐시 첫 항목 사용")
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--timeout", type=float, default=2.0)


def _add_label_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--tape", type=int, default=12, choices=[12, 24, 36])
    parser.add_argument("--regular", action="store_true", help="굵게 출력하지 않음")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cache = PrinterCache(args.cache)

    try:
        if args.command is None or args.command == "tui":
            return run_tui(cache)

        if args.command == "discover":
            _print_discovery_targets(args.network)
            printers = discover_printers(
                args.network,
                port=args.port,
                timeout=args.timeout,
                workers=args.workers,
            )
            cache.upsert_many(printers)
            _print_printers(printers)
            return 0 if printers else 1

        if args.command == "printers":
            _print_printers(cache.load())
            return 0

        if args.command == "status":
            printer = _resolve_printer(args, cache)
            ok, message = printer.check_connection(timeout=args.timeout)
            print(message)
            if not ok:
                return 1
            media = printer.get_media_status(timeout=args.timeout)
            cache.upsert_many(
                [
                    CachedPrinter.create(
                        host=printer.host,
                        port=printer.port,
                        model="Brother P-touch",
                        tape_width_mm=media.tape_width_mm or printer.tape_width_mm,
                        media_type=media.media_type,
                    )
                ]
            )
            print(f"테이프 폭: {media.tape_width_mm or '알 수 없음'}mm")
            media_type = media.media_type if media.media_type is not None else "알 수 없음"
            print(f"매체 타입: {media_type}")
            return 0

        if args.command == "preview":
            generator = TextLabelGenerator(args.tape, bold=not args.regular)
            path = generator.save_preview(args.text, args.output)
            print(f"미리보기 저장: {path}")
            return 0

        if args.command == "cable-preview":
            generator = CableLabelGenerator(bold=not args.regular)
            path = generator.save_preview(args.text, args.output)
            print(f"FLe 케이블 미리보기 저장: {path}")
            return 0

        if args.command == "print":
            printer = _resolve_printer(args, cache)
            generator = TextLabelGenerator(args.tape, bold=not args.regular)
            image = generator.generate(args.text)
            printer.tape_width_mm = args.tape
            printer.media_layout = printer.MEDIA_LAYOUT_BY_TAPE_MM[args.tape]
            printer.stripe_size = printer.media_layout.printable_pins
            printer.print_label(
                image,
                copies=args.copies,
                options=PrintOptions(cut_mode=CutMode(args.cut), mirror=args.mirror),
            )
            print(f"출력 완료: {args.text} ({args.copies}매)")
            return 0

        if args.command == "cable":
            printer = _resolve_printer(args, cache, tape_width_mm=21)
            printer.fle_horizontal_offset_mm = args.fle_offset
            generator = CableLabelGenerator(bold=not args.regular)
            printer.print_label(
                generator.generate(CableLabelData(args.text)),
                copies=args.copies,
                options=PrintOptions(cut_mode=CutMode(args.cut)),
            )
            print(f"FLe 케이블 출력 완료: {args.text} ({args.copies}매)")
            return 0

    except (PrinterError, ValueError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 2

    parser.error("알 수 없는 명령입니다.")
    return 2


def run_tui(cache: PrinterCache) -> int:
    try:
        from brother_label_print_cli.tui import run_tui as run_curses_tui
    except ImportError as exc:
        raise ValueError(
            "TUI를 실행할 수 없습니다. curses를 지원하는 환경에서 실행하세요."
        ) from exc
    return run_curses_tui(cache)


def _resolve_printer(
    args,
    cache: PrinterCache,
    *,
    tape_width_mm: int | None = None,
) -> PTouchPrinter:
    if args.printer:
        return PTouchPrinter(host=args.printer, port=args.port, tape_width_mm=tape_width_mm or 12)

    cached = cache.first()
    if cached is None:
        raise ValueError(
            "캐시된 프린터가 없습니다. 먼저 discover를 실행하거나 --printer를 지정하세요."
        )
    return PTouchPrinter(
        host=cached.host,
        port=cached.port,
        tape_width_mm=tape_width_mm or cached.tape_width_mm or 12,
    )


def _print_printers(printers) -> None:
    if not printers:
        print("프린터 없음")
        return
    for printer in printers:
        tape = f"{printer.tape_width_mm}mm" if printer.tape_width_mm else "테이프 알 수 없음"
        media = f", media={printer.media_type}" if printer.media_type is not None else ""
        print(f"{printer.host}:{printer.port} - {tape}{media}")


def _print_discovery_targets(network: str | None) -> None:
    if network:
        print(f"탐색 대역: {network}")
        return

    networks = discover_default_networks()
    if networks:
        print("자동 탐색 대역: " + ", ".join(networks))
    else:
        print("자동 탐색 대역을 찾지 못했습니다.")


if __name__ == "__main__":
    raise SystemExit(main())
