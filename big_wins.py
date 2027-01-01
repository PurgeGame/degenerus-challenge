"""One big luckbox or card win at a time, with its real roll. opponents.py spreads your luckbox tickets evenly over the levels, which is right for many small ones, but not for a few huge ones.
  onebox(p, 'me', 500)            one luckbox of 500 ETH, bought: the money goes into the pools, then it rolls once
  onebox(p, 'me', 500, n=10)      ten of them in one order
  wonbox(p, 'me', 900)            a luckbox of 900 ETH won with a card: no money goes in
  card(p, 'me', .05)              one card bet in ETH, with its win (own card, own luck)
  crowd(p, 'me', 300)             300 ETH of small card bets on one symbol for one random number: they all win or lose together
Pick a roll with force=(offset, multiplier), and say how rare it is. Everything returns {level: ETH worth of tickets}.
The rules (contracts/modules/DegenerusGameLootboxModule.sol): 40% of boxes roll tickets, all for one level: 75% for this one or the nine after it, 25% for the 89 after those.
At most a tenth of the futurepool (never under 10 ETH) of one box rolls tickets. The rest gets one second roll: sDGNRS, WWXRP, FLIP or craps passes, never tickets.
The luckbox of a card win rolls tickets for at most three times the ETH the win paid. The rest gets the second roll too.
Left out: what sDGNRS, WWXRP and craps passes are worth. FLIP counts at what it buys, up to 5,000,000 an order."""
import random
from opponents import *
from card_odds import D as ODDS, parts, roi
def luck(r):                                             # what tickets get multiplied by
    u = r.random()
    for c, a, b in ((.01, 4, 6.5), (.04, 2, 3.5), (.20, 1, 1.6), (.45, .5923, .9923), (.30, .36, .72)):
        if u < c: return a + (b - a) * u / c
        u -= c
    return .5
def chance_of(offset, multiplier):                       # about how likely it is that a box rolls tickets at least this good for exactly this level
    t = 0
    for c, a, b in ((.01, 4, 6.5), (.04, 2, 3.5), (.20, 1, 1.6), (.45, .5923, .9923), (.30, .36, .72)): t += c * min(max((b - multiplier) / (b - a), 0), 1)
    return .4 * (.75 / 10 if offset < 10 else .25 / 89) * t
def _flip(r, eth): return eth * (r.choice([.4388 + .036 * k for k in range(16)]) if r.random() < .8 else 2.3199 + .7125 * r.randrange(4))
def _roll(p, who, main, r, force=None, spin=True, most=1e99):       # one roll of `main` ETH, with tickets for at most `most` of it: (tickets as {level: ETH}, FLIP in ETH)
    g = p.g; L = g.sale(); k = r.randrange(20) if force is None else 0
    off, m = force if force else (r.randrange(10) if r.random() < .75 else 10 + r.randrange(89), luck(r))
    budget = lambda eth: eth * 1.9678 * (1.375 if off >= 10 else .875) * m
    if k < 8 or k == 19 and not spin:
        part = min(main, most, max(g.future, 100) / 10); k2 = 8 + r.randrange(11); rest = main - part
        return {L + off: budget(part)}, _flip(r, rest) if rest > 0 and k2 in (14, 17, 18) else 0.0
    if k in (14, 17, 18): return {}, _flip(r, main)
    if k == 19: return card(p, who, budget(main), r=r, paid=False), 0.0
    return {}, 0.0
def _give(p, who, got):
    for l, t in got.items(): p.g.tix[l][who] += t / price(l)
def _boxes(p, who, sizes, r, force=None, spin=True, most=1e99):
    got, flip = {}, 0.0
    for i, s in enumerate(sizes):
        t, f = _roll(p, who, s, r, force if i == 0 else None, spin, most); flip += f
        if spin is False or not (f == 0 and t and getattr(t, 'given', False)): _give(p, who, t)
        for l, x in t.items(): got[l] = got.get(l, 0) + x
    return got, min(flip, 5000 * price(p.g.sale()))
