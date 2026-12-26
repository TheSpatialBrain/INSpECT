import random
import numpy as np
import pytest
from core.crud import LabelFilter
from core.order import SnippetOrder

FILTER = LabelFilter(all_of=('move - walk',))


def uids(order):
    return [seg.uid for seg in order.segments]


@pytest.fixture
def vb(make_vb):
    "Snippets 0 to 5. The ones that each user has seen are different"
    mine, yours = ('me', 'd', ['move - walk']), ('you', 'd', ['move - run'])
    return make_vb([mine], [], [mine, yours], [yours], [], [])


def test_without_file():
    order = SnippetOrder()
    assert order.current is None and len(order) == 0 and not order.has_position(0)


def test_order_of_the_file_until_there_is_a_user(vb):
    order = SnippetOrder(vb)
    assert uids(order) == ['0', '1', '2', '3', '4', '5'] and order.current is vb.segments[0]


def test_start_with_the_snippets_that_the_user_has_not_seen(vb):
    order = SnippetOrder(vb)
    order.start('me')
    assert set(uids(order)[:4]) == {'1', '3', '4', '5'} and set(uids(order)[4:]) == {'0', '2'}
    assert order.position == 0 and order.user == 'me'
    assert order.has_position(5) and not order.has_position(6) and not order.has_position(-1)


@pytest.mark.parametrize('current, stay, moves', [
    ('1', False, False),  # The other user has not seen it
    ('3', False, True),
    ('3', True, False),
])
def test_change_user(vb, current, stay, moves):
    order = SnippetOrder(vb)
    order.start('me')
    order.position = uids(order).index(current)
    assert order.change_user('you', stay) == moves
    assert order.position == 0 and order.user == 'you'
    assert (order.current.uid == current) != moves
    assert sorted(uids(order)) == ['0', '1', '2', '3', '4', '5']


def test_user_who_has_seen_everything_stays_on_the_same_snippet(make_vb):
    order = SnippetOrder(make_vb(*[[('me', 'd', ['a - b'])]] * 3))
    order.position = 2
    assert not order.change_user('me') and order.current.uid == '2'


def test_filter(vb):
    order = SnippetOrder(vb)
    order.position = 2
    assert not order.set_filter(FILTER, [0, 2])  # Stays on the same one
    assert uids(order) == ['0', '2'] and order.position == 1 and order.filter == FILTER
    assert not order.remove_filter()
    assert len(order) == 6 and order.position == 2 and order.filter is None
    order.position = 5
    assert order.set_filter(FILTER, [0, 2]) and order.current.uid == '0'


def test_new_snippets_are_the_next_ones(vb, segment):
    order = SnippetOrder(vb)
    order.position = 2
    order.set_filter(FILTER, [0, 2])
    vb.segments += type(vb).model_validate({'segments': [segment('6'), segment('7')]}).segments
    order.add_new_segments()
    assert order.current.uid == '2' and order.filter is None
    assert uids(order)[:3] == ['0', '1', '2'] and set(uids(order)[3:5]) == {'6', '7'}
    assert uids(order)[5:] == ['3', '4', '5']


def test_always_consistent(vb):
    "Random changes: the snippets are all there, and only move when it is expected"
    generator = random.Random(0)
    order = SnippetOrder(vb)
    for _ in range(2000):
        before = order.current
        action = generator.choice(['go', 'user', 'filter', 'remove'])
        moved = False
        if action == 'go':
            order.position = generator.randrange(len(order))
            before = order.current
        elif action == 'user':
            moved = order.change_user(generator.choice(['me', 'you', '']), generator.random() < .5)
        elif action == 'filter':
            matching = generator.sample(range(6), generator.randint(1, 6))
            moved = order.set_filter(FILTER, matching)
            assert sorted(uids(order)) == sorted(str(ix) for ix in matching)
        else:
            assert not order.remove_filter()
        assert order.has_position(order.position)
        assert (order.current is before) != moved
        assert order.filter is not None or sorted(uids(order)) == ['0', '1', '2', '3', '4', '5']
        assert np.array_equal(np.sort(order._all), np.arange(6))
