"""Exact score and RNG regression checks. No model training or network calls."""
import random

import numpy as np
import pytest
from pokerkit import StandardHighHand
from engine.cards import CANONICAL_DECK as DECK
from eval.cuda_equity import CudaEquity
from eval.external_matches import UPSTREAM, players
import riverlab


@pytest.fixture(scope="module")
def gpu():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("requires NVIDIA CUDA")
    return CudaEquity()


def example_rows():
    # Wheel, straight flush, shared quads, two trips, three pairs,
    # board plays, flush kickers, two pairs and a wheel straight flush.
    for cards in ("As2d6s7d3c4d5h8cKd","KsQsJs9sTs8s7s6s5s",
                  "KsQdAd2d2h2s2c3d4c","2s3hAcAh2d2c3d3cKd",
                  "As3c4s5c2d2c3d4d5d","2s2c4c6dThJhQhKhAh",
                  "7h3h6h5hAhKh4h2hJs","3s4s6d7c3h4c6c7dAs",
                  "As2s6c7c3s4s5s9hTd","QsJsAsAdKcKdKhKs2s"):
        yield [DECK.index(cards[i:i+2]) for i in range(0,len(cards),2)]
    rng = random.Random(59271)
    for _ in range(2048):
        yield rng.sample(range(52),9)


def compare(row, score):
    a,b = score(row[:2],row[4:]),score(row[2:4],row[4:])
    return int(a>b) - int(a<b)


def test_standard(gpu):
    def score(pair, board):
        return StandardHighHand.from_game("".join(DECK[i] for i in pair),"".join(DECK[i] for i in board))
    rows = list(example_rows())
    np.testing.assert_array_equal(gpu.compare(rows),[compare(r,score) for r in rows])
    with pytest.raises(ValueError):
        gpu.compare([[0]*9])


def test_equity(gpu):
    for n in (0,3,4,5):
        args = riverlab.equity_cards(("Ad","Ah"),("2s","Kd","Ts","Ac","As")[:n])
        assert gpu.equity(*args)==riverlab.random_hand_equity(*args)
        if n==5:
            assert gpu.cannot_lose(*args)==riverlab.cannot_lose(*args)


@pytest.mark.skipif(not UPSTREAM.exists(),reason="needs pinned local opponent")
def test_opponent(gpu):
    players()
    from pypokerengine.utils.card_utils import gen_cards, estimate_hole_card_win_rate
    from pypokerengine.engine.hand_evaluator import HandEvaluator

    deck = gen_cards([c[1].upper()+c[0] for c in DECK])
    def score(pair, board):
        return HandEvaluator.eval_hand([deck[i] for i in pair],[deck[i] for i in board])
    rows = list(example_rows())
    np.testing.assert_array_equal(gpu.compare(rows,legacy=True),[compare(r,score) for r in rows])
    saved = random.getstate()
    try:
        for n in (0,3,4,5):
            args = 1000,2,gen_cards(["DA","HK"]),gen_cards(["S2","DK","HT","CA","SA"])[:n]
            random.seed(8325+n)
            rate = estimate_hole_card_win_rate(*args)
            state = random.getstate()
            random.seed(8325+n)
            assert gpu.honest(*args)==rate
            assert random.getstate()==state
    finally:
        random.setstate(saved)
