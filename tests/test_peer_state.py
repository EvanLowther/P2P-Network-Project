import random

from peer_state import PeerState

N = 10


def leecher(seed=0):
    return PeerState(N, has_file=False, rng=random.Random(seed))


def test_initial_bitfields():
    seed = PeerState(N, has_file=True, rng=random.Random(0))
    assert seed.am_complete() and seed.piece_count() == N
    s = leecher()
    assert not s.am_complete() and s.piece_count() == 0
    assert s.my_bitfield() == [False] * N


def test_my_bitfield_is_a_copy():
    s = leecher()
    bits = s.my_bitfield()
    bits[0] = True
    assert not s.has_piece(0)


def test_neighbor_without_bitfield_has_nothing():
    s = leecher()
    s.add_neighbor(1002)
    assert not s.is_interesting(1002)
    assert s.pick_request(1002) is None


def test_interest_follows_have():
    s = leecher()
    s.add_neighbor(1002)
    s.neighbor_got_piece(1002, 4)
    assert s.is_interesting(1002)
    s.complete_piece(1002, 4)
    assert not s.is_interesting(1002)


def test_pick_request_only_valid_pieces():
    s = leecher(seed=1)
    s.add_neighbor(1002)
    bits = [i % 2 == 0 for i in range(N)]  # neighbor has even pieces
    s.set_neighbor_bitfield(1002, bits)
    s.complete_piece(1002, 0)  # we already have piece 0
    seen = set()
    for _ in range(4):
        i = s.pick_request(1002)
        assert i in {2, 4, 6, 8} and i not in seen
        seen.add(i)
        s.complete_piece(1002, i)
    assert s.pick_request(1002) is None


def test_one_outstanding_request_per_neighbor():
    s = leecher()
    s.add_neighbor(1002)
    s.set_neighbor_bitfield(1002, [True] * N)
    assert s.pick_request(1002) is not None
    assert s.pick_request(1002) is None


def test_two_neighbors_never_get_same_piece():
    s = leecher()
    for nid in (1002, 1003):
        s.add_neighbor(nid)
        s.set_neighbor_bitfield(nid, [True, True] + [False] * (N - 2))
    a = s.pick_request(1002)
    b = s.pick_request(1003)
    assert {a, b} == {0, 1}


def test_release_request_frees_piece():
    s = leecher()
    for nid in (1002, 1003):
        s.add_neighbor(nid)
        s.set_neighbor_bitfield(nid, [True] + [False] * (N - 1))
    assert s.pick_request(1002) == 0
    assert s.pick_request(1003) is None  # piece 0 is taken
    assert s.release_request(1002) == 0  # 1002 choked us
    assert s.release_request(1002) is None
    assert s.pick_request(1003) == 0


def test_random_selection_uses_rng():
    def first_pick(seed):
        s = leecher(seed)
        s.add_neighbor(1002)
        s.set_neighbor_bitfield(1002, [True] * N)
        return s.pick_request(1002)

    assert first_pick(42) == first_pick(42)
    assert len({first_pick(seed) for seed in range(20)}) > 1


def test_complete_piece_counts_and_ignores_duplicates():
    s = leecher()
    s.add_neighbor(1002)
    assert s.complete_piece(1002, 3) == 1
    assert s.complete_piece(1002, 3) == 1
    assert s.complete_piece(1002, 5) == 2


def test_interested_neighbors():
    s = leecher()
    s.add_neighbor(1002)
    s.add_neighbor(1003)
    s.set_neighbor_interested(1002, True)
    s.set_neighbor_interested(1003, True)
    s.set_neighbor_interested(1003, False)
    assert s.interested_neighbors() == [1002]


def test_everyone_complete():
    s = PeerState(N, has_file=True, rng=random.Random(0))
    s.add_neighbor(1002)
    assert not s.everyone_complete([1002, 1003])  # 1003 not connected yet
    s.add_neighbor(1003)
    s.set_neighbor_bitfield(1003, [True] * N)
    assert not s.everyone_complete([1002, 1003])
    s.set_neighbor_bitfield(1002, [True] * (N - 1) + [False])
    s.neighbor_got_piece(1002, N - 1)
    assert s.neighbor_complete(1002)
    assert s.everyone_complete([1002, 1003])


def test_not_complete_while_we_are_missing_pieces():
    s = leecher()
    s.add_neighbor(1001)
    s.set_neighbor_bitfield(1001, [True] * N)
    assert not s.everyone_complete([1001])

def test_late_piece_does_not_clear_new_pending_request():
    s = leecher()
    s.add_neighbor(1002)

    s.set_neighbor_bitfield(
        1002, [True] + [False] * (N - 1)
    )

    assert s.pick_request(1002) == 0
    s.release_request(1002)

    s.set_neighbor_bitfield(
        1002, [False, True] + [False] * (N - 2)
    )

    assert s.pick_request(1002) == 1

    s.complete_piece(1002, 0)

    assert s.pending == {1002: 1}
    assert s.requested == {1}


def test_late_piece_does_not_clear_other_neighbors_reservation():
    s = leecher()

    for nid in (1002, 1003):
        s.add_neighbor(nid)
        s.set_neighbor_bitfield(
            nid, [True] + [False] * (N - 1)
        )

    assert s.pick_request(1002) == 0

    s.release_request(1002)

    assert s.pick_request(1003) == 0

    s.complete_piece(1002, 0)

    assert s.pending == {1003: 0}
    assert s.requested == {0}

    assert s.complete_piece(1003, 0) == 1

    assert not s.pending
    assert not s.requested


def test_download_rates_reset_each_interval():
    s = leecher()

    s.record_download(1002, 10)
    s.record_download(1002, 20)
    s.record_download(1003, 5)

    assert s.take_rates() == {
        1002: 30.0,
        1003: 5.0
    }

    assert s.take_rates() == {}