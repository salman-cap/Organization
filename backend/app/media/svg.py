"""Allow-list SVG sanitiser for logos.

SVG is an XML document that can carry script, external references and event handlers, so an
uploaded file is never stored as-is. We reject DTDs/entities outright (which also rules out
entity-expansion attacks against the XML parser), keep only known-safe elements and
attributes, and drop anything that points outside the document.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET  # noqa: S405  # DTD/entities rejected before parsing

from app.media.errors import InvalidImageError

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
MAX_ELEMENTS = 5000

ALLOWED_ELEMENTS = frozenset(
    {
        "svg", "g", "defs", "symbol", "use", "title", "desc", "path", "circle", "ellipse",
        "line", "polyline", "polygon", "rect", "text", "tspan", "linearGradient",
        "radialGradient", "stop", "clipPath", "mask",
    }
)  # fmt: skip
ALLOWED_ATTRIBUTES = frozenset(
    {
        "id", "class", "viewBox", "width", "height", "x", "y", "cx", "cy", "r", "rx", "ry",
        "x1", "y1", "x2", "y2", "fx", "fy", "d", "points", "fill", "fill-opacity", "fill-rule",
        "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit",
        "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "opacity", "transform",
        "gradientUnits", "gradientTransform", "offset", "stop-color", "stop-opacity",
        "clip-path", "clip-rule", "mask", "preserveAspectRatio", "version", "font-family",
        "font-size", "font-weight", "text-anchor", "dx", "dy", "style", "xmlns",
    }
)  # fmt: skip
_URL_REF = re.compile(r"url\(\s*['\"]?([^)'\"]*)", re.IGNORECASE)
_DANGEROUS = re.compile(r"javascript:|data:|expression\(|@import|\\|<|&", re.IGNORECASE)


def _local_name(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        namespace, _, name = tag[1:].partition("}")
        return namespace, name
    return "", tag


def _safe_value(value: str) -> bool:
    if _DANGEROUS.search(value):
        return False
    return all(ref.startswith("#") for ref in _URL_REF.findall(value))


def _clean(element: ET.Element, counter: list[int]) -> None:
    counter[0] += 1
    if counter[0] > MAX_ELEMENTS:
        raise InvalidImageError("The SVG is too complex.")
    for name in list(element.attrib):
        namespace, local = _local_name(name)
        value = element.attrib[name]
        keep = False
        if local == "href" and namespace in ("", XLINK_NS):
            keep = value.startswith("#")  # in-document references only, never external
        elif namespace == "" and local in ALLOWED_ATTRIBUTES:
            keep = _safe_value(value)
        if not keep:
            del element.attrib[name]
    for child in list(element):
        namespace, local = _local_name(child.tag) if isinstance(child.tag, str) else ("", "")
        if namespace != SVG_NS or local not in ALLOWED_ELEMENTS:
            element.remove(child)  # comments, scripts, foreignObject, <style>, images, ...
            continue
        _clean(child, counter)


def sanitize_svg(data: bytes) -> bytes:
    lowered = data.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise InvalidImageError("SVG files with a DOCTYPE or entities are not accepted.")
    try:
        root = ET.fromstring(data)  # noqa: S314  # no DTD/entities reach the parser
    except ET.ParseError as exc:
        raise InvalidImageError("The file is not valid SVG.") from exc
    namespace, local = _local_name(root.tag)
    if namespace != SVG_NS or local != "svg":
        raise InvalidImageError("The file is not an SVG image.")
    _clean(root, [0])
    ET.register_namespace("", SVG_NS)
    serialised: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return serialised
