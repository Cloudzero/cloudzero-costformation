# SPDX-FileCopyrightText: Copyright (c) CloudZero, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Shared CFDL source-info mixins.

Two layered mixins matching the CFDL ``SOURCE_INFORMATION_SCHEMA`` shape:

- :class:`_SourceInfoBase` provides ``Source`` / ``Sources`` / ``CoalesceSources``.
- :class:`_SourceInfoBlock` extends the base with ``Transforms``.

Constructs that support transforms (GroupDimension, SpendToAllocate, AcrossElements,
GroupRule, GroupByRule) inherit from :class:`_SourceInfoBlock`. Constructs that
don't (MetadataRule, per the CFDL spec) inherit from :class:`_SourceInfoBase`.

Both mixins declare class-level attribute defaults and supply ``_set_source_info``
plus serialization / dependency helpers, but deliberately have no ``__init__`` so
that classes which rely on the class-attribute subclass pattern (e.g.,
GroupDimension) are unaffected when they inherit.
"""

from typing import TYPE_CHECKING, Any, Union

from costformation.transforms import Transform, apply_transforms

if TYPE_CHECKING:
    from costformation.dimensions import Dimension


def _transform_sources(
    data: dict[str, Any], sources: list['Dimension'], scope: str, transforms: list[Transform]
) -> tuple[dict[str, Any], list['Dimension']]:
    """Return ``data`` plus the transformed value of each source, and the sources to read them by.

    The results are stored under private keys, so anything that names a source still reads it raw.
    """
    from costformation.dimensions import _TransformedSource

    if not transforms:
        return data, sources
    transformed = [_TransformedSource(source, scope) for source in sources]
    data = {**data, **{t.get_id(): apply_transforms(data.get(t.source.get_id()), transforms) for t in transformed}}
    return data, list(transformed)


class _SourceInfoBase:
    """``Source`` / ``Sources`` / ``CoalesceSources`` block (no ``Transforms``)."""

    source: Union['Dimension', list['Dimension']] | None = None
    sources: list['Dimension'] | None = None
    coalesce_sources: bool = False

    def _set_source_info(
        self,
        *,
        source: Union['Dimension', list['Dimension']] | None = None,
        sources: list['Dimension'] | None = None,
        coalesce_sources: bool = False,
    ) -> None:
        """Initialize source/sources/coalesce_sources with the standard XOR check."""
        if source is not None and sources is not None:
            raise ValueError('Cannot specify both source and sources')
        self.source = source
        self.sources = sources
        self.coalesce_sources = coalesce_sources

    def _source_info_dict(self) -> dict[str, Any]:
        """Serialize Source / Sources / CoalesceSources keys."""
        result: dict[str, Any] = {}
        if self.sources is not None:
            result['Sources'] = [s.get_reference() for s in self.sources]
            if self.coalesce_sources:
                result['CoalesceSources'] = True
        elif self.source is not None:
            if isinstance(self.source, list):
                result['Source'] = [s.get_reference() for s in self.source]
                if self.coalesce_sources:
                    result['CoalesceSources'] = True
            else:
                result['Source'] = self.source.get_reference()
        return result

    def _source_dependencies(self) -> list['Dimension']:
        """Dimensions referenced via ``source`` or ``sources``."""
        refs: list[Dimension] = []
        if self.sources is not None:
            refs.extend(self.sources)
        elif self.source is not None:
            if isinstance(self.source, list):
                refs.extend(self.source)
            else:
                refs.append(self.source)
        return refs

    def _reads_several_sources(self) -> bool:
        """Whether this level has more than one source and doesn't coalesce them into one."""
        return len(self._source_dependencies()) > 1 and not self.coalesce_sources

    def _read_sources(
        self, data: dict[str, Any], scope: str, transforms: list[Transform]
    ) -> tuple[dict[str, Any], list['Dimension']]:
        """Return ``data`` plus the sources this level reads, coalesced and transformed.

        Coalesced sources become one source holding the first value found; ``transforms``
        apply after that. Otherwise each source is transformed on its own. Returns no sources when this level declares none and should inherit its parent's.
        """
        from costformation.dimensions import _CoalescedSource

        sources = self._source_dependencies()
        if self.coalesce_sources and len(sources) > 1:
            coalesced = _CoalescedSource(sources)
            values = (data.get(source.get_id()) for source in sources)
            data = {**data, coalesced.get_id(): next((v for v in values if v is not None), None)}
            sources = [coalesced]
        return _transform_sources(data, sources, scope, transforms)


class _SourceInfoBlock(_SourceInfoBase):
    """Full ``SOURCE_INFORMATION_SCHEMA``: base block plus ``Transforms``."""

    transforms: list[Transform] = []

    def _set_source_info(
        self,
        *,
        source: Union['Dimension', list['Dimension']] | None = None,
        sources: list['Dimension'] | None = None,
        coalesce_sources: bool = False,
        transforms: list[Transform] | None = None,
    ) -> None:
        super()._set_source_info(source=source, sources=sources, coalesce_sources=coalesce_sources)
        self.transforms = transforms or []

    def _source_info_dict(self) -> dict[str, Any]:
        result = super()._source_info_dict()
        if self.transforms:
            result['Transforms'] = [t.to_dict() for t in self.transforms]
        return result
