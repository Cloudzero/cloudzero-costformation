# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.5.1]

### Changed
- `transforms` on a `GroupRule` or condition that has no source now apply to the source it inherits, matching a change in CloudZero. They replace the inherited transforms rather than adding to them. Previously they were ignored. As in CloudZero, they are still ignored on a sourceless condition listed directly in the `conditions` of a `MetadataRule`.
- `transforms=[]` on a `GroupRule` or condition is now emitted as `Transforms: []`. Without a source of its own, that rule or condition reads the inherited source with no transforms. Leaving `transforms` out still keeps the inherited ones.

## [0.5.0]

Not published separately; these changes first ship in 0.5.1.

Fixes that make local evaluation return what CloudZero returns for the same definition.

### Added
- `Lookup(path=...)` extracts a nested field, such as `metadata.team` or `items[0].name`. Emits `Path:`.
- `Matches` and `.matches()` accept a list of patterns and match if any pattern does.

### Changed
- Definitions that CloudZero rejects now raise `ValueError` in the library:
  - `CostFormation` with more than one dimension with the same ID. Previously the last one silently replaced the others.
  - `Matches` patterns with a non-capturing group, `(?:...)`.
  - `MetadataRule` values with characters other than letters, numbers, spaces and dashes.
  - A `description` over 500 characters.
  - A `GroupRule` without a name that reads several sources without `coalesce_sources`.
- `Lookup.apply` returns `None` instead of `''` when there is no result, and returns numbers, booleans, objects and arrays as text instead of discarding them.
- `CostFormation.evaluate` resolves `Ref('User:Defined:<ID>')` to the dimension with that ID in the same `CostFormation`, and references to an overridden dimension to the dimension that overrides it. Inputs and the output dimension can also be given by reference.

### Fixed
- `GroupByRule` and `MetadataRule` apply when any of their `conditions` is true. Previously all had to be true.
- `coalesce_sources` on a `GroupDimension` is now honored during evaluation, and is emitted when `source` is a list. The source is chosen before transforms are applied.
- Rules and dimensions with several sources try each source. Previously sourceless conditions read only the first one.
- `MetadataRule` with `coalesce_sources` checks only the first source that has a value, its sourceless conditions read the normalized source value, and only the first name in a `values` mapping is used.
- A `Split` or `Lookup` that finds nothing produces no value, so `HasValue(False)` matches it and `GroupByRule` skips it.
- `Split` with a negative `index` and a `maxsplit` finds nothing.
- `Title` no longer starts a new word after a digit or an apostrophe.
- `HasValue(False, sources=[...])` is true when any source has no value. Previously all had to be missing.
- A `GroupRule` without a name ends evaluation when its condition matches, even if its source has no value. Previously later rules and `default_value` were still tried.
- An empty `default_value` evaluates to `None`.
- A dimension that shares its ID with a core dimension it reads is evaluated instead of returning the input unchanged.
- `Matches` no longer rejects patterns with special characters inside brackets or after a backslash, such as `[*?]`.
- Documentation for `Clean`, `Normalize`, `Trim`, `Split` and `HasValue` now describes what they do.

## [0.4.1]

Not published separately; these changes first ship in 0.5.1.

### Fixed
- `GroupDimension.evaluate` no longer applies dimension-level `transforms` to rules and conditions that name a source themselves, even when it is the dimension's own source. As in production CFDL, those read the raw value plus only their own transforms; dimension transforms apply only to sourceless conditions and rules without a source. For example, a `GroupByRule(source=CloudProvider())` in a dimension with `transforms = [Lower()]` now evaluates to `CoreWeave`, not `coreweave`. Serialized CFDL is unchanged.
- Rule-level `transforms` on `GroupRule` and `GroupByRule` follow the same scoping: they apply only to the rule's own source, which sourceless conditions and the rule's output read. Conditions that name a source read it raw. A rule with `transforms` but no `source` of its own now ignores them, as production does.
- A `GroupByRule`'s sourceless gating conditions now read the transformed source value, as production does. Previously they read the raw value.
- Condition-level `transforms` on a condition with no `source` / `sources` are now ignored, as production does. Previously they were applied to the inherited source.

## [0.4.0]

### Added
- `BilledRate(default_element)` rate type for `AllocateByStreams`. Derives the allocation rate per line item from the bill; emits `Type: BilledRate`, a `DefaultElement`, and no `Value`. Internal: used by CloudZero-provisioned AI allocation dimensions; not supported for customer definitions.

## [0.3.0]

### Added
- `description` on `GroupDimension` and `AllocationDimension`, emitted as YAML `Description:` and shown on hover in CloudZero.

## [0.2.0]

### Changed
- Requires Python 3.11 or newer. Python 3.10 reaches end of life in October 2026 and is no longer tested or supported.
- `AllocationMethod`, `Granularity` and `CostType` are now `enum.StrEnum`. `str()` and f-strings return the value (`'Proportional'`) instead of the member name (`'AllocationMethod.PROPORTIONAL'`). `.value`, equality with plain strings, and generated CFDL are unchanged.

## [0.1.0]

### Added
- Initial public release of `cloudzero-costformation`: a Python library for authoring, testing, and generating CloudZero [CostFormation](https://docs.cloudzero.com/docs/costformation-definition-language-guide) (CFDL) definitions.
- Dimensions as typed Python classes: `GroupDimension`, `AllocationDimension`, plus all core cloud provider, Kubernetes, and CloudZero-managed global dimensions for referencing.
- Rules (`GroupRule`, `GroupByRule`, `MetadataRule`), conditions with operator overloading (`&`, `|`), transforms, and telemetry/rule-based allocations.
- Local evaluation of dimensions against sample data to test rule behavior before deploying.
- Canonical YAML/dict serialization matching production CFDL semantics.
