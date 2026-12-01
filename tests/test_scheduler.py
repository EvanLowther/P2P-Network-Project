import random

from scheduler import select_preferred, select_optimistic


def test_preferred_highest_rates_only_interested():
    preferred = select_preferred(
        [1, 2, 3],
        {1: 20, 2: 10, 3: 30, 4: 100},
        2,
        False,
        random.Random(0)
    )

    assert preferred == [3, 1]


def test_preferred_ties_are_random():
    picks = {
        select_preferred(
            [1, 2, 3],
            {},
            1,
            False,
            random.Random(seed)
        )[0]
        for seed in range(30)
    }

    assert picks == {1, 2, 3}


def test_complete_seed_does_not_rank_rates():
    picks = {
        select_preferred(
            [1, 2, 3],
            {1: 100, 2: 0, 3: 0},
            1,
            True,
            random.Random(seed)
        )[0]
        for seed in range(30)
    }

    assert picks == {1, 2, 3}


def test_fewer_interested_than_k_and_empty():
    assert select_preferred(
        [1], {}, 3, False, random.Random(0)
    ) == [1]

    assert select_preferred(
        [], {}, 3, False, random.Random(0)
    ) == []

    assert select_preferred(
        [1], {}, 0, False, random.Random(0)
    ) == []


def test_optimistic_selects_only_candidates_and_handles_empty():
    assert select_optimistic(
        [], random.Random(0)
    ) is None

    assert select_optimistic(
        [2], random.Random(0)
    ) == 2

    picks = {
        select_optimistic(
            [2, 3, 4],
            random.Random(seed)
        )
        for seed in range(30)
    }

    assert picks == {2, 3, 4}