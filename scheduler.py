"""Preferred and optimistic neighbor selection (SECOND HALF, after the midpoint).

Keep these as pure functions so they can be unit tested with a seeded
random.Random. PeerProcess will run two timer threads:
  every p seconds: select_preferred(), send unchoke/choke only on changes,
                   log preferred_neighbors when the set changes, reset rates
  every m seconds: select_optimistic(), send unchoke, log optimistic_neighbor

Download rate = bytes received from a neighbor during the previous unchoking
interval. PeerState will need a record_download(nid, nbytes) counter for this.
"""

import random


def select_preferred(interested: list[int], rates: dict[int, float], k: int,
                     have_complete_file: bool, rng: random.Random) -> list[int]:
    """Return up to k neighbor IDs from `interested`.

    If have_complete_file: pick k at random. Otherwise: highest rates first,
    with ties broken randomly (e.g. shuffle with rng, then stable-sort by rate
    descending).
    """
    raise NotImplementedError  # TODO(team, second half)


def select_optimistic(choked_and_interested: list[int],
                      rng: random.Random) -> int | None:
    """Return one random ID from the candidates, or None if there are none."""
    raise NotImplementedError  # TODO(team, second half)
