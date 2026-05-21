import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network

from brother_label_print_cli.cache import CachedPrinter
from brother_label_print_cli.printer import PTouchPrinter


def probe_printer(host: str, *, port: int = 9100, timeout: float = 0.5) -> CachedPrinter | None:
    printer = PTouchPrinter(host=host, port=port)
    ok, _ = printer.check_connection(timeout=timeout)
    if not ok:
        return None

    status = printer.get_media_status(timeout=min(timeout, 1.5))
    return CachedPrinter.create(
        host=host,
        port=port,
        model="Brother P-touch",
        tape_width_mm=status.tape_width_mm,
        media_type=status.media_type,
    )


def discover_printers(
    network: str | None = None,
    *,
    port: int = 9100,
    timeout: float = 0.5,
    workers: int = 64,
    arp_first: bool = True,
) -> list[CachedPrinter]:
    networks = _normalize_networks(network)
    found = _probe_hosts(
        candidate_hosts_from_arp(networks) if arp_first else [],
        port=port,
        timeout=timeout,
        workers=workers,
    )
    if found:
        return found

    hosts = []
    for item in networks:
        hosts.extend(str(host) for host in item.hosts())
    return _probe_hosts(hosts, port=port, timeout=timeout, workers=workers)


def discover_default_networks() -> list[str]:
    networks = _parse_ifconfig_networks(_run_command(["ifconfig"]))
    if networks:
        return networks

    fallback_ip = _get_default_route_ip()
    if fallback_ip is None:
        return []
    return [str(IPv4Network(f"{fallback_ip}/24", strict=False))]


def candidate_hosts_from_arp(networks: list[IPv4Network] | None = None) -> list[str]:
    hosts = _parse_arp_hosts(_run_command(["arp", "-an"]))
    if not networks:
        return hosts

    filtered = []
    for host in hosts:
        address = IPv4Address(host)
        if any(address in network for network in networks):
            filtered.append(host)
    return filtered


def _normalize_networks(network: str | None) -> list[IPv4Network]:
    if network:
        return [ip_network(network, strict=False)]

    discovered = discover_default_networks()
    if not discovered:
        raise ValueError("탐색할 네트워크 대역을 자동으로 찾지 못했습니다.")
    return [ip_network(item, strict=False) for item in discovered]


def _probe_hosts(
    hosts: list[str],
    *,
    port: int,
    timeout: float,
    workers: int,
) -> list[CachedPrinter]:
    unique_hosts = list(dict.fromkeys(hosts))
    found: list[CachedPrinter] = []
    if not unique_hosts:
        return found

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(probe_printer, host, port=port, timeout=timeout): host
            for host in unique_hosts
        }
        for future in as_completed(futures):
            printer = future.result()
            if printer is not None:
                found.append(printer)
    return sorted(found, key=lambda item: item.host)


def _parse_ifconfig_networks(output: str) -> list[str]:
    networks: list[str] = []
    for match in re.finditer(r"\binet\s+(\d+\.\d+\.\d+\.\d+)\s+netmask\s+(0x[0-9a-fA-F]+)", output):
        raw_ip, raw_netmask = match.groups()
        address = ip_address(raw_ip)
        if not isinstance(address, IPv4Address) or _should_skip_address(address):
            continue
        netmask = _hex_netmask_to_prefix(raw_netmask)
        if netmask is None:
            continue
        networks.append(str(IPv4Network(f"{address}/{netmask}", strict=False)))
    return list(dict.fromkeys(networks))


def _parse_arp_hosts(output: str) -> list[str]:
    hosts: list[str] = []
    for line in output.splitlines():
        if "(incomplete)" in line or "ff:ff:ff:ff:ff:ff" in line:
            continue
        match = re.search(r"\((\d+\.\d+\.\d+\.\d+)\)", line)
        if match is None:
            continue
        raw_ip = match.group(1)
        address = ip_address(raw_ip)
        if not isinstance(address, IPv4Address) or _should_skip_address(address):
            continue
        hosts.append(str(address))
    return list(dict.fromkeys(hosts))


def _hex_netmask_to_prefix(raw_netmask: str) -> int | None:
    try:
        value = int(raw_netmask, 16)
    except ValueError:
        return None
    binary = f"{value:032b}"
    if "01" in binary:
        return None
    return binary.count("1")


def _should_skip_address(address: IPv4Address) -> bool:
    return (
        address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    )


def _get_default_route_ip() -> IPv4Address | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return IPv4Address(sock.getsockname()[0])
    except OSError:
        return None


def _run_command(command: list[str]) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout
