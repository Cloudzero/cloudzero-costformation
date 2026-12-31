# SPDX-FileCopyrightText: Copyright (c) CloudZero, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Local evaluation must give the result CloudZero gives for the same definition."""

import pytest

from costformation import (
    And,
    Contains,
    CostFormation,
    Elasticity,
    Equals,
    GroupByRule,
    GroupDimension,
    GroupRule,
    HasValue,
    Lookup,
    Lower,
    Matches,
    MetadataRule,
    Not,
    Or,
    Ref,
    Region,
    Rule,
    Split,
    Tag,
    Title,
    Upper,
)

A, B, C = Tag('A'), Tag('B'), Tag('C')


def _evaluate(data, **attributes):
    """Evaluate a throwaway GroupDimension with the given class attributes; unmatched rows give 'default'."""
    return type('Dim', (GroupDimension,), {'default_value': 'default', **attributes}).evaluate(data)


# --- Transforms without a source replace the inherited ones ---


@pytest.mark.unit
@pytest.mark.parametrize('coalesce, expected', [(False, 'matched'), (True, 'default')])
@pytest.mark.parametrize(
    'rule',
    [
        pytest.param(GroupRule('matched', Equals('x-y'), transforms=[Lower()]), id='rule'),
        pytest.param(GroupRule('matched', Equals('x-y', transforms=[Lower()])), id='condition'),
    ],
)
def test_sourceless_transforms_should_apply_to_every_inherited_source(rule, coalesce, expected):
    # Coalescing is inherited along with the sources, so only Tag:A is read.
    dimension = {'sources': [A, B], 'coalesce_sources': coalesce, 'transforms': [Split('-', 1)], 'rules': [rule]}
    assert _evaluate({'Tag:A': 'other', 'Tag:B': 'X-Y'}, **dimension) == expected


@pytest.mark.unit
def test_sourceless_rule_transforms_should_apply_to_the_coalesced_value():
    rule = GroupRule('matched', Equals('x-y'), transforms=[Lower()])
    dimension = {'sources': [A, B], 'coalesce_sources': True, 'transforms': [Split('-', 1)], 'rules': [rule]}
    assert _evaluate({'Tag:A': None, 'Tag:B': 'X-Y'}, **dimension) == 'matched'


@pytest.mark.unit
@pytest.mark.parametrize('transforms, expected', [([Lower()], 'x-y'), ([], 'X-Y'), (None, 'X')])
def test_unnamed_sourceless_rule_should_take_its_name_through_its_own_transforms(transforms, expected):
    rule = GroupRule('', HasValue(), transforms=transforms)
    assert _evaluate({'Tag:A': 'X-Y'}, source=A, transforms=[Split('-', 1)], rules=[rule]) == expected


@pytest.mark.unit
def test_condition_transforms_should_not_change_the_name_of_an_unnamed_rule():
    rule = GroupRule('', Equals('x-y', transforms=[Lower()]))
    assert _evaluate({'Tag:A': 'X-Y'}, source=A, transforms=[Split('-', 1)], rules=[rule]) == 'X'


@pytest.mark.unit
def test_sourceless_gating_condition_transforms_should_replace_the_group_by_rules_transforms():
    rule = GroupByRule(source=A, transforms=[Split('-', 1)], conditions=[Equals('x-y', transforms=[Lower()])])
    assert _evaluate({'Tag:A': 'X-Y'}, rules=[rule]) == 'X'


@pytest.mark.unit
def test_nested_sourceless_conditions_should_each_use_their_own_transforms():
    condition = Equals('x-y') & Equals('X-Y', transforms=[]) & ~Equals('x-y', transforms=[Split('-', 1)])
    rule = GroupRule('matched', condition, transforms=[Lower()])
    assert _evaluate({'Tag:A': 'X-Y'}, source=A, transforms=[Split('-', 1)], rules=[rule]) == 'matched'


@pytest.mark.unit
@pytest.mark.parametrize('transforms', [[], [Split('_', 1)]])
@pytest.mark.parametrize('extra_conditions', [[], [B.equals('never')]])
def test_metadata_rule_should_ignore_transforms_on_a_sourceless_condition_listed_directly(transforms, extra_conditions):
    conditions = [Equals('my-web', transforms=transforms), *extra_conditions]
    rule = MetadataRule(A, ['web'], conditions=conditions)
    assert _evaluate({'Tag:A': 'My_Web'}, rules=[rule]) == 'web'


