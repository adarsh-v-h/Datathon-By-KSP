"""
Token-Oriented Object Notation (TOON) Encoder Engine.
High-performance single-pass tabular encoder designed for LLM prompts.
Accelerated with native C compiled binary library (native_toon.so).
"""

import os
import ctypes
import sys
import orjson

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SO_PATH = os.path.join(_THIS_DIR, "native_toon", "native_toon.so")

_native_toon_lib = None
if os.path.exists(_SO_PATH):
    try:
        _native_toon_lib = ctypes.CDLL(_SO_PATH)
        _native_toon_lib.encode_toon_tabular_c.argtypes = [
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_char_p),
            ctypes.POINTER(ctypes.c_char_p),
        ]
        _native_toon_lib.encode_toon_tabular_c.restype = ctypes.c_void_p
        _native_toon_lib.free_toon_string_c.argtypes = [ctypes.c_void_p]
        _native_toon_lib.free_toon_string_c.restype = None

    except Exception as e:
        print(f"[FALLBACK] C++ Native TOON Accelerator: Could not load native_toon.so ({e}). Falling back to pure Python TOON encoder implementation.", file=sys.stderr)
        _native_toon_lib = None



def encode_to_toon(data: list[dict] | dict | str, name: str = "records") -> str:
    """
    Encode structured data (list of dicts, single dict, or JSON string) into TOON format.
    Uses compiled C binary shared library (`native_toon.so`) for native execution.
    """
    if isinstance(data, str):
        data_str = data.strip()
        if not data_str:
            return f"{name}[0]: empty"
        try:
            data = orjson.loads(data_str)
        except Exception:
            return data_str

    if isinstance(data, dict):
        data = [data]

    if not isinstance(data, list) or not data:
        return f"{name}[0]: empty"

    dict_rows = [r for r in data if isinstance(r, dict)]
    if not dict_rows:
        return f"{name}[0]: empty"

    headers: list[str] = []
    seen_headers: set[str] = set()
    for r in dict_rows:
        for k in r.keys():
            if k not in seen_headers:
                headers.append(k)
                seen_headers.add(k)

    if not headers:
        return f"{name}[0]: empty"

    num_rows = len(dict_rows)
    num_cols = len(headers)

    if _native_toon_lib:
        c_headers = (ctypes.c_char_p * num_cols)()
        for j, h in enumerate(headers):
            c_headers[j] = h.encode("utf-8")

        c_values = (ctypes.c_char_p * (num_rows * num_cols))()
        
        idx = 0
        for r in dict_rows:
            for h in headers:
                v = r.get(h)
                if v is None:
                    c_values[idx] = None
                elif isinstance(v, bool):
                    c_values[idx] = b"true" if v else b"false"
                elif isinstance(v, (int, float)):
                    c_values[idx] = str(v).encode("utf-8")
                else:
                    c_values[idx] = str(v).encode("utf-8")
                idx += 1

        c_res_ptr = _native_toon_lib.encode_toon_tabular_c(
            name.encode("utf-8"),
            num_rows,
            num_cols,
            c_headers,
            c_values,
        )
        if c_res_ptr:
            result_str = ctypes.string_at(c_res_ptr).decode("utf-8")
            _native_toon_lib.free_toon_string_c(c_res_ptr)
            return result_str

    # Pure Python execution fallback
    header_str = ",".join(headers)
    lines: list[str] = [f"{name}[{num_rows}]{{{header_str}}}:"]

    for row in dict_rows:
        vals: list[str] = []
        for h in headers:
            v = row.get(h)
            if v is None:
                vals.append("")
                continue
            
            if isinstance(v, bool):
                vals.append("true" if v else "false")
                continue

            if isinstance(v, (int, float)):
                vals.append(str(v))
                continue

            v_str = str(v)
            if "," in v_str or '"' in v_str or "\n" in v_str:
                escaped = v_str.replace('"', '\\"').replace("\n", "\\n")
                vals.append(f'"{escaped}"')
            else:
                vals.append(v_str)

        lines.append(",".join(vals))

    return "\n".join(lines)
