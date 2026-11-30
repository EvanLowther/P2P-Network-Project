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
  candidates = list(interested) #copy so we dont change callers list
  rng.shuffle(candidates) #randomize the preferred neghibors 

  if not have_complete_file:
    #Highest download rate first
    candidates.sort(key = lambda nid: rates.get(nid, 0), reverse = True)
  return candidates[:k]

def select_optimistic(choked_and_interested: list[int],
        rng: random.Random) -> int | None:
    #if there is nothing to unchoke then we return None
    if not choked_and_interested:
      return None
    #pick cadidate at random, euqal chance of being choosen 
    return rng.choice(choked_and_interested)