@pytest.mark.unit
@pytest.mark.parametrize(
    'condition',
    [
        pytest.param(And(Equals('My_Web', transforms=[])), id='and'),
        pytest.param(Or(Equals('My_Web', transforms=[])), id='or'),
        pytest.param(Not(Equals('my-web', transforms=[])), id='not'),
    ],
)
def test_metadata_rule_should_apply_transforms_on_a_nested_sourceless_condition(condition):
    rule = MetadataRule(A, ['web'], conditions=[condition])
    assert _evaluate({'Tag:A': 'My_Web'}, rules=[rule]) == 'web'


# --- Conditions on a rule are ORed ---


@pytest.mark.unit
@pytest.mark.parametrize(
    'data, expected',
    [
        pytest.param({'Tag:A': 'x', 'Tag:C': 'web'}, 'web', id='first-condition-holds'),
        pytest.param({'Tag:B': 'y', 'Tag:C': 'web'}, 'web', id='second-condition-holds'),
        pytest.param({'Tag:A': 'no', 'Tag:B': 'no', 'Tag:C': 'web'}, 'default', id='no-condition-holds'),
    ],
)
@pytest.mark.parametrize(
    'make_rule',
    [
        pytest.param(lambda conditions: GroupByRule(source=C, conditions=conditions), id='group-by'),
        pytest.param(lambda conditions: MetadataRule(C, ['web'], conditions=conditions), id='metadata'),
    ],
)
def test_rule_conditions_should_match_when_any_condition_holds(make_rule, data, expected):
    assert _evaluate(data, rules=[make_rule([A.equals('x'), B.equals('y')])]) == expected


# --- Multiple sources: coalesced ---


@pytest.mark.unit
@pytest.mark.parametrize(
    'data, expected',
    [
        pytest.param({'Tag:A': 'dev', 'Tag:B': 'prod'}, 'default', id='first-source-has-other-value'),
        pytest.param({'Tag:A': None, 'Tag:B': 'prod'}, 'hit', id='first-source-empty'),
        pytest.param({'Tag:B': 'prod'}, 'hit', id='first-source-missing'),
        pytest.param({}, 'default', id='no-source-has-a-value'),
    ],
)
@pytest.mark.parametrize('level', ['dimension', 'rule'])
@pytest.mark.parametrize('field', ['source', 'sources'])
def test_coalesced_sources_should_read_only_the_first_source_with_a_value(field, level, data, expected):
    block = {field: [A, B], 'coalesce_sources': True}
    if level == 'dimension':
        assert _evaluate(data, rules=[GroupRule('hit', Equals('prod'))], **block) == expected
    else:
        assert _evaluate(data, rules=[GroupRule('hit', Equals('prod'), **block)]) == expected


@pytest.mark.unit
@pytest.mark.parametrize('level', ['dimension', 'rule'])
def test_coalesced_sources_should_be_transformed_after_coalescing(level):
    # A has a value, so B is not consulted even though Split leaves A with no value.
    block = {'sources': [A, B], 'coalesce_sources': True, 'transforms': [Split('-', 2)]}
    data = {'Tag:A': 'one', 'Tag:B': 'one-two'}
    if level == 'dimension':
        assert _evaluate(data, rules=[GroupRule('hit', Equals('two'))], **block) == 'default'
    else:
        assert _evaluate(data, rules=[GroupRule('hit', Equals('two'), **block)]) == 'default'


@pytest.mark.unit
def test_coalesced_sources_should_name_a_nameless_group_rule():
    rule = GroupRule('', HasValue(), sources=[A, B], coalesce_sources=True, transforms=[Lower()])
    assert _evaluate({'Tag:B': 'PROD'}, rules=[rule]) == 'prod'


@pytest.mark.unit
def test_metadata_rule_should_search_only_the_coalesced_source():
    rule = MetadataRule(sources=[A, B], values=['web'], coalesce_sources=True)
    assert _evaluate({'Tag:A': 'other', 'Tag:B': 'web'}, rules=[rule]) == 'default'
    assert _evaluate({'Tag:B': 'web'}, rules=[rule]) == 'web'


