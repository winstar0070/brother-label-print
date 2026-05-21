from brother_label_print_cli.cache import CachedPrinter, PrinterCache


def test_cache_upsert_keeps_newer_printer(tmp_path):
    cache = PrinterCache(tmp_path / "printers.json")

    cache.upsert_many([CachedPrinter.create(host="192.168.1.10", tape_width_mm=12)])
    cache.upsert_many([CachedPrinter.create(host="192.168.1.10", tape_width_mm=24)])

    printers = cache.load()
    assert len(printers) == 1
    assert printers[0].host == "192.168.1.10"
    assert printers[0].tape_width_mm == 24


def test_cache_first_returns_none_when_empty(tmp_path):
    assert PrinterCache(tmp_path / "missing.json").first() is None
