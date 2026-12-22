from __future__ import annotations

from typing import Any

from backend.extractors.base import (
    ExtractLimits,
    ExtractionLimitExceeded,
    ExtractionFailed,
    ExtractorUnavailable,
)


def _decode_payloads(image: Any) -> list[str]:
    try:
        import zxingcpp
    except (ImportError, OSError):
        try:
            from pyzbar.pyzbar import decode, ZBarSymbol
        except (ImportError, OSError) as exc:
            raise ExtractorUnavailable(
                "QR-декодер недоступен: установите "
                "zxing-cpp или pyzbar (+ libzbar0)"
            ) from exc

        try:
            return [
                result.data.decode("utf-8", errors="replace")
                for result in decode(
                    image,
                    symbols=[ZBarSymbol.QRCODE],
                )
            ]
        except Exception as exc:
            raise ExtractionFailed(
                "Не удалось декодировать QR-коды."
            ) from exc

    try:
        return [
            result.text
            for result in zxingcpp.read_barcodes(
                image,
                formats=zxingcpp.BarcodeFormat.QRCode,
            )
        ]
    except Exception as exc:
        raise ExtractionFailed(
            "Не удалось декодировать QR-коды."
        ) from exc


def decode_qr_payloads(
    image: Any,
    *,
    limits: ExtractLimits,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    payloads = []
    seen = set()

    for payload in _decode_payloads(image):
        if not payload or payload in seen:
            continue

        if len(payload) > limits.max_qr_payload_chars:
            raise ExtractionLimitExceeded(
                "Содержимое QR-кода превышает допустимую длину."
            )

        seen.add(payload)
        payloads.append(payload)

    return tuple(payloads), ()