@pytest.mark.unit
def test_source_list_should_serialize_coalesce_sources():
    result = GroupByRule(source=[A, B], coalesce_sources=True).to_dict()
    assert result == {'Type': 'GroupBy', 'Source': ['Tag:A', 'Tag:B'], 'CoalesceSources': True}


# --- Multiple sources: not coalesced ---


@pytest.mark.unit
@pytest.mark.parametrize('field', ['source', 'sources'])
def test_group_rule_should_or_a_sourceless_condition_across_its_sources(field):
    rule = GroupRule('hit', Equals('prod'), **{field: [A, B]})
    assert _evaluate({'Tag:A': 'dev', 'Tag:B': 'prod'}, rules=[rule]) == 'hit'
    assert _evaluate({'Tag:A': 'dev', 'Tag:B': 'dev'}, rules=[rule]) == 'default'


@pytest.mark.unit
def test_group_rule_should_apply_its_transforms_to_each_source():
    rule = GroupRule('hit', Equals('prod'), sources=[A, B], transforms=[Lower()])
    assert _evaluate({'Tag:A': 'dev', 'Tag:B': 'PROD'}, rules=[rule]) == 'hit'


@pytest.mark.unit
def test_group_rule_should_evaluate_a_whole_compound_condition_per_source():
    # Each source must satisfy the whole And; two sources cannot satisfy half each.
    rule = GroupRule('hit', Contains('x') & Contains('y'), sources=[A, B])
    assert _evaluate({'Tag:A': 'x', 'Tag:B': 'y'}, rules=[rule]) == 'default'
    assert _evaluate({'Tag:A': 'x', 'Tag:B': 'xy'}, rules=[rule]) == 'hit'


@pytest.mark.unit
def test_group_rule_should_match_a_negation_when_any_source_satisfies_it():
    rule = GroupRule('hit', Not(Equals('x')), sources=[A, B])
    assert _evaluate({'Tag:A': 'x', 'Tag:B': 'y'}, rules=[rule]) == 'hit'


@pytest.mark.unit
def test_group_by_rule_should_or_a_sourceless_gate_across_its_sources():
    rule = GroupByRule(sources=[A, B], conditions=[Equals('y')])
    assert _evaluate({'Tag:A': 'x', 'Tag:B': 'y'}, rules=[rule]) == 'x y'


@pytest.mark.unit
def test_has_value_false_should_match_when_any_source_has_no_value():
    rule = GroupRule('hit', HasValue(False, sources=[A, B]))
    assert _evaluate({'Tag:A': 'x', 'Tag:B': None}, rules=[rule]) == 'hit'
    assert _evaluate({'Tag:A': 'x', 'Tag:B': 'y'}, rules=[rule]) == 'default'


# --- Values that become null ---


@pytest.mark.unit
@pytest.mark.parametrize('name', ['hit', ''], ids=['named', 'nameless'])
@pytest.mark.parametrize(
    'transform, value',
    [
        pytest.param(Split('-', 3), 'a-b', id='split-out-of-range'),
        pytest.param(Lookup('k'), '{}', id='lookup-missing-key'),
    ],
)
def test_dimension_transform_without_a_result_should_leave_no_value(transform, value, name):
    result = _evaluate({'Tag:A': value}, source=A, transforms=[transform, Lower()], rules=[GroupRule(name, HasValue())])
    assert result == 'default'


@pytest.mark.unit
def test_rule_lookup_without_a_result_should_fall_through_to_the_default():
    assert _evaluate({'Tag:A': '{}'}, rules=[GroupByRule(source=A, transforms=[Lookup('k')])]) == 'default'


@pytest.mark.unit
def test_condition_lookup_without_a_result_should_leave_no_value():
    rule = GroupRule('hit', HasValue(False, source=A, transforms=[Lookup('k')]))
    assert _evaluate({'Tag:A': '{}'}, rules=[rule]) == 'hit'


@pytest.mark.unit
def test_nameless_group_rule_should_end_evaluation_even_when_its_source_has_no_value():
    rules = [GroupRule('', C.equals('c')), GroupRule('later', C.equals('c'))]
    assert _evaluate({'Tag:A': None, 'Tag:C': 'c'}, source=A, rules=rules) is None


@pytest.mark.unit
def test_empty_default_value_should_evaluate_to_no_value():
    assert _evaluate({'Tag:A': 'a'}, source=A, rules=[GroupRule('hit', Equals('z'))], default_value='') is None


# --- Metadata rules ---


