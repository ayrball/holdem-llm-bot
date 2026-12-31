"""Small, fast seven-card ranking for scripts and styles. Standard library only.

Cards are ints: 4*rank + suit, rank 0 = deuce, suits in the order "shdc".
A higher rank() value wins. Equal values tie.
"""
RANKS, SUITS = "23456789TJQKA", "shdc"
DECK = tuple(r+s for r in RANKS for s in SUITS)
IDS = {c: i for i, c in enumerate(DECK)}


def _tables():
    high, straight, five = [0]*8192, [-1]*8192, [0]*8192
    for m in range(1, 8192):
        high[m] = m.bit_length()-1
        for top in range(12, 3, -1):
            if m >> (top-4) & 31 == 31:
                straight[m] = top
                break
        else:
            if m & 4111 == 4111:
                straight[m] = 3
        rest, value = m, 0
        for shift in (16, 12, 8, 4, 0):
            if not rest:
                break
            top = rest.bit_length()-1
            value |= top << shift
            rest ^= 1 << top
        five[m] = value
    return high, straight, five


HIGH, STRAIGHT, FIVE = _tables()


def rank(cards):
    """Rank the best five of five to seven cards."""
    ones = pairs = trips = quads = 0
    suits = [0, 0, 0, 0]
    for c in cards:
        b = 1 << (c >> 2)
        quads |= trips & b
        trips |= pairs & b
        pairs |= ones & b
        ones |= b
        suits[c & 3] |= b
    for s in suits:
        if s.bit_count() >= 5:
            if STRAIGHT[s] >= 0:
                return 8 << 20 | STRAIGHT[s] << 16
            return 5 << 20 | FIVE[s]
    if quads:
        q = HIGH[quads]
        return 7 << 20 | q << 16 | HIGH[ones ^ 1 << q] << 12
    if trips:
        t = HIGH[trips]
        rest = pairs ^ 1 << t
        if rest:
            return 6 << 20 | t << 16 | HIGH[rest] << 12
    if STRAIGHT[ones] >= 0:
        return 4 << 20 | STRAIGHT[ones] << 16
    if trips:
        return 3 << 20 | t << 16 | FIVE[ones ^ 1 << t] >> 4 & 0xff00
    if pairs:
        p = HIGH[pairs]
        rest = pairs ^ 1 << p
        if rest:
            q = HIGH[rest]
            return 2 << 20 | p << 16 | q << 12 | HIGH[ones ^ 1 << p ^ 1 << q] << 8
        return 1 << 20 | p << 16 | FIVE[ones ^ 1 << p] >> 4 & 0xfff0
    return FIVE[ones]
