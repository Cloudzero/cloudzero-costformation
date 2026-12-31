# Rules

Rules live inside a `GroupDimension`'s `rules` list. Each rule maps matching rows to an output group. Rules are evaluated in order; the first rule that matches wins.

CloudZero docs: [CFDL Guide → Rule types](https://docs.cloudzero.com/docs/costformation-definition-language-guide#rule-types).

## Class hierarchy

`Rule` is the abstract base; concrete rule types are subclasses.

```
Rule (abstract)
├── GroupRule       — Type: Group
├── GroupByRule     — Type: GroupBy
└── MetadataRule    — Type: Metadata
```

Anywhere a rule is accepted (`GroupDimension.rules`, `AcrossElements.rules`, `AllocationDimension.across_elements`), any concrete subclass works.

All three share `Source` / `Sources` / `CoalesceSources`. `Transforms` is supported by `GroupRule` and `GroupByRule` only — `MetadataRule` does not support transforms per CFDL.

| Key | GroupRule | GroupByRule | MetadataRule |
|-----|-----------|-------------|--------------|
| `Source` / `Sources` | ✓ | ✓ | ✓ |
| `CoalesceSources` | ✓ | ✓ | ✓ |
| `Transforms` | ✓ | ✓ | — |
| `Conditions` | ✓ (single) | ✓ (list) | ✓ (list) |
| `Name` | ✓ | — | — |
| `Format` | — | ✓ | ✓ |
| `Values` | — | — | ✓ |

## Evaluating rules

- Rules run in order, and the first rule that matches decides the result. `default_value` is used only when no rule matches. A `GroupRule` without a name always matches when its condition does, so if its source has no value the result is `None`, not `default_value`.
- The conditions of a rule are alternatives: the rule applies when **any** of them is true. Combine them with `&` to require all of them.
- With several sources and no `coalesce_sources`, a `GroupRule` is tried with each source in turn, and the first source that matches is used. Sourceless conditions read that source. A `GroupByRule` needs every source to have a value and joins the values into the group name; each of its sourceless conditions holds if any one source satisfies it. Within an `And`, one source has to satisfy all the sourceless conditions.
- With `coalesce_sources`, the first source with a value is used, and the others are not tried even if the rule doesn't match. An empty string counts as a value.
- If the rule has no source of its own, the same applies to the dimension's sources.

---

## `GroupRule`

Classifies a matching row into a named group.

CloudZero docs: [CFDL Guide → Group rules](https://docs.cloudzero.com/docs/costformation-definition-language-guide#group-rules).

### Constructor

```python
GroupRule(
    name: str,
    condition: Condition,
    *,
    source: Dimension | None = None,
    sources: list[Dimension] | None = None,
    coalesce_sources: bool = False,
    transforms: list[Transform] | None = None,
)
```

`source` and `sources` are mutually exclusive.

| Argument | Purpose |
|----------|---------|
| `name` | The output group name — returned by `evaluate` when the condition matches. If empty, no `Name:` is emitted and the group is named after the source value. Such a rule can't read several sources unless they are coalesced. |
| `condition` | The condition that triggers this rule. Compose with `&` / `\|` / `~`. |
| `source` | Optional single-source override. When set, sourceless conditions in this rule resolve against it instead of the dimension's source. |
| `sources` | Optional multi-source override (emitted as YAML `Sources:`). The rule matches if any of the sources satisfies its condition. |
| `coalesce_sources` | Emits `CoalesceSources: true`: sourceless conditions read only the first source that has a value. |
| `transforms` | Applied to the rule's source value, which sourceless conditions read. Conditions that name a source read it raw. If the rule has no source of its own, they apply to the dimension's source in place of the dimension's transforms: `transforms=[]` removes those, and leaving `transforms` out keeps them. Dimension-level transforms never apply to a rule that has a source. |

### Example

```python
from costformation import Account, BeginsWith, Equals, GroupRule, Service

GroupRule(name='production', condition=BeginsWith('prod'))
GroupRule(name='prod-ec2',   condition=Service().equals('AmazonEC2') & Account().begins_with('prod-'))
GroupRule(name='ec2',        condition=Equals('AmazonEC2'), source=Service())
```

### YAML

```yaml
- Type: Group
  Name: prod-ec2
  Conditions:
  - And:
    - Equals: AmazonEC2
      Source: Service
    - BeginsWith: prod-
      Source: Account
```

An `Or(...)` at the top level of a rule's condition flattens into the `Conditions:` list (YAML's implicit-OR semantics).

---

## `GroupByRule`

Produces one output group per distinct value of the source dimension. Useful when you want to preserve the upstream granularity rather than bucket it.

CloudZero docs: [CFDL Guide → GroupBy rules](https://docs.cloudzero.com/docs/costformation-definition-language-guide#groupby-rules).

### Constructor

```python
GroupByRule(
    *,
    source: Dimension | list[Dimension] | None = None,
    sources: list[Dimension] | None = None,
    coalesce_sources: bool = False,
    transforms: list[Transform] | None = None,
    conditions: list[Condition] | None = None,
    format: str | None = None,
)
```

Exactly one of `source` or `sources` must be specified.

| Argument | Purpose |
|----------|---------|
| `source` | Single dimension, or a list of dimensions for use with multi-placeholder `format` (`'{0} - {1}'`). |
| `sources` | Multiple sources. Without `coalesce_sources`, every source must have a value, and the group name joins the values with a space or as `format` says. With `coalesce_sources=True`, only the first source that has a value is considered. |
| `coalesce_sources` | See above. |
| `transforms` | Applied to the source value before producing the group name. Sourceless gating conditions read the transformed value; conditions that name a source read it raw. |
| `conditions` | Gating conditions — the rule produces a group only if at least one is true. Use `&` to require several. |
| `format` | Optional format string (e.g., `'svc: {0}'`) applied to the final group name. |

### Example

```python
from costformation import GroupByRule, Normalize, Tag

GroupByRule(
    source=Tag('Team'),
    transforms=[Normalize()],
    conditions=[Tag('Team').has_value()],
)
```

### YAML

```yaml
- Type: GroupBy
  Source: Tag:Team
  Transforms:
  - Type: Normalize
  Conditions:
  - HasValue: true
    Source: Tag:Team
```

### Evaluation

`GroupByRule.evaluate(data, dim_source)` returns the (coalesced, transformed, formatted) source value if the source has a value and at least one condition is true (or there are none); otherwise `None`.

---

## `MetadataRule`

Searches source values for substring matches against a list of patterns. Patterns may be plain strings (match → return the matched string) or hierarchical dicts (match → return the parent key). Ideal for categorizing services, resource types, or product families.

CloudZero docs: [CFDL Guide → Metadata rules](https://docs.cloudzero.com/docs/costformation-definition-language-guide#metadata-rules).

### Constructor

```python
MetadataRule(
    source: Dimension | list[Dimension] | None = None,
    values: list[str | dict[str, list[str]]] | None = None,
    *,
    sources: list[Dimension] | None = None,
    coalesce_sources: bool = False,
    format: str | None = None,
    conditions: list[Condition] | None = None,
)
```

Exactly one of `source` or `sources` must be specified; `values` is required.

| Argument | Purpose |
|----------|---------|
| `source` | One dimension or a list of dimensions to search (emitted as YAML `Source: ...`). |
| `sources` | Alternative to `source` (emitted as YAML `Sources:`); pair with `coalesce_sources` for first-non-null semantics. |
| `coalesce_sources` | Emits `CoalesceSources: true`: only the first source that has a value is searched. |
| `values` | Ordered list of patterns. Plain strings match as substrings; dicts are `{output_name: [substring, ...]}` — any substring match yields `output_name`. Use one name per dict; only the first is used. Names and patterns can contain only letters, numbers, spaces and dashes. |
| `format` | Optional format string applied to the returned name. |
| `conditions` | Gating conditions — the rule applies only if at least one is true. Use `&` to require several. Sourceless conditions read the source value as `Normalize` would write it (`Amazon EC2` is read as `amazon-ec2`). `transforms` on a sourceless condition listed here are ignored, but inside `And`, `Or` or `Not` they replace that normalization. To avoid the difference, give the condition a source. |

`MetadataRule` does **not** accept `transforms` — passing it raises `TypeError`.

### Example

```python
from costformation import MetadataRule, Service

MetadataRule(
    Service(),
    [
        {'compute': ['EC2', 'Lambda', 'Fargate']},
        {'storage': ['S3', 'EBS', 'EFS']},
        {'database': ['RDS', 'DynamoDB', 'Redshift']},
        'CloudFront',                       # plain string also works
    ],
)
```

### YAML

```yaml
- Type: Metadata
  Source: Service
  Values:
  - compute:
    - EC2
    - Lambda
    - Fargate
  - storage:
    - S3
    - EBS
    - EFS
  - database:
    - RDS
    - DynamoDB
    - Redshift
  - CloudFront
```

### Evaluation

Source values and patterns are both compared as `Normalize` would write them. Patterns are checked in order, each against every source; the first pattern found in any source returns. With `coalesce_sources`, only the first source that has a value is checked. If `format` is set, the returned name is run through `format.format(name)`.
