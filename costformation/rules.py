# SPDX-FileCopyrightText: Copyright (c) CloudZero, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import copy
import re
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, Union

from costformation._source_info import _SourceInfoBase, _SourceInfoBlock, _transform_sources
from costformation.conditions import Condition, _ValueCondition
from costformation.transforms import _NORMALIZATION_TRANSLATE, Normalize, Transform

if TYPE_CHECKING:
    from costformation.dimensions import Dimension


_METADATA_VALUE = re.compile(r'[A-Za-z0-9 -]+')


def _check_metadata_values(values: list[str | dict[str, list[str]]]) -> None:
    """Raise if any name or search term has characters CloudZero does not accept."""
    for value in values:
        terms = [value] if isinstance(value, str) else [term for name in value for term in (name, *value[name])]
        for term in terms:
            if not _METADATA_VALUE.fullmatch(term):
                raise ValueError(f'MetadataRule value {term!r} is not valid; use only letters, numbers, spaces and dashes')


def _normalize_metadata_search_value(value: str) -> str:
    """Production CFDL search-value normalization: lowercase + char-translate.

    Mirrors the production CFDL search-value normalization exactly — applies
    only `lower` + the special-char translate (no whitespace strip).
    """
    return value.lower().translate(_NORMALIZATION_TRANSLATE)


class _RuleMatch(NamedTuple):
    """A rule matched. ``name`` is None when the source that names the group has no value."""

    name: str | None


def _source_satisfying(
    conditions: list[Condition], data: dict[str, Any], sources: list['Dimension']
) -> tuple[bool, 'Dimension | None']:
    """Return whether any condition holds, and the source sourceless conditions read when it did.

    Conditions are ORed. Each is tried in full against each source, so with several sources
    one source has to satisfy the whole of a compound condition.
    """
    candidates: list[Dimension | None] = [*sources] or [None]
    for condition in conditions:
        for source in candidates:
            if condition.evaluate(data, source):
                return True, source
    return False, None


def _without_sourceless_transforms(condition: Condition) -> Condition:
    """Return ``condition`` without its transforms if it has no source."""
    if not isinstance(condition, _ValueCondition) or condition.transforms is None or condition.get_dependencies():
        return condition
    condition = copy.copy(condition)
    condition.transforms = None
    return condition


