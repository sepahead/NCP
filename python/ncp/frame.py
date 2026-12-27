"""Frames: the unit of transfer (specification sections 3 to 5).

A frame is a 12-byte header, a JSON region padded to a multiple of 8, aligned binary
attachments, and the digest of everything before it. The digest is SHA-256, or HMAC-SHA-256
with a shared key in an authenticated session (section 13.2). Identities are digests of exact
bytes, so NCP needs no canonical encoding.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import struct
import sys
from typing import Any

MAGIC = b"NCP\x02"
HEADER = struct.Struct(">4sII")
HEADER_BYTES = 12
DIGEST_BYTES = 32
OVERHEAD = HEADER_BYTES + DIGEST_BYTES
HANDSHAKE_BOUND = 65_536
MAX_BOUND = 67_108_864
DEFAULT_BOUND = 1_048_576
MAX_JSON = 1_048_576
MAX_DEPTH = 64
MAX_INTEGER = 2**53 - 1
MAX_ATTACHMENTS = 1024
MAX_RANK = 32  # dimensions of an array shape (section 5)
MIN_KEY = 32
ARRAY_KEY = "ncp.array"
# dtype -> (struct code for one element, element size, numpy dtype string)
DTYPES = {
    "u8": ("B", 1, "u1"),
    "i8": ("b", 1, "i1"),
    "u16": ("<H", 2, "<u2"),
    "i16": ("<h", 2, "<i2"),
    "u32": ("<I", 4, "<u4"),
    "i32": ("<i", 4, "<i4"),
    "u64": ("<Q", 8, "<u8"),
    "i64": ("<q", 8, "<i8"),
    "f32": ("<f", 4, "<f4"),
    "f64": ("<d", 8, "<f8"),
}
_PADDING = tuple(b" " * ((8 - n) % 8) for n in range(8))
_ZEROS = bytes(8)
_SHA256 = hashlib.sha256
_COMPARE_DIGEST = hmac.compare_digest
_HEADER_PACK = HEADER.pack
_HEADER_UNPACK = HEADER.unpack_from
_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")  # may also match after an escaped backslash
# -0 where a JSON value can start: at the start, or after ":", ",", or "[" and JSON whitespace.
# It can still match inside a string, rarely; the second parse in _parse then decides. It no
# longer matches a hyphen inside an identifier, such as a UUID group that starts with 0.
_NEGATIVE_ZERO = re.compile(r"(?:^|[:,\[])[ \t\n\r]*-0(?![.eE0-9])")
_NEGATIVE_ZERO_PRE = frozenset(":,[ \t\n\r")
_SURROGATE = re.compile("[\ud800-\udfff]")
_ARRAY_SPEC_KEYS = frozenset({"dtype", "shape", "att"})
_JSON_ENCODE_PLAIN = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode


class FrameError(ValueError):
    """A frame that violates sections 3 to 6. The receiver treats it as a bad frame."""


class TooLarge(FrameError):
    """A message that does not fit the limits of section 3: `size` bytes against `limit`.
    `json` is True when the JSON region, not the whole frame, is too large."""

    def __init__(self, message: str, size: int, limit: int, *, json: bool = False) -> None:
        super().__init__(message)
        self.size, self.limit, self.json = size, limit, json


def check_key(key: bytes | None) -> bytes | None:
    """Return `key` if it is a usable key of section 13.2, or None for no key."""
    if key is None:
        return None
    if type(key) is not bytes or len(key) < MIN_KEY:
        raise ValueError(f"an authentication key is at least {MIN_KEY} bytes")
    return key


def _digest(key: bytes | None) -> Any:
    return hashlib.sha256() if key is None else hmac.new(key, digestmod=hashlib.sha256)


class Array:
    """A typed array carried in an attachment (section 5).

    `data` is a byte view of the little-endian elements. On a received frame, it is a
    zero-copy view into the frame. Strided inputs are packed once in logical C order.
    """

    __slots__ = ("dtype", "shape", "data", "_index")

    def __init__(self, dtype: str, shape: tuple[int, ...] | list[int], data: Any) -> None:
        if type(dtype) is not str or dtype not in DTYPES:
            raise FrameError(f"unknown dtype {dtype!r}")
        shape = tuple(shape)
        if len(shape) > MAX_RANK:
            raise FrameError("array rank")
        for n in shape:
            if type(n) is not int or not 0 <= n <= MAX_INTEGER:
                raise FrameError("array shape")
        count = 0 if 0 in shape else math.prod(shape)  # section 5: a dimension 0 gives 0 elements
        view = memoryview(data)
        if view.nbytes != count * DTYPES[dtype][1]:
            raise FrameError("array length differs from shape and dtype")
        if view.nbytes == 0:
            # A valid empty multidimensional exporter cannot be cast by CPython.
            # There are no element bytes to borrow, but the logical shape matters.
            view = memoryview(b"")
        elif not view.c_contiguous:
            view = memoryview(view.tobytes())
        elif view.format != "B" or view.ndim != 1:
            view = view.cast("B")
        self.dtype, self.shape, self.data, self._index = dtype, shape, view, -1

    @classmethod
    def from_numpy(cls, value: Any) -> Array:
        """Wrap a numpy array. Non-contiguous or big-endian input is copied once."""
        kind = value.dtype.kind
        if kind not in "uif":
            raise FrameError(f"unsupported numpy dtype {value.dtype}")
        dtype = f"{kind}{value.dtype.itemsize * 8}"
        if dtype not in DTYPES:
            raise FrameError(f"unsupported numpy dtype {value.dtype}")
        little = value.astype(DTYPES[dtype][2], copy=False)
        if not little.flags.c_contiguous:
            little = little.copy(order="C")
        return cls(dtype, little.shape, little.reshape(-1).view("u1").data)

    def to_numpy(self) -> Any:
        """Return a read-only numpy view without a copy."""
        import numpy

        return numpy.frombuffer(self.data, dtype=DTYPES[self.dtype][2]).reshape(self.shape)

    def tolist(self) -> list[Any]:
        """Return the elements as a flat Python list."""
        if self.dtype == "u8":
            return list(self.data)
        if self.dtype == "i8":
            return list(self.data.cast("b"))
        code = DTYPES[self.dtype][0]
        return [value for (value,) in struct.iter_unpack(code, self.data)]

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, Array)
            and self.dtype == other.dtype
            and self.shape == other.shape
            and self.data == other.data
        )

    def __repr__(self) -> str:
        return f"Array({self.dtype!r}, {self.shape!r}, <{len(self.data)} bytes>)"


def encode(message: dict[str, Any], *, key: bytes | None = None, limit: int | None = None) -> bytes:
    """Encode one message as a frame. Arrays in the message become attachments.

    Arrays are `Array` objects or numpy arrays anywhere in the message. The encoder sets the
    `att` member; the caller must not set it. With `key`, the digest field is the HMAC-SHA-256
    of the frame (section 13.2). With `limit`, a frame longer than `limit` bytes raises TooLarge
    before the frame is built.
    """
    return _encode_with_digest(message, key=key, limit=limit)[0]


def _encode_with_digest(
    message: dict[str, Any], *, key: bytes | None = None, limit: int | None = None, check_body_only: bool = False
) -> tuple[bytes, bytes]:
    """Encode one message and return `(frame_bytes, digest_bytes)`."""
    if not check_body_only:
        if type(message) is not dict:
            raise FrameError("the message is not a dict")
        if "att" in message:
            raise FrameError("the encoder sets att")
        has_special = _check_tree(message, 1)
    else:
        has_special = _check_value(message["body"], 2)
    if not has_special:
        try:
            payload = _JSON_ENCODE_PLAIN(message).encode("utf-8")
        except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as error:
            raise FrameError(f"cannot encode the message: {error}") from error
        padding = _PADDING[(HEADER_BYTES + len(payload)) % 8]
        json_len = len(payload) + len(padding)
        if json_len > MAX_JSON:
            raise TooLarge("the JSON region exceeds 1 MiB; carry bulk data in arrays", json_len, MAX_JSON, json=True)
        size = OVERHEAD + json_len
        if limit is not None and size > limit:
            raise TooLarge(f"a frame of {size} bytes exceeds the limit of {limit}", size, limit)
        body = _HEADER_PACK(MAGIC, json_len, 0) + payload + padding
        if key is None:
            raw_digest = _SHA256(body).digest()
        else:
            checked = check_key(key)
            assert checked is not None
            raw_digest = hmac.digest(checked, body, "sha256")
        return body + raw_digest, raw_digest

    found: list[Array] = []

    def default(value: Any) -> Any:
        if not isinstance(value, Array):
            numpy = sys.modules.get("numpy")
            if numpy is not None and isinstance(value, numpy.generic):
                scalar = value.item()  # a numpy scalar is sent as a JSON number or boolean
                if type(scalar) is int and not -MAX_INTEGER <= scalar <= MAX_INTEGER:
                    raise FrameError("integer magnitude")
                return scalar
            if hasattr(value, "__array_interface__"):
                value = Array.from_numpy(value)
            else:
                raise TypeError(f"cannot encode {type(value).__name__}")
        found.append(value)
        return {ARRAY_KEY: {"dtype": value.dtype, "shape": list(value.shape), "att": len(found) - 1}}

    try:
        text = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=default)
        if found:
            if len(found) > MAX_ATTACHMENTS:
                raise FrameError("too many attachments")
            # The text is one JSON object; append the att member before its closing brace.
            text = (
                text[:-1]
                + ("," if len(text) > 2 else "")
                + '"att":['
                + ",".join(str(len(item.data)) for item in found)
                + "]}"
            )
        payload = text.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as error:
        if isinstance(error, FrameError):
            raise
        raise FrameError(f"cannot encode the message: {error}") from error
    padding = _PADDING[(HEADER_BYTES + len(payload)) % 8]
    json_len = len(payload) + len(padding)
    if json_len > MAX_JSON:
        raise TooLarge(
            "the JSON region exceeds 1 MiB; carry bulk data in arrays", json_len, MAX_JSON, json=True
        )
    parts: list[Any] = [b"", payload, padding]
    attachment_bytes = 0
    for index, item in enumerate(found):
        if index and attachment_bytes % 8:
            pad = 8 - attachment_bytes % 8
            parts.append(_ZEROS[:pad])
            attachment_bytes += pad
        parts.append(item.data)
        attachment_bytes += len(item.data)
    size = OVERHEAD + json_len + attachment_bytes
    if limit is not None and size > limit:
        raise TooLarge(f"a frame of {size} bytes exceeds the limit of {limit}", size, limit)
    if attachment_bytes > 0xFFFF_FFFF:
        raise TooLarge(
            f"attachments of {attachment_bytes} bytes exceed the header limit",
            size,
            0xFFFF_FFFF,
        )
    parts[0] = _HEADER_PACK(MAGIC, json_len, attachment_bytes)
    digest = _digest(check_key(key))
    for part in parts:
        digest.update(part)
    raw_digest = digest.digest()
    parts.append(raw_digest)
    return b"".join(parts), raw_digest  # the only copy of the frame bytes


def identity(frame: bytes | bytearray | memoryview) -> str:
    """The identity of a frame: its digest field as 64 lowercase hexadecimal characters."""
    if type(frame) is bytes:
        return frame[-DIGEST_BYTES:].hex()
    return bytes(frame[-DIGEST_BYTES:]).hex()


def remaining_length(header: bytes | bytearray | memoryview, bound: int) -> int:
    """Check a frame header (section 3) and return the number of bytes that follow it."""
    if len(header) < HEADER_BYTES:
        raise FrameError("short header")
    # The format >4sII fixes both counts to unsigned integers.
    fields: tuple[bytes, int, int] = HEADER.unpack_from(header)
    magic, json_length, attachment_length = fields
    if magic != MAGIC:
        raise FrameError("magic")
    if json_length < 4 or (HEADER_BYTES + json_length) % 8:
        raise FrameError("json region length")
    if json_length > MAX_JSON:
        raise FrameError("the JSON region exceeds 1 MiB")
    if OVERHEAD + json_length + attachment_length > bound:
        raise FrameError("frame exceeds the bound")
    return json_length + attachment_length + DIGEST_BYTES


class Decoded:
    """A decoded frame: its message, arrays, identity, and exact bytes."""

    __slots__ = ("message", "arrays", "identity", "frame")

    def __init__(self, message: dict[str, Any], arrays: list[Array], identity_hex: str, frame: Any) -> None:
        self.message, self.arrays, self.identity, self.frame = message, arrays, identity_hex, frame


def _reject_constant(name: str) -> Any:
    raise FrameError(f"json constant {name}")


def _pairs_plain(items: list[tuple[str, Any]]) -> Any:
    result = dict(items)
    if len(result) != len(items):
        raise FrameError("duplicate member name")
    return result


_JSON_DECODE_PLAIN = json.JSONDecoder(object_pairs_hook=_pairs_plain, parse_constant=_reject_constant).decode


def _check_value(value: Any, depth: int) -> bool:
    """Fast check of a single value (e.g. a message body at depth 2) before encoding."""
    kind = type(value)
    if kind is str or kind is float or kind is bool or value is None:
        return False
    if kind is int:
        if not -MAX_INTEGER <= value <= MAX_INTEGER:
            raise FrameError("integer magnitude")
        return False
    if kind is dict or kind is list:
        return _check_tree(value, depth)
    if isinstance(value, int):
        if not -MAX_INTEGER <= value <= MAX_INTEGER:
            raise FrameError("integer magnitude")
        return True
    if isinstance(value, (dict, list, tuple)):
        _check_tree(value, depth)
        return True
    if depth + 2 > MAX_DEPTH and _is_array(value):
        raise FrameError("nesting depth")
    return True


def _check_tree(message: Any, start_depth: int = 1) -> bool:
    """Check the rules of section 4 that json.dumps does not: member names are strings,
    integers are within 2**53 - 1, and nesting is at most MAX_DEPTH levels.
    Returns True if any non-plain JSON value (such as Array, numpy value, or subclass) is present."""
    has_special = False
    stack: list[tuple[Any, int]] = [(message, start_depth)]
    pop, append = stack.pop, stack.append
    dict_t, list_t, str_t, int_t, float_t, bool_t = dict, list, str, int, float, bool
    max_int, min_int, max_depth, array_key = MAX_INTEGER, -MAX_INTEGER, MAX_DEPTH, ARRAY_KEY
    while stack:
        item, depth = pop()
        if depth > max_depth:
            raise FrameError("nesting depth")
        if type(item) is dict_t:
            for key in item:
                if type(key) is not str_t:
                    raise FrameError("member names must be strings")
                if key == array_key:
                    raise FrameError("the encoder sets ncp.array")
            children = item.values()
        elif isinstance(item, dict_t):
            has_special = True
            for key in item:
                if type(key) is not str_t:
                    raise FrameError("member names must be strings")
                if key == array_key:
                    raise FrameError("the encoder sets ncp.array")
            children = item.values()
        else:
            children = item
        next_depth = depth + 1
        for child in children:
            kind = type(child)
            if kind is str_t or kind is float_t or kind is bool_t or child is None:
                continue
            if kind is int_t:
                if not min_int <= child <= max_int:
                    raise FrameError("integer magnitude")
            elif kind is dict_t or kind is list_t:
                append((child, next_depth))
            elif isinstance(child, int_t):
                has_special = True
                if not min_int <= child <= max_int:
                    raise FrameError("integer magnitude")
            elif isinstance(child, (dict_t, list_t, tuple)):
                has_special = True
                append((child, next_depth))
            else:
                has_special = True
                if depth + 3 > max_depth and _is_array(child):
                    # {"ncp.array": {"shape": [...]}} nests three levels below its container.
                    raise FrameError("nesting depth")
    return has_special


def _is_array(value: Any) -> bool:
    if isinstance(value, Array):
        return True
    numpy = sys.modules.get("numpy")
    return hasattr(value, "__array_interface__") and not (numpy is not None and isinstance(value, numpy.generic))


def _integer(text: str) -> int:
    if text == "-0":
        raise FrameError("negative zero integer")
    value = int(text)
    if -MAX_INTEGER <= value <= MAX_INTEGER:
        return value
    raise FrameError("integer magnitude")


def _json_text_bytes(raw: bytes) -> str:
    """The JSON text of a bytes JSON region, after the checks of section 3, rule 4."""
    length = len(raw)
    if length == 0 or raw[0] != 0x7B:
        raise FrameError("the JSON region must start with {")
    trimmed = raw.rstrip(b" ")
    if length - len(trimmed) > 7 or not trimmed or trimmed[-1] != 0x7D:
        raise FrameError("the JSON region must end with } and at most seven spaces")
    try:
        return trimmed.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FrameError("json region is not UTF-8") from error


def _json_text(region: memoryview) -> str:
    """The JSON text of a JSON region, after the checks of section 3, rule 4."""
    length = len(region)
    if length == 0 or region[0] != 0x7B:
        raise FrameError("the JSON region must start with {")
    end = length
    while end > 0 and length - end < 7 and region[end - 1] == 0x20:
        end -= 1
    if end == 0 or region[end - 1] != 0x7D:
        raise FrameError("the JSON region must end with } and at most seven spaces")
    try:
        return str(region[:end], "utf-8")
    except UnicodeDecodeError as error:
        raise FrameError("json region is not UTF-8") from error


def _has_negative_zero_candidate(text: str) -> bool:
    pos = text.find("-0")
    pre = _NEGATIVE_ZERO_PRE
    while pos != -1:
        if pos == 0 or text[pos - 1] in pre:
            return _NEGATIVE_ZERO.search(text) is not None
        pos = text.find("-0", pos + 2)
    return False


def _parse(text: str, pairs: Any) -> Any:
    """Parse JSON text with the rules of section 4, except nesting and number ranges, which the
    callers check on the result."""
    if text and text[0] == "\ufeff":
        raise FrameError("byte order mark")
    try:
        if pairs is _pairs_plain:
            value = _JSON_DECODE_PLAIN(text)
        else:
            value = json.loads(text, object_pairs_hook=pairs, parse_constant=_reject_constant)
    except FrameError:
        raise
    except (ValueError, RecursionError) as error:
        raise FrameError("json") from error
    if "-0" in text and _has_negative_zero_candidate(text):
        # -0 written as an integer decodes to 0. Parse again with a callback to tell it apart
        # from the same characters in a string; this is rare, so the usual path stays fast.
        try:
            json.loads(text, parse_int=_integer, parse_constant=_reject_constant)
        except RecursionError as error:  # pragma: no cover - the first parse succeeded
            raise FrameError("json") from error
    # json.loads joins escaped surrogate pairs and the UTF-8 decoder refuses encoded surrogates,
    # so a surrogate left in a decoded string comes from an unpaired escape.
    if "\\u" in text and _SURROGATE_ESCAPE.search(text) and _has_surrogate(value):
        raise FrameError("unpaired surrogate")
    return value


def loads(data: bytes | bytearray | memoryview | str) -> Any:
    """Parse one JSON document with the rules of section 4, for example a contract (section 11).
    Arrays of section 5 are not bound: an `ncp.array` member stays a plain object."""
    if isinstance(data, str):
        text = data
    else:
        try:
            text = str(memoryview(data), "utf-8")
        except UnicodeDecodeError as error:
            raise FrameError("the document is not UTF-8") from error

    value = _parse(text, _pairs_plain)
    _check_decoded(value)
    return value


def decode(
    frame: bytes | bytearray | memoryview, bound: int, *, check_digest: bool = True, key: bytes | None = None
) -> Decoded:
    """Check and decode one complete frame. Raise FrameError for a bad frame.

    With `key`, the digest field must be the HMAC-SHA-256 of the frame (section 13.2).
    With `check_digest=False`, the decoder does not compare the digest field with the frame
    bytes, and the identity is the digest field as received. Use it only on a pipe pair or a Unix
    domain socket with no other program between the two endpoints (spec section 3, rule 5), and
    never with a key.
    """
    if key is not None:
        key = check_key(key)
        if not check_digest:
            raise ValueError("an authenticated session always compares digests (section 13.2)")
    if type(frame) is bytes:
        total_len = len(frame)
        if total_len < HEADER_BYTES:
            raise FrameError("short header")
        magic, json_length, attachment_length = _HEADER_UNPACK(frame)
        if magic != MAGIC:
            raise FrameError("magic")
        if json_length < 4 or (HEADER_BYTES + json_length) % 8:
            raise FrameError("json region length")
        if json_length > MAX_JSON:
            raise FrameError("the JSON region exceeds 1 MiB")
        expected_len = OVERHEAD + json_length + attachment_length
        if expected_len > bound:
            raise FrameError("frame exceeds the bound")
        if total_len != expected_len:
            raise FrameError("frame length")
        end = HEADER_BYTES + json_length + attachment_length
        if check_digest:
            if key is None:
                computed = _SHA256(frame[:end]).digest()
            else:
                computed = hmac.digest(key, frame[:end], "sha256")
            if not _COMPARE_DIGEST(computed, frame[end:]):
                raise FrameError("digest" if key is None else "authentication code")
        else:
            computed = frame[end:]
        text = _json_text_bytes(frame[HEADER_BYTES : HEADER_BYTES + json_length])
    else:
        view = memoryview(frame)
        rest = remaining_length(view, bound)
        if len(view) != HEADER_BYTES + rest:
            raise FrameError("frame length")
        _, json_length, attachment_length = _HEADER_UNPACK(view)
        end = HEADER_BYTES + json_length + attachment_length
        if check_digest:
            digest = _digest(key)
            digest.update(view[:end])
            computed = digest.digest()
            if not _COMPARE_DIGEST(computed, view[end:]):
                raise FrameError("digest" if key is None else "authentication code")
        else:
            computed = bytes(view[end:])
        text = _json_text(view[HEADER_BYTES : HEADER_BYTES + json_length])

    if '"ncp.array"' not in text and "\\u" not in text:
        message = _parse(text, _pairs_plain)
        if type(message) is not dict:
            raise FrameError("json value is not an object")
        _check_decoded(message)
        if attachment_length == 0 and "att" not in message:
            return Decoded(message, [], computed.hex(), frame)
        arrays_found: list[Array] = []
    else:
        arrays_found = []

        def pairs(items: list[tuple[str, Any]]) -> Any:
            result = dict(items)
            if len(result) != len(items):
                raise FrameError("duplicate member name")
            if ARRAY_KEY in result:
                if len(result) != 1:
                    raise FrameError("array object with other members")
                spec = result[ARRAY_KEY]
                if type(spec) is not dict or spec.keys() != _ARRAY_SPEC_KEYS:
                    raise FrameError("array members")
                shape = spec["shape"]
                if type(shape) is not list:
                    raise FrameError("array shape")
                if len(shape) > MAX_RANK:
                    raise FrameError("array rank")
                placeholder = Array.__new__(Array)
                placeholder.dtype, placeholder.shape, placeholder._index = spec["dtype"], tuple(shape), spec["att"]
                arrays_found.append(placeholder)
                return placeholder
            return result

        message = _parse(text, pairs)
        if type(message) is not dict:
            raise FrameError("json value is not an object")
        _check_decoded(message)

    region = memoryview(frame)[HEADER_BYTES + json_length : end]
    arrays = _bind_arrays(message, arrays_found, region, attachment_length)
    return Decoded(message, arrays, computed.hex(), frame)


def _check_decoded(message: Any) -> None:
    """The rules of section 4 that json.loads does not check: integer magnitude, finite numbers,
    and nesting depth, counting the three levels of each array reference."""
    kind = type(message)
    if kind is not dict and kind is not list:
        if kind is int and not -MAX_INTEGER <= message <= MAX_INTEGER:
            raise FrameError("integer magnitude")
        if kind is float and not math.isfinite(message):
            raise FrameError("number outside the binary64 range")
        return
    isfinite = math.isfinite
    dict_t, list_t, int_t, float_t, str_t, array_t = dict, list, int, float, str, Array
    max_int, min_int, max_depth = MAX_INTEGER, -MAX_INTEGER, MAX_DEPTH
    stack: list[tuple[Any, int]] | None = None
    # Depth 1 inline (avoids allocating a stack list for flat JSON objects/bodies).
    for child in message.values() if kind is dict_t else message:
        ck = type(child)
        if ck is str_t or child is None or ck is bool:
            continue
        if ck is int_t:
            if not min_int <= child <= max_int:
                raise FrameError("integer magnitude")
        elif ck is float_t:
            if not isfinite(child):
                raise FrameError("number outside the binary64 range")
        elif ck is dict_t or ck is list_t:
            # Depth 2 inline for shallow bodies.
            for gc in child.values() if ck is dict_t else child:
                gk = type(gc)
                if gk is str_t or gc is None or gk is bool:
                    continue
                if gk is int_t:
                    if not min_int <= gc <= max_int:
                        raise FrameError("integer magnitude")
                elif gk is float_t:
                    if not isfinite(gc):
                        raise FrameError("number outside the binary64 range")
                elif gk is dict_t or gk is list_t:
                    if stack is None:
                        stack = [(gc, 3)]
                    else:
                        stack.append((gc, 3))
                elif gk is array_t and 5 > max_depth:
                    raise FrameError("nesting depth")
        elif ck is array_t and 4 > max_depth:
            raise FrameError("nesting depth")
    if stack is None:
        return
    pop, append = stack.pop, stack.append
    while stack:
        item, depth = pop()
        if depth > max_depth:
            raise FrameError("nesting depth")
        next_depth = depth + 1
        for child in item.values() if type(item) is dict_t else item:
            ck = type(child)
            if ck is str_t or child is None or ck is bool:
                continue
            if ck is int_t:
                if not min_int <= child <= max_int:
                    raise FrameError("integer magnitude")
            elif ck is float_t:
                if not isfinite(child):
                    raise FrameError("number outside the binary64 range")
            elif ck is dict_t or ck is list_t:
                append((child, next_depth))
            elif ck is array_t and depth + 3 > max_depth:
                raise FrameError("nesting depth")


def _has_surrogate(value: Any) -> bool:
    stack = [value]
    while stack:
        item = stack.pop()
        kind = type(item)
        if kind is str:
            if _SURROGATE.search(item):
                return True
        elif kind is dict:
            stack.extend(item.keys())
            stack.extend(item.values())
        elif kind is list:
            stack.extend(item)
    return False


def _bind_arrays(
    message: dict[str, Any], placeholders: list[Array], region: memoryview, attachment_length: int
) -> list[Array]:
    if "att" not in message:
        lengths: list[int] = []
    else:
        lengths = message["att"]
        if (
            type(lengths) is not list
            or len(lengths) > MAX_ATTACHMENTS
            or not all(type(n) is int and n >= 0 for n in lengths)
        ):
            raise FrameError("att")
    if not lengths:
        if attachment_length or placeholders:
            raise FrameError("attachments without att")
        return []
    offsets = []
    offset = 0
    for index, length in enumerate(lengths):
        if index and offset % 8:
            pad = 8 - offset % 8
            if region[offset : offset + pad] != _ZEROS[:pad]:
                raise FrameError("nonzero attachment padding")
            offset += pad
        offsets.append(offset)
        offset += length
    if offset != attachment_length:
        raise FrameError("attachment region length")
    bound: list[Array | None] = [None] * len(lengths)
    for placeholder in placeholders:
        index = placeholder._index
        if type(index) is not int or not 0 <= index < len(lengths) or bound[index] is not None:
            raise FrameError("array attachment index")
        real = Array(placeholder.dtype, placeholder.shape, region[offsets[index] : offsets[index] + lengths[index]])
        placeholder.dtype, placeholder.shape, placeholder.data = real.dtype, real.shape, real.data
        bound[index] = placeholder
    if any(item is None for item in bound):
        raise FrameError("attachment without array")
    return bound  # type: ignore[return-value]
