"""AutoCount Item Group codes for Pospal categories.

AutoCount keeps only the first 8 characters of an Item Group and says nothing
when it cuts one (tested on 2.2: CNY12345678901234567890 became CNY12345).
"Fresh - Meat" and "Fresh - Vegetables" would both end up as "Fresh - " and
share one set of posting accounts, so every category gets its own short code.

Codes are saved per merchant: the same category must get the same code on every
export, or a re-import would move its items to another group.
"""
from __future__ import annotations

import json
import os
import re
import threading
from typing import Iterable

CODE_MAX   = 8
NAME_MAX   = 200
MAX_GROUPS = 2000

_lock = threading.Lock()


class GroupCodeError(ValueError):
    """A code the merchant has to correct; the message is shown on the page."""


def text_len(s: str) -> int:
    """Length as AutoCount (and the browser) count it: UTF-16 units."""
    return len(s.encode('utf-16-le')) // 2


def _cut(s: str, n: int) -> str:
    while text_len(s) > n:
        s = s[:-1]
    return s


def _suggest(name: str, taken: set[str]) -> str:
    """A code for `name` that is not in `taken` (upper-case codes)."""
    base = ''.join(re.findall(r'\w+', name)).upper() or 'GROUP'
    code, n = _cut(base, CODE_MAX), 2
    while code.upper() in taken:
        code = _cut(base, CODE_MAX - len(str(n))) + str(n)
        n += 1
    return code


def assign_codes(names: Iterable[str], saved: dict[str, str] | None = None) -> dict[str, str]:
    """{category: code} for `names`, with no two codes alike (ignoring case).

    Saved codes win, then names that already fit are kept as they are, and only
    the rest get a generated code.
    """
    saved = saved or {}
    names = list(dict.fromkeys(names))
    codes = {n: saved[n] for n in names if n in saved}
    taken = {c.upper() for c in saved.values()}
    for n in names:
        if n not in codes and text_len(n) <= CODE_MAX and n.upper() not in taken:
            codes = {**codes, n: n}
            taken = taken | {n.upper()}
    for n in names:
        if n not in codes:
            code  = _suggest(n, taken)
            codes = {**codes, n: code}
            taken = taken | {code.upper()}
    return {n: codes[n] for n in names}


def validate_codes(codes: object) -> dict[str, str]:
    """Cleaned copy of the {category: code} posted by the page, or raise."""
    if not isinstance(codes, dict) or not codes:
        raise GroupCodeError('No item group codes received')
    if len(codes) > MAX_GROUPS:
        raise GroupCodeError(f'Too many categories (max {MAX_GROUPS})')
    clean, seen = {}, {}
    for name, code in codes.items():
        if not name or len(name) > NAME_MAX or not isinstance(code, str):
            raise GroupCodeError('Invalid category')
        code = code.strip()
        if not code:
            raise GroupCodeError(f'"{name}": code is blank')
        if text_len(code) > CODE_MAX:
            raise GroupCodeError(f'"{name}": code "{code}" is longer than {CODE_MAX} characters')
        if code.startswith('=') or not code.isprintable():
            raise GroupCodeError(f'"{name}": code "{code}" has characters that cannot be used')
        if code.upper() in seen:
            raise GroupCodeError(f'"{name}" and "{seen[code.upper()]}" have the same code {code}')
        seen[code.upper()] = name
        clean[name] = code
    return clean


def _path(data_dir: str, mid: str) -> str:
    return os.path.join(data_dir, f'item_groups_{mid}.json')


def load_codes(data_dir: str, mid: str) -> dict[str, str]:
    """Saved codes. An unreadable file raises: carrying on without it would
    hand out new codes and split the merchant's groups in AutoCount."""
    try:
        with open(_path(data_dir, mid), encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_codes(data_dir: str, mid: str, codes: object) -> dict[str, str]:
    """Validate and merge into the saved codes. A category that is not in this
    export keeps its code, unless the merchant has just given it to another."""
    clean = validate_codes(codes)
    used  = {c.upper() for c in clean.values()}
    with _lock:
        kept   = {n: c for n, c in load_codes(data_dir, mid).items()
                  if n not in clean and c.upper() not in used}
        merged = {**kept, **clean}
        tmp = _path(data_dir, mid) + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _path(data_dir, mid))   # atomic, like merchants.json
    return merged
