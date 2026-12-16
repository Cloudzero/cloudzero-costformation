# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.1]

### Fixed
- `GroupDimension.evaluate` no longer applies dimension-level `transforms` to rules and conditions that name a source themselves, even when it is the dimension's own source. As in production CFDL, those read the raw value plus only their own transforms; dimension transforms apply only to sourceless conditions and rules without a source. For example, a `GroupByRule(source=CloudProvider())` in a dimension with `transforms = [Lower()]` now evaluates to `CoreWeave`, not `coreweave`. Serialized CFDL is unchanged.
- Rule-level `transforms` on `GroupRule` and `GroupByRule` follow the same scoping: they apply only to the rule's own source, which sourceless conditions and the rule's output read. Conditions that name a source read it raw. A rule with `transforms` but no `source` of its own inherits the dimension's source and applies its `transforms` to it in place of the dimension's transforms (replace, not stack), matching production CFDL as of CP-53674.
- A `GroupByRule`'s sourceless gating conditions now read the transformed source value, as production does. Previously they read the raw value.
- Condition-level `transforms` on a condition with no `source` / `sources` now replace the parent's transforms on the inherited source, matching production CFDL as of CP-53674. Previously they were applied on top of the parent's transforms.
- On a rule or condition with no source of its own, an explicit empty list (`transforms=[]`) clears the parent's transforms and serializes as `Transforms: []`, while omitting `transforms` still inherits them.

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
