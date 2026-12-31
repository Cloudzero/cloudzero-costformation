# SPDX-FileCopyrightText: Copyright (c) CloudZero, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import json
import re
from abc import ABC, abstractmethod
from typing import Any

# Production CFDL special-character set — each char in the
# "from" string is translated to '-'. Mirrors the production CFDL
# normalization character set exactly. NOTE: characters not in this set (e.g. '@', '?',
# '+', '|') are *preserved* — production CFDL does not regex-substitute all
# non-alphanumeric runs, only this specific set.
NORMALIZATION_CHARS_FROM = " .,/#!$%^&*;:=_`~()'"
_NORMALIZATION_TRANSLATE = str.maketrans(NORMALIZATION_CHARS_FROM, '-' * len(NORMALIZATION_CHARS_FROM))


class Transform(ABC):
    """Base class for value transforms"""

    @abstractmethod
    def apply(self, value: str) -> str | None:
        """Apply transform to a value. ``None`` means the result has no value."""

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """Convert transform to YAML-ready dictionary"""


class Lower(Transform):
    """Convert value to lowercase"""

    def apply(self, value: str) -> str:
        return value.lower()

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Lower'}


class Upper(Transform):
    """Convert value to uppercase"""

    def apply(self, value: str) -> str:
        return value.upper()

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Upper'}


class Split(Transform):
    """Split value by delimiter and extract element at index.

    Mirrors production CFDL's Snowflake-backed ``SPLIT_PART`` semantics:

    - **1-based indexing**: ``index=1`` is the first field, ``index=2`` the second, etc.
    - ``index=0`` is treated as ``index=1`` (Snowflake compatibility).
    - **Negative indexes count from the end**: ``index=-1`` is the last field.
    - **Out of range returns ``''``** — which downstream rules treat as no-value
      (matching production's ``NULLIF(SPLIT_PART(...), '')`` wrapper).
    - With ``maxsplit``, a negative index is always out of range.

    Attributes:
        delimiter: String to split on
        index: 1-based index of element to extract after splitting
        maxsplit: Optional maximum number of splits to perform
    """

    def __init__(self, delimiter: str, index: int, maxsplit: int | None = None):
        self.delimiter = delimiter
        self.index = index
        self.maxsplit = maxsplit

    def apply(self, value: str) -> str:
        if self.maxsplit is not None:
            parts = value.split(self.delimiter, self.maxsplit)
        else:
            parts = value.split(self.delimiter)

        if self.index == 0:
            return parts[0]
        if self.index > 0:
            return parts[self.index - 1] if self.index <= len(parts) else ''
        if self.maxsplit is not None:
            return ''
        return parts[self.index] if -self.index <= len(parts) else ''

    def to_dict(self) -> dict[str, Any]:
        result = {'Type': 'Split', 'Delimiter': self.delimiter, 'Index': self.index}
        if self.maxsplit is not None:
            result['Maxsplit'] = self.maxsplit
        return result


# A word is a run of characters other than whitespace and this punctuation. Digits and
# apostrophes are part of a word, unlike in ``str.title()``.
_TITLE_WORD = re.compile(r'[^\s!?@"^#$&~_,.:;+\-*%/|\\\[\](){}<>]+')


class Title(Transform):
    """Capitalize the first character of each word and lowercase the rest.

    Mirrors Snowflake ``INITCAP``: words are separated by whitespace and punctuation,
    but not by digits or apostrophes (``it's 3com`` becomes ``It's 3com``).
    """

    def apply(self, value: str) -> str:
        return _TITLE_WORD.sub(lambda word: word[0][0].upper() + word[0][1:].lower(), value)

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Title'}


# Production CFDL Trim is Snowflake ``TRIM(input, ' \t')`` — strips ONLY space
# and tab at the boundaries, not all whitespace. Mirror that here so newlines /
# vertical tab / form feed / carriage return at edges are preserved.
_TRIM_CHARS = ' \t'


class Trim(Transform):
    """Remove leading and trailing space and tab characters.

    Mirrors production ``TRIM(input, ' \\t')``. Other whitespace (newline,
    carriage return, form feed, vertical tab) at the boundary is preserved.
    """

    def apply(self, value: str) -> str:
        return value.strip(_TRIM_CHARS)

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Trim'}