@pytest.mark.unit
def test_metadata_rule_sourceless_condition_should_read_the_normalized_value():
    data = {'Tag:A': 'My_Web'}
    assert _evaluate(data, rules=[MetadataRule(A, ['web'], conditions=[Equals('My_Web')])]) == 'default'
    assert _evaluate(data, rules=[MetadataRule(A, ['web'], conditions=[Equals('my-web')])]) == 'web'
    assert _evaluate(data, rules=[MetadataRule(A, ['web'], conditions=[A.equals('My_Web')])]) == 'web'


@pytest.mark.unit
def test_metadata_rule_should_use_only_the_first_entry_of_a_mapping():
    rule = MetadataRule(A, [{'one': ['x1'], 'two': ['x2']}])
    assert _evaluate({'Tag:A': 'x2'}, rules=[rule]) == 'default'


# --- Transforms and conditions ---


@pytest.mark.unit
@pytest.mark.parametrize(
    'value, expected',
    [
        pytest.param("it's here", "It's Here", id='apostrophe-is-not-a-boundary'),
        pytest.param('3com 2nd', '3com 2nd', id='digit-is-not-a-boundary'),
        pytest.param('us-east_1/API gateway', 'Us-East_1/Api Gateway', id='punctuation-is-a-boundary'),
    ],
)
def test_title_should_capitalize_only_after_whitespace_and_punctuation(value, expected):
    assert Title().apply(value) == expected


@pytest.mark.unit
def test_split_should_find_nothing_for_a_negative_index_with_maxsplit():
    assert Split('-', -1, maxsplit=1).apply('a-b-c') == ''


@pytest.mark.unit
@pytest.mark.parametrize(
    'path, expected',
    [
        pytest.param('owner', 'team-a', id='top-level'),
        pytest.param('meta.env', 'prod', id='nested'),
        pytest.param('meta:env', 'prod', id='colon-separator'),
        pytest.param('items[1].name', 'second', id='array-index'),
        pytest.param('["a.b"]', 'dotted', id='bracketed-key'),
        pytest.param('meta."x/y"', 'slash', id='quoted-key'),
        pytest.param('count', '123', id='number-as-text'),
        pytest.param('ratio', '1.5', id='fraction-as-text'),
        pytest.param('flag', 'true', id='boolean-as-text'),
        pytest.param('empty', '', id='empty-string-is-a-value'),
        pytest.param('missing', None, id='missing-key'),
        pytest.param('meta.env.deeper', None, id='path-through-a-string'),
        pytest.param('items[9]', None, id='index-out-of-range'),
        pytest.param('items.name', None, id='key-on-an-array'),
        pytest.param('meta[0]', None, id='index-on-an-object'),
        pytest.param('nothing', None, id='json-null'),
    ],
)
def test_lookup_should_resolve_a_path(path, expected):
    value = (
        '{"owner": "team-a", "meta": {"env": "prod", "x/y": "slash"}, "items": [{"name": "first"}, {"name": "second"}],'
        ' "a.b": "dotted", "count": 123, "ratio": 1.5, "flag": true, "empty": "", "nothing": null}'
    )
    assert Lookup(path=path).apply(value) == expected


@pytest.mark.unit
def test_lookup_should_treat_key_as_a_literal_name():
    assert Lookup('a.b[0]').apply('{"a.b[0]": "literal", "a": {"b": ["nested"]}}') == 'literal'


@pytest.mark.unit
def test_lookup_should_return_a_nested_object_as_json_text():
    assert Lookup('meta').apply('{"meta": {"env": "prod"}}') == '{"env":"prod"}'


@pytest.mark.unit
def test_lookup_should_serialize_path():
    assert Lookup(path='meta.env').to_dict() == {'Type': 'Lookup', 'Path': 'meta.env'}


@pytest.mark.unit
@pytest.mark.parametrize('kwargs', [{}, {'key': 'a', 'path': 'a'}], ids=['neither', 'both'])
def test_lookup_should_require_exactly_one_of_key_and_path(kwargs):
    with pytest.raises(ValueError, match='exactly one of key or path'):
        Lookup(**kwargs)


@pytest.mark.unit
@pytest.mark.parametrize('path', ['x/y', 'a..b', 'a[b]', ''])
def test_lookup_should_refuse_to_evaluate_a_path_it_cannot_parse(path):
    with pytest.raises(ValueError, match='Lookup path'):
        Lookup(path=path).apply('{}')


