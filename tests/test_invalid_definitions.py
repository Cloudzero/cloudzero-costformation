# SPDX-FileCopyrightText: Copyright (c) CloudZero, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Definitions that CloudZero rejects are rejected by the library too."""

import pytest

from costformation import (
    AcrossElements,
    AllocationDimension,
    CostFormation,
    ForEachElementOf,
    GroupByRule,
    GroupDimension,
    GroupRule,
    HasValue,
    Matches,
    MetadataRule,
    Tag,
)

A, B = Tag('A'), Tag('B')
NAMELESS = GroupRule('', HasValue())
MULTI_SOURCE_ERROR = 'GroupRule without a name'


def _group(name='Dim', **attributes):
    return type(name, (GroupDimension,), {'source': A, 'rules': [GroupRule('any', HasValue())], **attributes})


@pytest.mark.unit
def test_cost_formation_should_reject_duplicate_dimension_ids():
    with pytest.raises(ValueError, match="more than one dimension with ID: 'Team'"):
        CostFormation([_group('Team')(), _group('Other', id='Team')(), _group('Unique')()])


@pytest.mark.unit
@pytest.mark.parametrize('pattern', ['(?:abc)', 'x(?:a|b)+', ['ok', '(?:abc)']])
def test_matches_should_reject_non_capturing_groups(pattern):
    with pytest.raises(ValueError, match='non-capturing group'):
        Matches(pattern)


@pytest.mark.unit
def test_matches_should_accept_optional_literal_parenthesis_before_colon():
    assert Matches(r'a\(?:b', source=A).evaluate({'Tag:A': 'a(:b'})


@pytest.mark.unit
@pytest.mark.parametrize(
    'values, invalid',
    [
        pytest.param(['ok', 'my_web'], 'my_web', id='plain'),
        pytest.param([{'my.name': ['web']}], 'my.name', id='group-name'),
        pytest.param([{'name': ['web', 'a/b']}], 'a/b', id='nested'),
        pytest.param([''], '', id='empty'),
        pytest.param(['web\n'], 'web\n', id='trailing-newline'),
        pytest.param(['café'], 'café', id='non-ascii'),
    ],
)
def test_metadata_rule_should_reject_values_with_unsupported_characters(values, invalid):
    with pytest.raises(ValueError, match='letters, numbers, spaces and dashes') as error:
        MetadataRule(A, values)
    assert repr(invalid) in str(error.value)


@pytest.mark.unit
def test_metadata_rule_should_accept_letters_numbers_spaces_and_dashes():
    MetadataRule(A, ['My web-2', {'Group 1': ['-x-', 'Y 2']}])


@pytest.mark.unit
def test_group_dimension_should_reject_description_over_500_characters():
    dimension = _group(description='d' * 501)
    with pytest.raises(ValueError, match='description is 501 characters; the limit is 500'):
        dimension().to_dict()
    with pytest.raises(ValueError, match='description is 501 characters'):
        dimension.evaluate({'Tag:A': 'x'})
    assert _group(description='d' * 500)().to_dict()['Description'] == 'd' * 500


@pytest.mark.unit
def test_allocation_dimension_should_reject_description_over_500_characters():
    dimension = type('Alloc', (AllocationDimension,), {'streams': ['s'], 'description': 'd' * 501})
    with pytest.raises(ValueError, match='description is 501 characters'):
        dimension().to_dict()


@pytest.mark.unit
@pytest.mark.parametrize('sources', [{'source': [A, B]}, {'sources': [A, B]}])
def test_nameless_group_rule_should_reject_several_sources_without_coalesce(sources):
    with pytest.raises(ValueError, match=MULTI_SOURCE_ERROR):
        GroupRule('', HasValue(), **sources)
    GroupRule('', HasValue(), **sources, coalesce_sources=True)
    GroupRule('named', HasValue(), **sources)


@pytest.mark.unit
def test_nameless_group_rule_should_reject_several_sources_inherited_from_dimension():
    dimension = _group(source=[A, B], rules=[NAMELESS])
    with pytest.raises(ValueError, match=MULTI_SOURCE_ERROR):
        dimension().to_dict()
    with pytest.raises(ValueError, match=MULTI_SOURCE_ERROR):
        dimension.evaluate({'Tag:A': 'x', 'Tag:B': 'y'})


@pytest.mark.unit
@pytest.mark.parametrize(
    'attributes',
    [
        pytest.param({'source': [A]}, id='one-source'),
        pytest.param({'source': [A, B], 'coalesce_sources': True}, id='coalesced'),
        pytest.param({'source': [A, B], 'rules': [GroupRule('', HasValue(), source=A)]}, id='rule-has-its-own-source'),
        pytest.param({'source': [A, B], 'rules': [GroupByRule(source=A)]}, id='other-rule-type'),
    ],
)
def test_group_dimension_should_accept_nameless_group_rule_with_one_source_to_read(attributes):
    dimension = _group(**{'rules': [NAMELESS], **attributes})
    assert dimension().to_dict()
    assert dimension.evaluate({'Tag:A': 'x', 'Tag:B': 'y'}) == 'x'


@pytest.mark.unit
@pytest.mark.parametrize('block', [AcrossElements, ForEachElementOf])
def test_allocation_elements_should_reject_nameless_group_rule_over_several_sources(block):
    with pytest.raises(ValueError, match=MULTI_SOURCE_ERROR):
        block(sources=[A, B], rules=[NAMELESS])
    block(sources=[A, B], coalesce_sources=True, rules=[NAMELESS])


@pytest.mark.unit
@pytest.mark.parametrize('pattern', ['[(?:]', '[(?=]', '[(?i)]', '[*?]', '[^(?:]', '[](?:]', r'[\](?:]', '[[:alpha:](?:]'])
def test_matches_should_accept_special_characters_in_brackets(pattern):
    expected = '=' if pattern == '[^(?:]' else '?'
    assert Matches(pattern, source=A).evaluate({'Tag:A': expected})


@pytest.mark.unit
@pytest.mark.parametrize('pattern', [r'\[(?:a)', '[a](?:b)', r'[\\](?:b)', '[[](?:a)', r'\\(?:a)', r'[\1]'])
def test_matches_should_reject_unsupported_syntax_next_to_brackets_and_backslashes(pattern):
    with pytest.raises(ValueError, match='non-capturing group|backreference'):
        Matches(pattern)
