from brother_label_print_cli.cli import main
from brother_label_print_cli.printer import PrinterMediaStatus


def test_no_command_opens_tui(monkeypatch):
    called = {}

    def fake_run_tui(cache):
        called["cache"] = cache
        return 0

    monkeypatch.setattr("brother_label_print_cli.cli.run_tui", fake_run_tui)

    assert main([]) == 0
    assert called["cache"] is not None


def test_tui_command_opens_tui(monkeypatch):
    monkeypatch.setattr("brother_label_print_cli.cli.run_tui", lambda cache: 0)

    assert main(["tui"]) == 0


def test_printers_empty_cache(tmp_path, capsys):
    result = main(["--cache", str(tmp_path / "printers.json"), "printers"])

    assert result == 0
    assert "프린터 없음" in capsys.readouterr().out


def test_preview_saves_png(tmp_path):
    output = tmp_path / "preview.png"

    result = main(["preview", "테스트 라벨", "--output", str(output), "--tape", "12"])

    assert result == 0
    assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_cable_preview_saves_png(tmp_path):
    output = tmp_path / "cable-preview.png"

    result = main(["cable-preview", "CORE01 Gi0/1", "--output", str(output)])

    assert result == 0
    assert output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_status_updates_cache(monkeypatch, tmp_path, capsys):
    class FakePrinter:
        def __init__(self, host, port=9100, tape_width_mm=12):
            self.host = host
            self.port = port
            self.tape_width_mm = tape_width_mm

        def check_connection(self, timeout=2.0):
            return True, f"{self.host}:{self.port} 연결 성공"

        def get_media_status(self, timeout=2.0):
            return PrinterMediaStatus(tape_width_mm=21, media_type=0x13)

    monkeypatch.setattr("brother_label_print_cli.cli.PTouchPrinter", FakePrinter)
    cache_path = tmp_path / "printers.json"

    result = main(["--cache", str(cache_path), "status", "--printer", "192.168.1.50"])

    assert result == 0
    output = capsys.readouterr().out
    assert "테이프 폭: 21mm" in output
    assert '"host": "192.168.1.50"' in cache_path.read_text(encoding="utf-8")
    assert '"tape_width_mm": 21' in cache_path.read_text(encoding="utf-8")