@pytest.mark.unit
def test_matches_should_accept_a_list_of_patterns():
    condition = Matches(['prod-[0-9]+', 'live'], source=A)
    assert condition.to_dict() == {'Matches': ['prod-[0-9]+', 'live'], 'Source': 'Tag:A'}
    assert condition.evaluate({'Tag:A': 'prod-1'})
    assert condition.evaluate({'Tag:A': 'live'})
    assert not condition.evaluate({'Tag:A': 'dev'})


@pytest.mark.unit
def test_matches_should_reject_an_unsupported_pattern_in_a_list():
    with pytest.raises(ValueError, match='lookahead'):
        A.matches(['ok', 'a(?=b)'])


# --- References between dimensions in a CostFormation ---


class Upstream(GroupDimension):
    source = A
    rules = [GroupRule('up', Equals('a'))]
    default_value = 'other'


class ByReference(GroupDimension):
    source = Ref('User:Defined:Upstream')
    rules = [GroupRule('hit', Equals('up'))]
    default_value = 'default'


class ByInstance(GroupDimension):
    source = Upstream()
    rules = [GroupRule('hit', Equals('up'))]
    default_value = 'default'


@pytest.mark.unit
@pytest.mark.parametrize('downstream', [ByReference, ByInstance])
@pytest.mark.parametrize(
    'inputs, expected',
    [
        pytest.param({'Tag:A': 'a'}, 'hit', id='evaluated'),
        pytest.param({'Tag:A': 'z'}, 'default', id='evaluated-no-match'),
        pytest.param({'Upstream': 'up'}, 'hit', id='pinned-by-id'),
        pytest.param({'User:Defined:Upstream': 'up'}, 'hit', id='pinned-by-reference'),
    ],
)
def test_costformation_should_resolve_a_dimension_by_id_or_reference(downstream, inputs, expected):
    formation = CostFormation([Upstream(), downstream()])
    assert formation.evaluate(inputs, downstream.__name__) == expected


@pytest.mark.unit
def test_costformation_should_accept_a_reference_as_the_output_dimension():
    assert CostFormation([Upstream()]).evaluate({'Tag:A': 'a'}, 'User:Defined:Upstream') == 'up'


@pytest.mark.unit
def test_costformation_should_detect_a_cycle_through_a_reference():
    class First(GroupDimension):
        source = Ref('User:Defined:Second')
        rules = [GroupRule('x', Equals('x'))]

    class Second(GroupDimension):
        source = First()
        rules = [GroupRule('x', Equals('x'))]

    with pytest.raises(ValueError, match='Cycle detected'):
        CostFormation([First(), Second()]).evaluate({}, 'First')


class MyElasticity(GroupDimension):
    override = Elasticity()
    rules = [GroupRule('Custom', A.equals('a'))]


class ReadsElasticity(GroupDimension):
    source = Elasticity()
    rules = [GroupByRule(source=Elasticity())]


@pytest.mark.unit
def test_costformation_should_redirect_an_overridden_global_dimension():
    formation = CostFormation([MyElasticity(), ReadsElasticity()])
    assert formation.evaluate({'Tag:A': 'a'}, 'ReadsElasticity') == 'Custom'
    assert formation.evaluate({'Elasticity': 'Storage'}, 'ReadsElasticity') == 'Storage'


@pytest.mark.unit
def test_costformation_should_not_confuse_a_dimension_with_a_core_source_of_the_same_id():
    core_region = Region()
    dimension = type(
        'Region', (GroupDimension,), {'source': core_region, 'rules': [GroupRule('US', core_region.begins_with('us-'))]}
    )
    assert CostFormation([dimension()]).evaluate({'Region': 'us-east-1'}, 'Region') == 'US'


class CustomRegion(GroupDimension):
    id = 'Region'
    source = Region()
    rules = [GroupRule('US', Region().begins_with('us-'))]


