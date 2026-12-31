"""Optional GPU hand comparisons for the local match benchmark only.

The CPU controls the game and all random draws. Standard mode compares best
five-card hands. Legacy mode reproduces the pinned HonestPlayer's evaluator,
including its private-card tie breaks, lack of ace-low runs and ties as wins.
"""
from functools import lru_cache
from itertools import combinations
import random

import numpy as np

from engine.cards import CANONICAL_DECK
from riverlab import EQUITY_SAMPLES

IDS = {c:i for i,c in enumerate(CANONICAL_DECK)}
# PyPokerEngine orders its deck by suit, with aces first.
UPSTREAM = np.array([4*((i%13-1)%13) + i//13 for i in range(52)], dtype=np.int64)

# Six bits per card, private cards first. Compare category, main ranks,
# kickers and (legacy mode only) hole cards. Rank masks sort lexicographically
# when comparing groups with equal cardinality.
CODE = r"""
template <typename T> T riverlab_rank(T packed) {
    bool legacy = (packed >> 42) != 0;
    unsigned mask=0, pairs=0, trips=0, quads=0;
    unsigned suits[4] = {0,0,0,0};
    for (int i=0; i<7; ++i) {
        unsigned c = (packed >> (6*i)) & 63;
        unsigned b = 1u << (c>>2);
        quads |= trips & b;
        trips |= pairs & b;
        pairs |= mask & b;
        mask |= b;
        suits[c&3] |= b;
    }
    unsigned flush=0;
    for (int i=0; i<4; ++i) if (__popc(suits[i])>=5) flush=suits[i];
    unsigned runs=flush ? flush : mask;
    unsigned straight=runs & (runs<<1) & (runs<<2) & (runs<<3) & (runs<<4);
    if (!legacy && (runs & 4111u)==4111u) straight |= 8u;
    unsigned topTrip=trips ? (1u << (31-__clz(trips))) : 0;
    unsigned cat=0, main=0, other=0;
    int keep=0;
    if (straight && flush) {cat=8; main=31-__clz(straight);}
    else if (quads) {cat=7; main=quads; other=mask^main; keep=1;}
    else if (topTrip && (pairs ^ topTrip)) {
        cat=6; main=topTrip; other=pairs^main; keep=1;
    }
    else if (flush) {cat=5; other=flush; keep=legacy?1:5;}
    else if (straight) {cat=4; main=31-__clz(straight);}
    else if (trips) {cat=3; main=trips; other=mask^main; keep=2;}
    else if (__popc(pairs)>=2) {
        cat=2; main=pairs;
        if (__popc(main)>2) main &= main-1;
        other=mask^main; keep=1;
    }
    else if (pairs) {cat=1; main=pairs; other=mask^main; keep=3;}
    else {other=mask; keep=5;}
    if (legacy && cat!=6 && cat!=5) other=0;
    while (__popc(other)>keep) other &= other-1;
    // Upstream compares the sorted private ranks even when they form a pair.
    unsigned r0=(packed & 63)>>2, r1=((packed>>6) & 63)>>2;
    unsigned tie = (r0>r1) ? (r0*16+r1) : (r1*16+r0);
    return (T(cat)<<34) | (T(main)<<21) | (T(other)<<8) | (legacy?tie:0);
}
"""


class CudaEquity:
    def __init__(self):
        import torch
        from torch.cuda.jiterator import _create_jit_fn
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA unavailable")
        self.rank = _create_jit_fn(CODE)
        self.samples = 0

    def compare(self, cards, legacy=False):
        """Rows contain two private pairs followed by a complete board."""
        import torch
        cards = np.asarray(cards, dtype=np.int64)
        if cards.ndim != 2 or cards.shape[1]!=9 or len(cards)==0:
            raise ValueError("Expected N x 9 cards")
        if np.any((cards<0)|(cards>=52)) or np.any(np.diff(np.sort(cards, axis=1),axis=1)==0):
            raise ValueError("Expected distinct cards in 0..51")
        board = cards[:,4:] @ np.array([1<<i for i in (12,18,24,30,36)])
        if legacy:
            board |= 1<<42
        packed = board + cards[:,0:4:2].T + 64*cards[:,1:4:2].T
        ranks = self.rank(torch.as_tensor(packed, device="cuda")).cpu().numpy()
        self.samples += len(cards)
        return np.sign(ranks[0]-ranks[1])

    @lru_cache(maxsize=256)
    def outcomes(self, hole, board):
        known = (*hole,*board)
        deck = [i for c,i in IDS.items() if c not in known]
        if len(board)==5:
            draws = list(combinations(deck,2))
        else:
            rng = random.Random("".join(known))
            draws = [rng.sample(deck,7-len(board)) for _ in range(EQUITY_SAMPLES)]
        cards = np.empty((len(draws),9),dtype=np.int64)
        cards[:,:2] = [IDS[c] for c in hole]
        cards[:,4:4+len(board)] = [IDS[c] for c in board]
        cards[:,2:4] = [d[:2] for d in draws]
        if len(board)<5:
            cards[:,4+len(board):] = [d[2:] for d in draws]
        result = self.compare(cards)
        return (len(result)+int(result.sum()))/(2*len(result)), bool(result.min()>=0)

    def equity(self, hole, board):
        return self.outcomes(hole,board)[0]

    def cannot_lose(self, hole, board):
        if len(board)!=5:
            raise ValueError("Expected a river")
        return self.outcomes(hole,board)[1]

    def honest(self, nb_simulation, nb_player, hole_card, community_card=None):
        if nb_player!=2 or nb_simulation<1:
            raise ValueError("Expected heads-up samples")
        hole = [c.to_id()-1 for c in hole_card]
        board = [c.to_id()-1 for c in (community_card or [])]
        available = np.delete(UPSTREAM, hole+board)
        n = 5-len(board)
        # Preserve both random.sample calls per trial and the original deck order.
        # Map each opponent index past removed board cards in ascending order.
        base, remaining = range(len(available)), range(45)
        draws = np.array([random.sample(base,n)+random.sample(remaining,2)
                          for _ in range(nb_simulation)],dtype=np.int64)
        opp = draws[:,n:]
        for removed in np.sort(draws[:,:n],axis=1).T:
            opp += opp >= removed[:,None]
        cards = np.empty((nb_simulation,9),dtype=np.int64)
        cards[:,:2] = UPSTREAM[hole]
        cards[:,2:4] = available[opp]
        cards[:,4:4+len(board)] = UPSTREAM[board]
        cards[:,4+len(board):] = available[draws[:,:n]]
        return float((self.compare(cards,legacy=True)>=0).mean())