class Clean(Transform):
    """Translate the CFDL special-char set to ``-`` and trim space/tab.

    Mirrors production CFDL ``Clean``: special-char translation, then trim.
    Characters NOT in :data:`NORMALIZATION_CHARS_FROM` are preserved verbatim.
    """

    def apply(self, value: str) -> str:
        return value.translate(_NORMALIZATION_TRANSLATE).strip(_TRIM_CHARS)

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Clean'}


class Normalize(Transform):
    """Translate special chars to ``-``, lowercase, trim space/tab.

    Mirrors production CFDL ``Normalize``: special-char translation,
    then lowercase, then trim. Characters NOT in
    :data:`NORMALIZATION_CHARS_FROM` are preserved verbatim. Leading and
    trailing dashes (created by edge-of-string special chars) are *not*
    stripped — only space and tab are stripped at the boundary.
    """

    def apply(self, value: str) -> str:
        return value.translate(_NORMALIZATION_TRANSLATE).lower().strip(_TRIM_CHARS)

    def to_dict(self) -> dict[str, Any]:
        return {'Type': 'Normalize'}


_LOOKUP_NAME = r'[A-Za-z_][A-Za-z0-9_$]*|"[^"]+"'
_LOOKUP_SUBSCRIPT = r"""\[(?:\d+|"[^"]+"|'[^']+')\]"""
_LOOKUP_PATH = re.compile(f'(?:{_LOOKUP_NAME}|{_LOOKUP_SUBSCRIPT})(?:[.:](?:{_LOOKUP_NAME})|{_LOOKUP_SUBSCRIPT})*')
_LOOKUP_STEP = re.compile(f'{_LOOKUP_SUBSCRIPT}|{_LOOKUP_NAME}')


def _parse_lookup_path(path: str) -> list[str | int]:
    """Split a Lookup path into object keys (``str``) and array indexes (``int``)."""
    if not _LOOKUP_PATH.fullmatch(path):
        raise ValueError(
            f'Lookup path {path!r} cannot be evaluated. Quote names that contain special characters, '
            'for example meta."a/b", or use key for a top-level field.'
        )
    steps: list[str | int] = []
    for step in _LOOKUP_STEP.findall(path):
        if step.startswith('['):
            step = step[1:-1]
        if step.isdigit():
            steps.append(int(step))
        else:
            steps.append(step[1:-1] if step[0] in '"\'' else step)
    return steps


def _json_value_to_text(value: Any) -> str | None:
    """Return a parsed JSON value as the text CostFormation compares, or None for JSON null."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class Lookup(Transform):
    """Extract a field from a value that holds JSON text.

    Specify exactly one of ``key`` and ``path``. :meth:`apply` returns the field as text,
    so the number ``123`` becomes ``'123'``. It returns ``None`` (no value) when the value
    is not valid JSON, the field does not exist, or the field is JSON null.

    Attributes:
        key: Literal name of a top-level field. ``.``, ``:`` and ``[`` have no special meaning.
        path: Path to a nested field, such as ``metadata.team`` or ``items[0].name``.
    """

    def __init__(self, key: str | None = None, path: str | None = None):
        if (key is None) == (path is None):
            raise ValueError('Lookup requires exactly one of key or path')
        self.key = key
        self.path = path

    def apply(self, value: str) -> str | None:
        steps: list[str | int] = _parse_lookup_path(self.path) if self.path is not None else [self.key or '']
        try:
            field = json.loads(value)
        except (json.JSONDecodeError, TypeError, RecursionError):
            return None
        for step in steps:
            if isinstance(step, str) and isinstance(field, dict):
                field = field.get(step)
            elif isinstance(step, int) and isinstance(field, list) and step < len(field):
                field = field[step]
            else:
                return None
        return _json_value_to_text(field)

    def to_dict(self) -> dict[str, Any]:
        if self.path is not None:
            return {'Type': 'Lookup', 'Path': self.path}
        return {'Type': 'Lookup', 'Key': self.key}


def apply_transforms(value: str | None, transforms: list[Transform]) -> str | None:
    """Apply ``transforms`` in order; ``None`` means the result has no value.

    A :class:`Split` that finds nothing has no value, and neither does anything computed from it.
    """
    for transform in transforms:
        if value is None:
            return None
        value = transform.apply(value)
        if isinstance(transform, Split) and value == '':
            return None
    return value
