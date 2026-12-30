import logging
import re
import socket

import pypdfium2 as pdfium

from app.core.config import get_settings
from app.core.errors import ApiError
from app.extraction.reader import PDFIUM_LOCK

log = logging.getLogger("buildsure.uploads")


def scan(data: bytes) -> None:
    """Have ClamAV check an upload before anything opens or stores it. A scanner that does not answer stops uploads."""
    settings = get_settings()
    if not settings.clamav_host:
        return
    try:
        address = (settings.clamav_host, settings.clamav_port)
        with socket.create_connection(address, timeout=settings.clamav_timeout_seconds) as link:
            link.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), 1 << 16):
                part = data[start : start + (1 << 16)]
                link.sendall(len(part).to_bytes(4, "big") + part)
            link.sendall(bytes(4))
            answer = b""
            while not answer.endswith(b"\0") and (more := link.recv(4096)):
                answer += more
    except OSError:
        log.exception("the malware scanner does not answer")
        raise ApiError(
            503, "scanner_unavailable", "Uploads are paused because the malware scanner does not answer."
        ) from None
    verdict = answer.rstrip(b"\0").decode("utf-8", "replace")
    if verdict.endswith("FOUND"):
        log.warning("refused an upload: %s", verdict)
        raise ApiError(422, "malware", "The malware scanner refused this file. It was not stored.")
    if not verdict.endswith("OK"):
        log.error("unexpected answer from the malware scanner: %s", verdict[:200])
        raise ApiError(503, "scanner_unavailable", "The malware scanner could not check this file. Try again later.")


def clean_filename(name: str | None) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>|:*?]", "_", base).strip(". ")
    return base[-200:] or "document.pdf"


def check_pdf(data: bytes) -> int:
    """Validate an upload and return its page count. The file name and declared type are not trusted."""
    settings = get_settings()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ApiError(413, "too_large", f"The file is larger than {settings.max_upload_mb} MB.")
    if not data.startswith(b"%PDF-"):
        raise ApiError(415, "not_pdf", "Only PDF files are supported.")
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as exc:
            if "password" in str(exc).lower():
                raise ApiError(422, "encrypted", "The PDF is password protected. Remove it and retry.") from None
            raise ApiError(422, "damaged", "The PDF is damaged and cannot be opened.") from None
        try:
            pages = len(pdf)
        finally:
            pdf.close()
    if pages == 0:
        raise ApiError(422, "damaged", "The PDF has no pages.")
    if pages > settings.max_pages:
        raise ApiError(413, "too_many_pages", f"The PDF has more than {settings.max_pages} pages.")
    return pages
