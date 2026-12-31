# GroupDimension

A user-defined classified dimension. Reads source values from one or more upstream dimensions, optionally normalizes them via transforms, and runs ordered rules to produce a named output group.

CloudZero docs: [CFDL Reference → Custom Dimensions](https://docs.cloudzero.com/docs/cfdl-reference#custom-dimensions) and [CFDL Guide → Defining a Custom Dimension](https://docs.cloudzero.com/docs/costformation-definition-language-guide#defining-a-custom-dimension).

## Defining a GroupDimension

Subclass `GroupDimension` and set the class attributes. The class name becomes the dimension's ID and is used as the data-dict key when other dimensions reference it.

```python
from costformation import Account, BeginsWith, Equals, GroupDimension, GroupRule, Lower, Tag


class Environment(GroupDimension):
    name = 'Environment Classification'      # optional display name
    source = Tag('Environment')               # upstream source
    transforms = [Lower()]                    # applied to the dimension's source for sourceless conditions
    rules = [
        GroupRule(name='production', condition=BeginsWith('prod')),
        GroupRule(name='development', condition=BeginsWith('dev') | Equals('test')),
        GroupRule(name='production', condition=Account().begins_with('prod-')),
    ]
    default_value = 'unknown'
```

## Attributes

| Attribute | Type | Purpose |
|-----------|------|---------|
| `id` | `str \| None` | Optional explicit dimension ID. Defaults to the class name. Use this when the desired ID isn't a valid Python identifier (e.g. hyphenated like `cost-center`). |
| `name` | `str \| None` | Optional display name emitted as YAML `Name:`. Defaults to the class name. |
| `description` | `str \| None` | Optional text emitted as YAML `Description:`, shown when users hover over the dimension in CloudZero. At most 500 characters. |
| `source` | `Dimension \| list[Dimension] \| None` | Upstream source(s). With a list, sourceless rules and conditions are tried against each source in turn, or against only the first source that has a value when `coalesce_sources` is set. |
| `transforms` | `list[Transform]` | Applied only to the dimension's own source reference, which sourceless conditions and rules without a source of their own read. A rule or condition that names a source reads it raw, even when it is the dimension's source. |
| `rules` | `list[Rule]` | Any concrete `Rule` subclass (`GroupRule`, `GroupByRule`, `MetadataRule`); evaluated in order, first match wins. |
| `default_value` | `str \| None` | Returned when no rule matches. If unset, unmatched evaluation returns `None`. |
| `child` | `Dimension \| None` | Hierarchical child dimension (emitted as YAML `Child:`). |
| `override` | `Dimension \| None` | Dimension whose values this one overrides (YAML `Override:`). |
| `hide` | `bool \| None` | Hide this dimension from the CloudZero UI. |
| `disable` | `bool \| None` | Disable processing for this dimension. |

## Condition helpers on the instance

`GroupDimension` inherits the condition-builder helpers from `Dimension`. Call them on an instance to build a source-bound condition:

```python
env = Environment()
env.equals('production')              # Equals('production', source=env)
env.begins_with('prod')               # BeginsWith('prod', source=env)
env.has_value(False)                  # HasValue(False, source=env)
env.matches(r'^prod-\d+$')            # Matches(..., source=env)
env.contains('prod')                  # Contains('prod', source=env)
env.ends_with('-prod')                # EndsWith('-prod', source=env)
env.before('N') / env.after('A')      # lexicographic
env.before_or_equals(...) / env.after_or_equals(...)
```

The same helpers are available on every `Dimension` subclass (core, global, group, allocation, Ref).

## Evaluation semantics

`GroupDimension.evaluate(data)` runs as follows:

1. Walk `rules` in order. Each rule receives the dimension's source as a fallback for sourceless conditions:
   - **`GroupRule`** — evaluates its condition; if True, returns `rule.name`, or the source value if the rule has no name.
   - **`GroupByRule`** — returns the dynamic group name (its own source's value, with its own transforms).
   - **`MetadataRule`** — returns the matched substring or hierarchical-pattern output.
2. If no rule matches, returns `default_value` (or `None` if unset or empty).

A dimension with no `source` still runs its rules: rules and conditions that name a source of their own evaluate normally, and a sourceless condition with nothing to fall back on raises `ValueError`.

### Transform scope

As in production CFDL, a level's own source replaces the inherited one along with its transforms. A rule or condition with `transforms` but no source reads the inherited source, and its `transforms` replace the inherited ones rather than adding to them:

- With several coalesced sources, the source is chosen first and transforms apply to its value. If a transform leaves no value, the other sources are not tried.
- **Dimension** `transforms` reach sourceless conditions, and rules without a `source` of their own.
- **Rule** `transforms` reach that rule's sourceless conditions, a `GroupByRule`'s output, and a nameless `GroupRule`'s output. Without a `source`, the rule applies them to the dimension's source in place of the dimension's transforms.
- **Condition** `transforms` apply to the condition's own `source` / `sources`. A sourceless condition applies them to the inherited source in place of the rule's or dimension's transforms. The exception is a condition listed directly in a `MetadataRule`; see [rules.md](rules.md#metadatarule).
- A rule or condition that names a source reads its raw value plus only its own transforms, even when it names the same dimension as the level above.
- On a rule or condition without a source, `transforms=[]` removes the inherited transforms, while leaving `transforms` out keeps them.

```python
class Provider(GroupDimension):
    source = CloudProvider()
    transforms = [Upper()]
    rules = [
        GroupRule('Amazon', Equals('aws'), transforms=[Lower()]),  # reads CloudProvider in lowercase
        GroupRule('Google', Equals('GCP')),                        # reads CloudProvider in uppercase
        GroupRule('Azure', Equals('Azure'), transforms=[]),        # reads CloudProvider unchanged
    ]
```

See [rules.md](rules.md) for each rule type in detail.

## Dimension base class

`GroupDimension` inherits from the abstract `Dimension` base class, which also has:

- `get_id() -> str` — the class name (used as the YAML key and data-dict key).
- `get_name() -> str` — `name` if set, else `get_id()`.
- `get_reference() -> str` — `User:Defined:<id>`, used when another dimension references this one in YAML.
- `get_dependencies() -> list[Dimension]` — all dimensions this one reads during evaluation (source + rule deps); used by `CostFormation.evaluate` for dependency resolution.

You normally subclass `GroupDimension` (for classified output) or `AllocationDimension` (for allocation); the abstract `Dimension` / `CoreDimension` / `GlobalDimension` classes are internal building blocks.
