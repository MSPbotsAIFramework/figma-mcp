"""Paging rules for the generated read tools: pages stay at 50 rows, whole lists are sliced here with limit/offset,
and a cut answer says how to read on."""
import json
import re
from urllib.parse import parse_qs, urlparse

from .generated import error_envelope, render
from .generated_ops import LOCAL_PAGED

MAX_PAGE = 50
_NEXT_KEYS = re.compile(r"^(next_?(page_?)?(cursor|token)|(page|cursor)_?token|next_?page_?cursor|after)$", re.IGNORECASE)


def _int(v, default):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) else default


async def guard(op, kw, client):
    """Refuse an oversized page before anything is sent."""
    for name in ("page_size", "limit"):
        size = _int(kw.get(name), None)
        if size is not None and size > MAX_PAGE:
            how = "read the next page with the cursor" if name == "page_size" else "read on with offset"
            return error_envelope("invalid_argument", f"{name} must be {MAX_PAGE} or less; {how}.")
        if size is not None and size < 1:
            return error_envelope("invalid_argument", f"{name} must be at least 1.")
    off = _int(kw.get("offset"), None)
    if off is not None and off < 0:
        return error_envelope("invalid_argument", "offset must be 0 or more.")
    return None


def _cursor_from(value):
    """A cursor string, or the after/before value of a page URL."""
    if isinstance(value, str) and value:
        if value.startswith("http"):
            q = parse_qs(urlparse(value).query)
            for k in ("after", "cursor", "page_token"):
                if q.get(k):
                    return q[k][0]
            return None
        return value
    return None


def _raw_cursor(data):
    """The next-page cursor of the raw reply (before it is slimmed): meta.cursor.after, pagination.next_page, cursor."""
    if not isinstance(data, dict):
        return None
    meta = data.get("meta")
    cur = meta.get("cursor") if isinstance(meta, dict) else None
    if isinstance(cur, dict) and cur.get("after") not in (None, ""):
        return str(cur["after"])
    pag = data.get("pagination")
    if isinstance(pag, dict):
        got = _cursor_from(pag.get("next_page"))
        if got:
            return got
    if data.get("next_page") is True and isinstance(data.get("cursor"), str) and data["cursor"]:
        return data["cursor"]
    for k, v in data.items():
        if _NEXT_KEYS.match(str(k)) and isinstance(v, str) and v:
            return v
    return None


def _holder(data, key):
    """(container, key) of the rows to slice: a named key, else the first list at top level or under meta."""
    if not isinstance(data, dict):
        return None
    for box in (data, data.get("meta")):
        if isinstance(box, dict):
            if key and isinstance(box.get(key), (list, dict)):
                return box, key
            if not key:
                for k, v in box.items():
                    if isinstance(v, list) and v:
                        return box, k
    return None


def _slice(op, kw, data):
    """Apply limit/offset to a whole list the API returned in one piece. Returns (data, next_offset or None)."""
    limit = min(_int(kw.get("limit"), MAX_PAGE), MAX_PAGE)
    offset = max(_int(kw.get("offset"), 0), 0)
    found = _holder(data, LOCAL_PAGED[op["name"]])
    if not found:
        return data, None
    box, k = found
    rows = box[k]
    if isinstance(rows, dict):
        keys = list(rows)
        part, more = {x: rows[x] for x in keys[offset:offset + limit]}, len(keys) > offset + limit
    else:
        part, more = rows[offset:offset + limit], len(rows) > offset + limit
    box[k] = part
    return data, (offset + limit if more else None)


def shape(op, kw, data):
    """Render like the default; slice whole lists, and when rows or characters were cut, say how to get the rest."""
    next_offset = None
    if op["name"] in LOCAL_PAGED:
        data, next_offset = _slice(op, kw, data)
    cursor = _raw_cursor(data)
    text = render(data, frozenset(p["py"] for p in op["params"]))
    try:
        body = json.loads(text)
    except ValueError:
        return text
    chars = isinstance(body, dict) and body.get("truncated") is True and "partial" in body
    cut = (not chars) and '"_truncated"' in text
    names = {p["py"] for p in op["params"]}
    hints = []
    if isinstance(body, dict) and not chars:
        if next_offset is not None:
            body["next_offset"] = next_offset
            hints.append(f"More rows exist. Repeat the call with offset={next_offset} (same limit).")
        if cursor:
            body["next_cursor"] = cursor
            name = "after" if "after" in names else "cursor" if "cursor" in names else None
            if name:
                hints.append(f"More rows exist. Repeat the call with {name} set to next_cursor.")
    if chars or cut:
        if "page_size" in names:
            hints.append(f"Rows were cut. Repeat the call with page_size={MAX_PAGE} or less, then read the next page with next_cursor.")
        elif "limit" in names:
            hints.append(f"Rows were cut. Use limit={MAX_PAGE} or less and read on with offset.")
        elif "depth" in names:
            hints.append("The answer was cut. Pass ids for the nodes you need, or lower depth.")
        else:
            hints.append("The answer was cut. Narrow it with the filters this tool offers (dates, group_by, ids).")
    if not hints:
        return render(data, frozenset(p["py"] for p in op["params"])) if not isinstance(body, dict) else json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    return json.dumps({"next_page": " ".join(hints), "result": body}, ensure_ascii=False, separators=(",", ":"))