_READ_BOTH_REGIONS = [
    pytest.param([GroupRule('hit', CustomRegion().equals('US') & Region().equals('us-east-1'))], 'hit', id='custom-first'),
    pytest.param([GroupRule('hit', Region().equals('us-east-1') & CustomRegion().equals('US'))], 'hit', id='core-first'),
    pytest.param([GroupByRule(sources=[Region(), CustomRegion()])], 'us-east-1 US', id='group-by'),
    pytest.param([GroupByRule(sources=[Region(), CustomRegion()], transforms=[Lower()])], 'us-east-1 us', id='transformed'),
    pytest.param([GroupByRule(sources=[CustomRegion(), Region()], coalesce_sources=True)], 'US', id='coalesced'),
    pytest.param(
        [GroupRule('hit', Ref('User:Defined:Region').equals('US') & Ref('Region').equals('us-east-1'))], 'hit', id='ref'
    ),
]


@pytest.mark.unit
@pytest.mark.parametrize('rules, expected', _READ_BOTH_REGIONS)
def test_costformation_should_read_a_custom_and_a_core_dimension_with_the_same_id_separately(rules, expected):
    downstream = type('Downstream', (GroupDimension,), {'rules': rules, 'default_value': 'default'})
    assert CostFormation([CustomRegion(), downstream()]).evaluate({'Region': 'us-east-1'}, 'Downstream') == expected


@pytest.mark.unit
@pytest.mark.parametrize('source', [Elasticity(), Ref('CZ:Defined:Elasticity')], ids=['typed', 'ref'])
@pytest.mark.parametrize(
    'inputs, expected',
    [
        pytest.param({'Tag:A': 'a'}, 'Custom', id='override-evaluated'),
        pytest.param({'Elasticity': 'Storage'}, 'Storage', id='pinned-by-id'),
        pytest.param({'CZ:Defined:Elasticity': 'Storage'}, 'Storage', id='pinned-by-reference'),
        pytest.param({'MyElasticity': 'Storage'}, 'Storage', id='override-pinned'),
    ],
)
def test_costformation_should_accept_an_input_for_an_overridden_dimension_however_it_is_read(source, inputs, expected):
    downstream = type('Downstream', (GroupDimension,), {'rules': [GroupByRule(source=source)]})
    assert CostFormation([MyElasticity(), downstream()]).evaluate(inputs, 'Downstream') == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    'path, expected',
    [
        ('meta."\'owner\'"', 'single'),
        ('meta["\'owner\'"]', 'single'),
        ('meta[\'"owner"\']', 'double'),
        ('meta."owner"', 'plain'),
        ("meta['owner']", 'plain'),
    ],
)
def test_lookup_should_remove_only_the_enclosing_quotes_from_a_name(path, expected):
    value = '{"meta": {"\'owner\'": "single", "\\"owner\\"": "double", "owner": "plain"}}'
    assert Lookup(path=path).apply(value) == expected


# --- Custom rule types ---


class CustomRule(Rule):
    """A rule type defined outside the library, which implements only the public methods."""

    def evaluate(self, data, dim_source):
        value = data.get(dim_source.get_id()) if dim_source is not None else 'no source'
        return f'custom {value}' if value else None

    def to_dict(self):
        return {'Type': 'Group', 'Name': 'custom'}


class CustomGroupRule(GroupRule):
    def evaluate(self, data, dim_source):
        name = super().evaluate(data, dim_source)
        return f'custom {name}' if name else None


@pytest.mark.unit
@pytest.mark.parametrize(
    'attributes, data, expected',
    [
        pytest.param({'source': A}, {'Tag:A': 'x'}, 'custom x', id='one-source'),
        pytest.param({'source': [A, B]}, {'Tag:B': 'y'}, 'custom y', id='tries-each-source'),
        pytest.param({'source': A, 'transforms': [Upper()]}, {'Tag:A': 'x'}, 'custom X', id='transformed-source'),
        pytest.param({}, {}, 'custom no source', id='no-source'),
        pytest.param({'source': A, 'default_value': 'none'}, {}, 'none', id='no-match'),
    ],
)
def test_dimension_should_use_a_custom_rules_evaluate(attributes, data, expected):
    assert _evaluate(data, rules=[CustomRule()], **attributes) == expected


@pytest.mark.unit
@pytest.mark.parametrize('data, expected', [({'Tag:B': 'x'}, 'custom match'), ({'Tag:A': 'y'}, 'later')])
def test_dimension_should_use_an_overridden_evaluate_of_a_built_in_rule(data, expected):
    rules = [CustomGroupRule('match', Equals('x')), GroupRule('later', HasValue(True, source=A))]
    assert _evaluate(data, source=[A, B], rules=rules) == expected
