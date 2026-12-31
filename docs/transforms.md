# Transforms

Transforms normalize a source value before it's evaluated against conditions. They can be applied at the dimension, rule or condition level, and apply to the source that level reads: sourceless conditions (and, for dimension transforms, rules without a source) read the transformed value, while anything that names a source reads it raw. On a rule or condition with no source of its own, transforms apply to the inherited source and replace the inherited transforms; `transforms=[]` removes them. See [group-dimension.md → Transform scope](group-dimension.md#transform-scope).

CloudZero docs: [CFDL Reference → Transforms](https://docs.cloudzero.com/docs/cfdl-reference#transforms).

All transforms are stateless — `apply(value) -> str | None`, where `None` means the result has no value. Once a value is `None`, later transforms are skipped and it stays `None`. When a level has several sources with `coalesce_sources`, the first source with a value is chosen before any transform runs. They serialize to `{'Type': '<Name>', ...}`.

```python
class MyDim(GroupDimension):
    source = Tag('Environment')
    transforms = [Lower(), Trim()]            # applied in order
    rules = [...]
```

---

## `Lower`

Convert to lowercase.

CloudZero docs: [cfdl-reference#lower](https://docs.cloudzero.com/docs/cfdl-reference#lower).

```python
Lower().apply('AmazonEC2')   # 'amazonec2'
```

```yaml
- Type: Lower
```

---

## `Upper`

Convert to UPPERCASE.

CloudZero docs: [cfdl-reference#upper](https://docs.cloudzero.com/docs/cfdl-reference#upper).

```python
Upper().apply('AmazonEC2')   # 'AMAZONEC2'
```

```yaml
- Type: Upper
```

---

## `Title`

Capitalize the first character of each word and lowercase the rest. Words are separated by whitespace and punctuation, but not by digits or apostrophes.

CloudZero docs: [cfdl-reference#title](https://docs.cloudzero.com/docs/cfdl-reference#title).

```python
Title().apply('amazon ec2')   # 'Amazon Ec2'
Title().apply("it's 3com")    # "It's 3com"
```

```yaml
- Type: Title
```

---

## `Trim`

Strip leading and trailing spaces and tabs. Other whitespace, such as newlines, is kept.

CloudZero docs: [cfdl-reference#trim](https://docs.cloudzero.com/docs/cfdl-reference#trim).

```python
Trim().apply('  padded  ')   # 'padded'
```

```yaml
- Type: Trim
```

---

## `Clean`

Replace each special character with a dash. The special characters are the space and ``. , / # ! $ % ^ & * ; : = _ ` ~ ( ) '``. Every other character is kept.

Each character is replaced on its own, so a run of special characters becomes a run of dashes, and leading or trailing ones become leading or trailing dashes. To drop spaces at the edges, put `Trim()` before `Clean()`.

CloudZero docs: [cfdl-reference#clean](https://docs.cloudzero.com/docs/cfdl-reference#clean).

```python
Clean().apply('Data_Platform')           # 'Data-Platform'
Clean().apply('Hello, World!')           # 'Hello--World-'
Clean().apply(' padded ')                # '-padded-'
```

```yaml
- Type: Clean
```

---

## `Normalize`

`Clean`, then lowercase. The canonical way to turn user-supplied tag values into slugs. As with `Clean`, spaces at the edges become dashes unless `Trim()` comes first.

CloudZero docs: [cfdl-reference#normalize](https://docs.cloudzero.com/docs/cfdl-reference#normalize).

```python
Normalize().apply('AI Research')         # 'ai-research'
Normalize().apply(' AI Research ')       # '-ai-research-'
```

```yaml
- Type: Normalize
```

---

## `Split`

Split the value on a delimiter and return the part at the given index. If `index` is out of range or the part is empty, the result has no value: `Split.apply` itself returns `''`, and rules and conditions treat it as null.

CloudZero docs: [cfdl-reference#split](https://docs.cloudzero.com/docs/cfdl-reference#split).

### Constructor

```python
Split(delimiter: str, index: int, maxsplit: int | None = None)
```

| Argument | Purpose |
|----------|---------|
| `delimiter` | Substring to split on. |
| `index` | Part to return, starting at `1`. `0` is treated as `1`. Negative indexes count from the end, so `-1` is the last part. |
| `maxsplit` | Optional cap on the number of splits (mirrors Python's `str.split(..., maxsplit)`). The last part holds the unsplit rest of the value — useful for "prefix vs. rest." A negative `index` never finds a part when `maxsplit` is set. |

### Example

```python
Split('/', 1).apply('a/b/c')                 # 'a'
Split('/', -1).apply('a/b/c')                # 'c'
Split('/', 5).apply('a/b/c')                 # ''       (out of range → no value)
Split('/', 2, maxsplit=1).apply('a/b/c/d')   # 'b/c/d'  (rest after first split)
Split('/', 1).apply('no-delim')              # 'no-delim'
```

```yaml
- Type: Split
  Delimiter: /
  Index: 2
  Maxsplit: 1     # only when set
```

---

## `Lookup`

Extract a field from a value that holds JSON text. The field is returned as text, so the number `123` becomes `'123'`. When the value is not valid JSON, the field does not exist, or the field is JSON `null`, `apply` returns `None`.

CloudZero docs: [CFDL Reference → Transforms](https://docs.cloudzero.com/docs/cfdl-reference#transforms).

### Constructor

```python
Lookup(key: str | None = None, path: str | None = None)
```

| Argument | Purpose |
|----------|---------|
| `key` | Literal name of a top-level field. Characters such as `.` and `[` have no special meaning. |
| `path` | Path to a nested field: names separated by `.`, and `[n]` for array items (starting at 0). Quote names that contain special characters: `meta."a/b"`. |

Exactly one of `key` or `path` must be specified.

### Example

```python
Lookup('name').apply('{"name": "AmazonEC2", "id": "i-123"}')   # 'AmazonEC2'
Lookup('name').apply('{"id": "i-123"}')                         # None  (field absent)
Lookup('name').apply('not-json')                               # None  (not valid JSON)
Lookup(path='items[0].id').apply('{"items": [{"id": 7}]}')      # '7'
```

```yaml
- Type: Lookup
  Key: name
- Type: Lookup
  Path: items[0].id
```
