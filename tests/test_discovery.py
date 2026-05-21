from brother_label_print_cli.discovery import (
    _parse_arp_hosts,
    _parse_ifconfig_networks,
    discover_printers,
)


def test_discover_printers_returns_probe_results(monkeypatch):
    def fake_probe(host, *, port, timeout):
        if host.endswith(".1"):
            return None
        from brother_label_print_cli.cache import CachedPrinter

        return CachedPrinter.create(host=host, port=port)

    monkeypatch.setattr("brother_label_print_cli.discovery.probe_printer", fake_probe)

    printers = discover_printers("192.168.1.0/30", workers=2)

    assert [printer.host for printer in printers] == ["192.168.1.2"]


def test_parse_ifconfig_networks_uses_local_netmask():
    output = """
lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST>
    inet 127.0.0.1 netmask 0xff000000
en1: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST>
    inet 192.168.192.245 netmask 0xfffffe00 broadcast 192.168.193.255
"""

    assert _parse_ifconfig_networks(output) == ["192.168.192.0/23"]


def test_parse_arp_hosts_filters_non_lan_addresses():
    output = """
? (169.254.169.254) at (incomplete) on en1 [ethernet]
? (192.168.192.133) at 94:dd:f8:aa:d9:78 on en1 ifscope [ethernet]
mdns.mcast.net (224.0.0.251) at 1:0:5e:0:0:fb on en1 ifscope permanent [ethernet]
"""

    assert _parse_arp_hosts(output) == ["192.168.192.133"]
