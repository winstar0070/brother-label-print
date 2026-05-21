import socket
import struct
import subprocess
from dataclasses import dataclass

from PIL import Image

from brother_label_print_cli.options import CutMode, PrintOptions


class PrinterError(Exception):
    """프린터 연결 또는 출력 실패."""


@dataclass(frozen=True)
class MediaLayout:
    printable_pins: int
    media_type: int = 0
    media_length_mm: int = 0


@dataclass(frozen=True)
class PrinterMediaStatus:
    tape_width_mm: int | None
    media_type: int | None


class PTouchPrinter:
    DEFAULT_PORT = 9100
    DEFAULT_STATUS_TIMEOUT = 1.5
    DPI = 360
    MAX_COPIES = 99
    STATUS_FRAME_SIZE = 32
    STATUS_MEDIA_WIDTH_INDEX = 10
    STATUS_MEDIA_TYPE_INDEX = 11
    MEDIA_TYPE_FLE_TAPE = 0x13
    SNMP_OID_MEDIA_NAME = "1.3.6.1.2.1.43.8.2.1.12.1.1"
    SNMP_OID_MEDIA_STATUS_FRAME = "1.3.6.1.4.1.2435.3.3.9.1.6.1.0"

    HEAD_PIN_COUNT = 560
    RASTER_BYTES = HEAD_PIN_COUNT // 8
    MEDIA_LAYOUT_BY_TAPE_MM = {
        12: MediaLayout(printable_pins=150),
        18: MediaLayout(printable_pins=234),
        21: MediaLayout(printable_pins=298, media_type=MEDIA_TYPE_FLE_TAPE, media_length_mm=45),
        24: MediaLayout(printable_pins=320),
        36: MediaLayout(printable_pins=454),
    }
    FEED_MARGINS_BY_TAPE_MM = {
        12: (4, 4),
        18: (8, 8),
        21: (0, 0),
        24: (8, 8),
        36: (8, 8),
    }

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        tape_width_mm: int = 12,
        *,
        fle_horizontal_offset_mm: float = -6.0,
        snmp_community: str = "public",
    ):
        self.host = host
        self.port = port
        self.tape_width_mm = tape_width_mm
        self.fle_horizontal_offset_mm = fle_horizontal_offset_mm
        self.snmp_community = snmp_community
        self.media_layout = self.MEDIA_LAYOUT_BY_TAPE_MM.get(
            tape_width_mm, self.MEDIA_LAYOUT_BY_TAPE_MM[12]
        )
        self.stripe_size = self.media_layout.printable_pins

    def check_connection(self, timeout: float = 2.0) -> tuple[bool, str]:
        try:
            with socket.create_connection((self.host, self.port), timeout=timeout):
                return True, f"{self.host}:{self.port} 연결 성공"
        except TimeoutError:
            return False, f"{self.host}:{self.port} 연결 시간 초과"
        except OSError as exc:
            return False, f"{self.host}:{self.port} 연결 실패: {exc}"

    def print_label(
        self,
        image: Image.Image,
        *,
        copies: int = 1,
        options: PrintOptions | None = None,
    ) -> bool:
        if image.mode != "L":
            raise ValueError("image mode must be L")
        if not 1 <= copies <= self.MAX_COPIES:
            raise ValueError(f"copies must be between 1 and {self.MAX_COPIES}")

        prepared = self.prepare_image(image)
        current_options = options or PrintOptions()

        try:
            with socket.create_connection((self.host, self.port), timeout=30) as sock:
                for _ in range(copies):
                    sock.sendall(b"".join(self._render(prepared, current_options)))
        except OSError as exc:
            raise PrinterError(f"{self.host}:{self.port} 출력 실패: {exc}") from exc

        return True

    def prepare_image(self, image: Image.Image) -> Image.Image:
        if image.height == self.stripe_size:
            prepared = image
        elif image.height > self.stripe_size:
            prepared = image.resize((image.width, self.stripe_size), Image.Resampling.LANCZOS)
        else:
            prepared = Image.new("L", (image.width, self.stripe_size), color=255)
            prepared.paste(image, (0, (self.stripe_size - image.height) // 2))

        return self._apply_fle_horizontal_offset(prepared)

    def _apply_fle_horizontal_offset(self, image: Image.Image) -> Image.Image:
        if self.media_layout.media_type != self.MEDIA_TYPE_FLE_TAPE:
            return image

        offset_px = round(self.fle_horizontal_offset_mm * self.DPI / 25.4)
        if offset_px == 0:
            return image

        shifted = Image.new("L", image.size, color=255)
        shifted.paste(image, (offset_px, 0))
        return shifted

    def _build_mode_settings(self, options: PrintOptions) -> bytes:
        autocut_enabled = options.cut_mode in {CutMode.AUTO_CUT, CutMode.HALF_CUT}
        flags = 0x40 if autocut_enabled else 0x00
        if options.mirror:
            flags |= 0x80
        return b"\x1biM" + bytes([flags])

    def _build_expanded_mode_settings(self, options: PrintOptions) -> bytes | None:
        if options.cut_mode == CutMode.AUTO_CUT:
            return None
        flags = 0x00
        if options.cut_mode != CutMode.CHAIN_PRINT:
            flags |= 0x08
        if options.cut_mode == CutMode.HALF_CUT:
            flags |= 0x04
        if options.cut_mode == CutMode.SPECIAL_TAPE_NO_CUT:
            flags |= 0x10
        return b"\x1biK" + bytes([flags])

    def _get_feed_margins(self) -> tuple[int, int]:
        return self.FEED_MARGINS_BY_TAPE_MM.get(self.tape_width_mm, (4, 4))

    def _render(self, image: Image.Image, options: PrintOptions):
        top_margin, bottom_margin = self._get_feed_margins()

        yield b"\x00" * 200
        yield b"\x1b@"
        yield b"\x1bia\x01"
        yield self._build_mode_settings(options)
        expanded_mode = self._build_expanded_mode_settings(options)
        if expanded_mode is not None:
            yield expanded_mode
        yield b"\x1bid\x00\x00"

        raster_number = image.width + top_margin + bottom_margin
        yield (
            b"\x1biz"
            b"\x8e"
            + bytes([self.media_layout.media_type])
            + bytes([self.tape_width_mm])
            + bytes([self.media_layout.media_length_mm])
            + struct.pack("<I", raster_number)
            + b"\x00\x00"
        )
        yield b"M\x00"
        yield b"Z" * top_margin

        img_bytes = image.load()
        for x in range(image.width):
            row = bytearray(self.RASTER_BYTES)
            offset = (self.HEAD_PIN_COUNT - image.height) // 2
            for stripe_idx in range(self.RASTER_BYTES):
                bits = 0
                for bit_idx in range(8):
                    y = stripe_idx * 8 + bit_idx - offset
                    if 0 <= y < image.height and img_bytes[(x, y)] <= 200:
                        bits |= 1 << (7 - bit_idx)
                row[stripe_idx] = bits
            yield b"G" + struct.pack("<H", len(row)) + bytes(row)

        yield b"Z" * bottom_margin
        yield b"\x1a"

    def _recv_exact(self, sock: socket.socket, size: int) -> bytes:
        chunks: list[bytes] = []
        remaining = size
        while remaining > 0:
            chunk = sock.recv(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _request_status_frame(self, timeout: float = DEFAULT_STATUS_TIMEOUT) -> bytes | None:
        status_request = b"\x00" * 200 + b"\x1b@" + b"\x1biS"
        with socket.create_connection((self.host, self.port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(status_request)
            response = self._recv_exact(sock, self.STATUS_FRAME_SIZE)
        return response if len(response) >= self.STATUS_FRAME_SIZE else None

    def get_media_status(self, timeout: float = DEFAULT_STATUS_TIMEOUT) -> PrinterMediaStatus:
        try:
            response = self._request_status_frame(timeout)
        except OSError:
            response = None

        if response is None:
            return self._get_media_status_via_snmp(_snmp_timeout(timeout))

        media_width = response[self.STATUS_MEDIA_WIDTH_INDEX]
        media_type = response[self.STATUS_MEDIA_TYPE_INDEX]
        if media_width == 0 or media_type == 0:
            snmp_status = self._get_media_status_via_snmp(_snmp_timeout(timeout))
            if media_width == 0 and snmp_status.tape_width_mm is not None:
                media_width = snmp_status.tape_width_mm
            if media_type == 0 and snmp_status.media_type is not None:
                media_type = snmp_status.media_type

        return PrinterMediaStatus(
            tape_width_mm=media_width or None,
            media_type=media_type or None,
        )

    def _get_media_status_via_snmp(self, timeout: int = 1) -> PrinterMediaStatus:
        result = self._snmp_get(self.SNMP_OID_MEDIA_STATUS_FRAME, timeout)
        media_status_frame = self._parse_snmp_hex_string(result)
        if len(media_status_frame) > self.STATUS_MEDIA_TYPE_INDEX:
            media_width = media_status_frame[self.STATUS_MEDIA_WIDTH_INDEX]
            media_type = media_status_frame[self.STATUS_MEDIA_TYPE_INDEX]
            return PrinterMediaStatus(
                tape_width_mm=media_width or None,
                media_type=media_type or None,
            )

        return PrinterMediaStatus(
            tape_width_mm=self._get_tape_width_via_snmp(timeout),
            media_type=None,
        )

    def _get_tape_width_via_snmp(self, timeout: int = 1) -> int | None:
        result = self._snmp_get(self.SNMP_OID_MEDIA_NAME, timeout)
        if not result or "STRING:" not in result:
            return None

        media_name = result.split("STRING:")[-1].strip().strip('"')
        digits = []
        for char in media_name:
            if char.isdigit():
                digits.append(char)
                continue
            if digits:
                break

        if not digits:
            return None

        try:
            media_width = int("".join(digits))
        except ValueError:
            return None
        return media_width or None

    def _parse_snmp_hex_string(self, result: str | None) -> bytes:
        if not result or "Hex-STRING:" not in result:
            return b""

        hex_data = result.split("Hex-STRING:")[-1].strip()
        hex_clean = hex_data.replace(" ", "").replace("\n", "")
        try:
            return bytes.fromhex(hex_clean)
        except ValueError:
            return b""

    def _snmp_get(self, oid: str, timeout: int = 1) -> str | None:
        try:
            result = subprocess.run(
                [
                    "snmpget",
                    "-v2c",
                    "-c",
                    self.snmp_community,
                    "-t",
                    str(timeout),
                    self.host,
                    oid,
                ],
                capture_output=True,
                text=True,
                timeout=timeout + 2,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None

        return result.stdout if result.returncode == 0 else None


def _snmp_timeout(timeout: float) -> int:
    return max(1, round(timeout))