class Given(dict): given = True                          # tickets that a card inside a luckbox already handed out
def onebox(p, who, eth, n=1, r=None, force=None):
    g = p.g; r = r or random.Random(p.r.random()); assert .01 <= eth <= 2000 and n <= 100 and g.jackpot is None and not g.last_day()
    good = p.returns(who, n * eth); p.boxed[who, g.sale()] += n * eth; w = round(eth * ETH) * n; g._pay_in(who, n * eth, w // 10)
    got, flip = _boxes(p, who, [(eth - min(.1 * eth, .315)) * good] * n, r, force); p._paid(who, n * eth, flip + p.refer(who) * n * eth); return got
def wonbox(p, who, eth, r=None, force=None, paid=None):       # paid = the ETH the win paid next to this luckbox. None: no limit from that
    r = r or random.Random(p.r.random()); good = p.returns(who, eth); p.boxed[who, p.g.sale()] += eth; got, flip = _boxes(p, who, [(eth - min(.1 * eth, .315)) * good], r, force, False, 1e99 if paid is None else 3 * paid * (1 - min(.1, .315 / eth)) * good); p.flips[who] += flip; return got
def card(p, who, eth, r=None, paid=True, score=None):
    """All of the bet goes to the futurepool. A win pays at most a tenth of the futurepool in ETH, the rest is one luckbox. A higher Degen Rating pays a bit more. score=7, 8 or 9 picks a win (say how rare: card_odds.py)."""
    g = p.g; r = r or random.Random(p.r.random())
    if paid: w = round(eth * ETH); g.F += w; g.cash[who] -= eth; p._paid(who, eth, 0.0)
    pick = [(k, q) for k, q in ODDS.items() if score is None or k[0] == score]; u = r.random() * sum(q for _, q in pick); S = W = 0
    for (S, W), q in pick:
        u -= q
        if u < 0: break
    e, b = parts(S, W, roi(p.rating(who))); e *= eth; b *= eth; cut = max(e - .1 * g.future, 0); e -= cut; b += cut
    g.F -= round(e * ETH); g.cash[who] += e; p.flips[who] += .0426 * b * (paid and S >= 5)
    return Given(wonbox(p, who, b, r, paid=e if paid else None)) if b > .01 else Given()
def crowd(p, who, eth, bets=1000, r=None, score=None, wallets=1):
    """Many equal card bets on the same symbol for the same random number, eth in all, from this many wallets. They all get the same result up to 6 matches. A 7 or more they share too, but then each bet has its own luck whether it's a 7, 8 or 9.
    Together they get at most a fifth of the futurepool in ETH. The rest is one luckbox per bet, and each of those rolls on its own, with tickets for at most three times the ETH its bet got. A 6 or more comes up about once in 570 times."""
    g = p.g; r = r or random.Random(p.r.random()); w = round(eth * ETH); g.F += w; g.cash[who] -= eth; p._paid(who, eth, 0.0); one = eth / bets; good = roi(p.rating(who, wallets))
    pick = [(k, q) for k, q in ODDS.items() if score is None or k[0] == score]; u = r.random() * sum(q for _, q in pick); S = W = 0
    for (S, W), q in pick:
        u -= q
        if u < 0: break
    high = [(k, q) for k, q in ODDS.items() if k[0] >= 7]; all_ = [(S, W)] * bets if S < 7 or score else r.choices([k for k, _ in high], [q for _, q in high], k=bets)
    won = [[x * one for x in parts(a, b, good)] for a, b in all_]; left = .2 * g.future; sizes = []      # one after the other: every win gets at most half of what's left of the fifth
    for e, b in won: x = min(e, left / 2); left -= x; sizes.append((b + e - x, x))
    pay = sum(x for _, x in sizes); b = sum(x for x, _ in sizes)
    g.F -= round(pay * ETH); g.cash[who] += pay; got = {}; flip = .0426 * b * (S >= 5)
    if b / bets > .01:
        ret = p.returns(who, b, wallets); p.boxed[who, g.sale()] += b
        for x, e in sizes:
            k = (1 - min(.1, .315 / x)) * ret if x else 0; t, f = _roll(p, who, x * k, r, None, False, 3 * e * k); flip += min(f, 5000 * price(g.sale()))
            for l, x in t.items(): got[l] = got.get(l, 0) + x
        _give(p, who, got)
    p.flips[who] += flip; return S, got