class Rule(_SourceInfoBase, ABC):
    """Abstract base class for CFDL rules.

    Concrete subclasses:

    - :class:`GroupRule` — static-name group (``Type: Group``)
    - :class:`GroupByRule` — dynamic-name group (``Type: GroupBy``)
    - :class:`MetadataRule` — substring-matching group (``Type: Metadata``)

    All rules share ``Source`` / ``Sources`` / ``CoalesceSources`` (inherited via
    :class:`_SourceInfoBase`). ``Transforms`` is added by :class:`GroupRule` and
    :class:`GroupByRule` only — Metadata rules do not support Transforms per CFDL.

    **Source resolution.** Rule-level ``source`` / ``sources`` always overrides
    the dimension-level source (CFDL atomic-override semantics). The dimension's
    sources are supplied as a *fallback* and are only used when the rule has no
    source of its own. A sourceless condition holds if any of the sources satisfies
    it; with ``coalesce_sources`` only the first source with a value is read.

    **Transforms.** Rule-level ``transforms`` apply to the rule's sources, which
    sourceless conditions read. Conditions that name a source read it raw. A rule
    with ``transforms`` but no source of its own applies them to the dimension's
    sources in place of the dimension's transforms.
    """

    _TYPE: str = ''

    @abstractmethod
    def evaluate(self, data: dict[str, Any], dim_source: 'Dimension | None') -> str | None:
        """Evaluate this rule against ``data``.

        Returns the produced group name on match, otherwise ``None``.
        ``dim_source`` is the dimension-level source used as a fallback when
        the rule has no source and a sourceless condition needs one.
        """

    def _match(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        """Return the match, or None if evaluation should go on to the next rule.

        Calls ``evaluate`` with each dimension-level source until one gives a name, so rule
        types defined outside the library only need the public methods.
        """
        sources: list[Dimension | None] = [*dim_sources] or [None]
        for source in sources:
            name = self.evaluate(data, source)
            if name is not None:
                return _RuleMatch(name)
        return None

    @abstractmethod
    def to_dict(self) -> dict[str, Any]:
        """Serialize this rule to a YAML-ready dictionary."""

    def get_dependencies(self) -> list['Dimension']:
        """Return Dimension instances this rule reads during evaluation.

        Default implementation returns just the source dependencies; subclasses
        extend with condition dependencies.
        """
        return self._source_dependencies()


class _BuiltInRule(Rule):
    """Base for the library's own rules, which see all the dimension-level sources at once."""

    def evaluate(self, data: dict[str, Any], dim_source: 'Dimension | None') -> str | None:
        match = self._match_sources(data, [dim_source] if dim_source is not None else [])
        return match.name if match is not None else None

    def _match(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        if type(self).evaluate is not _BuiltInRule.evaluate:  # a subclass overrides it
            return super()._match(data, dim_sources)
        return self._match_sources(data, dim_sources)

    @abstractmethod
    def _match_sources(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        """Return the match, or None if evaluation should go on to the next rule."""


class GroupRule(_SourceInfoBlock, _BuiltInRule):
    """Static-name group rule (CFDL ``Type: Group``).

    Matches a single condition and produces a fixed group name when it fires.

    Attributes:
        name: Output group name returned when ``condition`` matches.
        condition: The condition that triggers this rule.
        source: Optional single-source override (overrides dimension source for sourceless conditions).
        sources: Optional multi-source override; a sourceless condition holds if any source satisfies it.
        coalesce_sources: Read only the first source that has a value.
        transforms: Transforms applied to the rule's source value, which sourceless
            conditions read. If the rule has no source of its own, they replace the
            dimension's transforms; an empty list removes them, and None keeps them.
    """

    _TYPE = 'Group'

    def __init__(
        self,
        name: str,
        condition: Condition,
        *,
        source: Optional['Dimension'] = None,
        sources: list['Dimension'] | None = None,
        coalesce_sources: bool = False,
        transforms: list[Transform] | None = None,
    ):
        self._set_source_info(
            source=source,
            sources=sources,
            coalesce_sources=coalesce_sources,
            transforms=transforms,
        )
        self._transforms_given = transforms is not None
        self.name = name
        self.condition = condition
        self._check_group_name_source(self)

    @property
    def _has_own_transforms(self) -> bool:
        # ``transforms`` is [] both when omitted and when given as []. It can also be filled in later.
        return self._transforms_given or bool(self.transforms)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {'Type': self._TYPE}
        if self.name:
            result['Name'] = self.name
        result.update(self._source_info_dict())
        if self._has_own_transforms:
            result['Transforms'] = [t.to_dict() for t in self.transforms]
        result['Conditions'] = self.condition.to_conditions_list()
        return result

    def _check_group_name_source(self, level: _SourceInfoBase) -> None:
        """Raise if this rule has no name and ``level``, whose sources it reads, has several."""
        if not self.name and level._reads_several_sources():
            raise ValueError(
                'A GroupRule without a name takes its name from its source, so it cannot read several sources. '
                'Set coalesce_sources=True, give the rule a name, or use one source.'
            )

    def _match_sources(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        """Match when the condition holds.

        Sourceless conditions read the rule's sources with its transforms applied,
        while conditions that name a source read it raw. A rule without a source of
        its own reads ``dim_sources``, and any transforms it has replace the
        dimension's.

        When ``self.name`` is non-empty, that's the produced name. When ``self.name`` is
        empty, the rule produces the (possibly transformed) source value as a dynamic
        name — a CFDL convention used to fold "GroupBy with a gating condition" into a
        single Group rule. The rule still matches if that source has no value.
        """
        if self._source_dependencies():
            data, sources = self._read_sources(data, 'rule', self.transforms)
        elif self._has_own_transforms:
            untransformed = [source._untransformed() for source in dim_sources]
            data, sources = _transform_sources(data, untransformed, 'rule', self.transforms)
        else:
            sources = dim_sources
        matched, source = _source_satisfying([self.condition], data, sources)
        if not matched:
            return None
        if self.name:
            return _RuleMatch(self.name)
        return _RuleMatch(source._read(data)) if source is not None else None

    def get_dependencies(self) -> list['Dimension']:
        return self._source_dependencies() + self.condition.get_dependencies()


class GroupByRule(_SourceInfoBlock, _BuiltInRule):
    """Dynamic-name group rule (CFDL ``Type: GroupBy``).

    Produces one group per distinct value of the source dimension(s).

    Attributes:
        source: Single dimension or list of dimensions to group by. With a list,
            CFDL emits ``Source: [...]`` for use with ``Format: '{0} - {1}'``.
        sources: Alternative to ``source``. Without ``coalesce_sources`` the values are joined, as with a list.
        coalesce_sources: Read only the first source that has a value.
        transforms: Optional transforms applied to source values. Sourceless gating
            conditions read the sources with these transforms applied.
        conditions: Optional gating conditions; the rule produces no group unless at least
            one holds. Combine with ``&`` to require all of them.
        format: Optional format string applied to the produced group name.
    """

    _TYPE = 'GroupBy'

    def __init__(
        self,
        *,
        source: Union['Dimension', list['Dimension']] | None = None,
        sources: list['Dimension'] | None = None,
        coalesce_sources: bool = False,
        transforms: list[Transform] | None = None,
        conditions: list[Condition] | None = None,
        format: str | None = None,  # noqa: A002  (matches the CFDL YAML key name)
    ):
        if source is None and sources is None:
            raise ValueError('GroupByRule requires either source or sources')
        self._set_source_info(
            source=source,
            sources=sources,
            coalesce_sources=coalesce_sources,
            transforms=transforms,
        )
        self.conditions = conditions or []
        self.format = format

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {'Type': self._TYPE}
        result.update(self._source_info_dict())
        if self.conditions:
            result['Conditions'] = [c.to_dict() for c in self.conditions]
        if self.format:
            result['Format'] = self.format
        return result

    def _match_sources(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        """Match when every source has a value and, if there are conditions, at least one holds.

        Coalesced sources count as a single source. The default format joins the
        source values with a space.
        """
        data, sources = self._read_sources(data, 'rule', self.transforms)
        values = [source._read(data) for source in sources]
        if not values or any(value is None for value in values):
            return None
        if self.conditions and not _source_satisfying(self.conditions, data, sources)[0]:
            return None
        if len(values) == 1 and not self.format:
            return _RuleMatch(values[0])
        format_str = self.format or ' '.join('{' + str(i) + '}' for i in range(len(values)))
        return _RuleMatch(format_str.format(*values))

    def get_dependencies(self) -> list['Dimension']:
        refs = self._source_dependencies()
        for c in self.conditions:
            refs.extend(c.get_dependencies())
        return refs


class MetadataRule(_BuiltInRule):
    """Substring-matching group rule (CFDL ``Type: Metadata``).

    Searches one or more sources for substring matches against ``values``. Plain
    string entries match as substrings (return the matched substring); dict entries
    map an output name to a list of substrings (any match returns the output name).

    Per CFDL, MetadataRule does **not** support Transforms.

    Attributes:
        source: Single dimension or list of dimensions to search.
        sources: Alternative to ``source`` — list of dimensions emitted as ``Sources:``.
        coalesce_sources: Search only the first source that has a value.
        values: Patterns to match — strings or ``{output_name: [substring, ...]}`` dicts
            with one entry each. Later entries in the same dict have no effect.
        format: Optional format string applied to the matched name.
        conditions: Optional gating conditions; the rule produces no group unless at least
            one holds. Sourceless ones read the rule's sources with ``Normalize`` applied.
            Transforms on a sourceless condition are ignored, unless it is inside an
            ``And``, ``Or`` or ``Not``, where they replace ``Normalize``.
    """

    _TYPE = 'Metadata'

    def __init__(
        self,
        source: Union['Dimension', list['Dimension']] | None = None,
        values: list[str | dict[str, list[str]]] | None = None,
        *,
        sources: list['Dimension'] | None = None,
        coalesce_sources: bool = False,
        format: str | None = None,  # noqa: A002  (matches the CFDL YAML key name)
        conditions: list[Condition] | None = None,
    ):
        if values is None:
            raise ValueError('MetadataRule requires values')
        if source is None and sources is None:
            raise ValueError('MetadataRule requires either source or sources')
        self._set_source_info(
            source=source,
            sources=sources,
            coalesce_sources=coalesce_sources,
        )
        _check_metadata_values(values)
        self.values = values
        self.format = format
        self.conditions = conditions or []

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {'Type': self._TYPE}
        result.update(self._source_info_dict())
        if self.format:
            result['Format'] = self.format
        result['Values'] = self.values
        if self.conditions:
            result['Conditions'] = [c.to_dict() for c in self.conditions]
        return result

    def _match_sources(self, data: dict[str, Any], dim_sources: list['Dimension']) -> _RuleMatch | None:
        """Match on the first pattern that any source contains, if at least one condition holds.

        Iterates **patterns first** (matching production, which unrolls a Metadata
        rule into one Group rule per ``value_group`` in CASE order).
        """
        data, sources = self._read_sources(data, 'rule', [Normalize()])
        conditions = [_without_sourceless_transforms(condition) for condition in self.conditions]
        if conditions and not _source_satisfying(conditions, data, sources)[0]:
            return None

        normalized_sources = [value for source in sources if (value := source._read(data)) is not None]
        for value_pattern in self.values:
            output = self._match_pattern_against_sources(value_pattern, normalized_sources)
            if output is not None:
                return _RuleMatch(self.format.format(output) if self.format else output)

        return None

    def get_dependencies(self) -> list['Dimension']:
        refs = self._source_dependencies()
        for c in self.conditions:
            refs.extend(c.get_dependencies())
        return refs

    @staticmethod
    def _match_pattern_against_sources(
        value_pattern: 'str | dict[str, list[str]]', normalized_sources: list[str]
    ) -> str | None:
        """Return the unformatted output name if any source contains the pattern's terms."""
        if isinstance(value_pattern, str):
            term = _normalize_metadata_search_value(value_pattern)
            if any(term in src for src in normalized_sources):
                return value_pattern.strip('-')
            return None
        output_name, match_list = next(iter(value_pattern.items()))
        terms = [_normalize_metadata_search_value(term) for term in (output_name, *match_list)]
        if any(term in src for src in normalized_sources for term in terms):
            return output_name.strip('-')
        return None
