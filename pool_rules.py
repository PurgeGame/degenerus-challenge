"""The pool rules of Degenerus, the way the contracts do them: whole wei, rounded down, in the contracts' order, with real random rolls.
Read from commit 7543b1788 of github.com/PurgeGame/degenerus-protocol, file and line beside each rule (paths under contracts/).

    from pool_rules import Game, launch
    g, rows = launch()         # where everybody starts: nobody has bought anything yet. launch(1) for other luck. first_ten() is level 11 of a real game, for the spite bonus
    g.buy('gamblers', 30)      # 30 ETH of tickets
    g.box('grinders', 20)      # 20 ETH of luckboxes
    g.next_day()               # one day: drip, fill test, jackpots, or the end
    print(g.next, g.future, g.target(), g.log[-1:])

EXACT: how money in is split, the daily drip, the fill test, the target, the skim with all its random rolls, BAF, Decimator,
the x00 roll, the jackpot days and the whale passes in them, one-day jackpots, day counting, and what the ending pays in total.
AN AVERAGE, because these are thousands of small draws: who wins (each ticket gets its share), and what luckboxes give. On small early levels
a drawn trait can have no tickets at all; then its share stays in the pool, and here somebody always wins it. The ending is really a lottery:
60% goes to one ticket and the rest to 304 others, and what falls on a trait nobody holds goes to the vault, sDGNRS and GNRUS, the charity (see ending_paid). The BAF and the Decimator are won with FLIP, so they go to 'flip players' (see flip_prizes).
THE GAME'S OWN WALLETS: 'vault', 'sDGNRS' and 'GNRUS' (the charity) each get 23% of the staking yield when a level is done. g.given is what each of them got from it so far. rules.py adds what the contracts make them do with their money.
NOT IN HERE: FLIP balances and the coinflip (rules.py has both, simplified), boons, cards people bet on, craps, foil packs, deity passes, people who burn sDGNRS for its share of that wallet, and loans. Money from those can be put in with g.add(next=, future=).
FLIP YOU ADD YOURSELF: ETH ticket buyers get FLIP back (10% of the price, 15% on 10 tickets or more, 10% more on winnings they play
again). flip_tickets() adds tickets bought with FLIP. In long simulations of the whole game, those were 10% to 12% of all targets.
LIMITS YOU KEEP YOURSELF: a wallet's luckbox bonus fades out between 10 and 40 ETH a level, and x00 bonus tickets stop at 20 ETH.
Different seeds give different luck. g.fix = {'flip': True} fixes a roll (names in roll()). The contracts decide, not this file."""
from collections import defaultdict
from decimal import Decimal
import copy, math, random

ETH = 10**18
def wei(x): return int(Decimal(str(x)) * ETH)
HALF_PASS = 2250 * 10**15                       # storage/DegenerusGameStorage.sol HALF_WHALE_PASS_PRICE, 2.25 ETH
TIMEOUT_DAYS = 30                               # storage/DegenerusGameStorage.sol:253
YIELD_APR = 0.025                               # an assumption: what the game's stETH earns
HOUSE = ('vault', 'sDGNRS', 'GNRUS')             # the game's own wallets
TARGET_CAP = 50 * 10**6 * ETH                   # storage/DegenerusGameStorage.sol:2474: no target is higher than 50 million ETH
MARGIN, LAST_DAY = ETH // 4, 1.1                # storage/DegenerusGameStorage.sol:2745: a luckbox order on the last day may go this far past what's missing, and has 10% more in it
BOX_ETH_BACK = 0.0375                           # average share of a luckbox's price that comes back as ETH out of the futurepool: 1 box in 20 is
                                                # one ETH card spin (LootboxModule.sol:1090-1114); about 45% of its stake is paid in ETH (300,000 simulated spins)

def price_wei(level):                           # libraries/PriceLookupLib.sol:45-64
    if level < 5: return ETH // 100
    if level < 10: return ETH // 50
    o = level % 100
    return ETH * 24 // 100 if o == 0 else ETH * 4 // 100 * (1, 1, 1, 2, 2, 2, 3, 3, 3, 4)[o // 10]
def price(level): return price_wei(level) / ETH

# ---------------------------------------------------------------- pure rules, wei in and wei out
def skim_bps(k, level):                         # modules/DegenerusGameAdvanceModule.sol:906 _nextToFutureBps; k = days the level took
    if level == 1:
        e = max(k - 7, 0)
        b = 3000 if e <= 1 else 3000 - 1700 * (e - 1) // 13 if e <= 14 else 1300 + 1700 * (e - 14) // 14 if e <= 28 else 3000 + (e - 28) * 14
        return min(b, 10000)
    bonus = level % 100 // 10 * 100
    if k <= 1: return 4500 + bonus
    if k == 2: return 3500 + bonus
    fast = 3000 + bonus
    if k == 3: return fast
    if k <= 8: return fast - (fast - 1500) * (k - 3) // 5
    return min(1500 + (3000 + bonus) * (k - 8) // (TIMEOUT_DAYS - 8), 10000)

def skim_take(N, F, k, level, last, add, a, b):  # ...AdvanceModule.sol:664-737; last = the level before's recorded pool
    bps = skim_bps(k, level) + (200 if level % 10 == 9 else 0)
    ratio = F * 100 // N
    bps = bps + (200 - ratio) * 2 if ratio < 200 else max(bps - min(ratio - 200, 400), 0)
    if last and N * 10000 // last > 12500:
        over = N * 10000 // last - 12500
        bps += min(over * 4000 // (over + 10000), 3500)
    bps += add                                  # random, 0 to 10%
    take = N * bps // 10000
    if take:                                    # and a random swing: a quarter of the take, or 10% of the nextpool if that's more, up or down
        half = min(max(take * 2500 // 10000, N * 1000 // 10000), take)
        take += (a % (2 * half + 1) + b % (2 * half + 1)) // 2 - half
    return min(take, N * 8000 // 10000)

def baf_parts(pool):                            # modules/DegenerusGameJackpotDrawModule.sol:578-713: how much of a BAF is paid as ETH, whale passes and tickets. Only the ETH leaves the futurepool
    rounds, step, big = 48, 500 * ETH, pool // 20
    while pool >= step and rounds < 48 * 32: rounds *= 2; step *= 4
    def term(a, eth):
        cash = a // 2 if a >= big else a if eth else 0; rest = a - cash
        if rest > 5 * ETH: return cash + rest % HALF_PASS, rest - rest % HALF_PASS     # over 5 ETH: half passes, and what doesn't make one in ETH
        return cash, 0
    first, second = pool // 2 // rounds, pool * 30 // 100 // rounds; even, odd = (rounds + 1) // 2, rounds // 2
    all_ = [(even, term(first, 1)), (even, term(second, 0)), (odd, term(first, 0)), (odd, term(second, 1)), (1, term(pool // 10, 1)), (2, term(pool // 20, 1))]
    eth, passes = (sum(n * t[i] for n, t in all_) for i in (0, 1))
    return eth, passes, pool - eth - passes

def dec_places(entries): return min(max((entries + 9) // 10, 20), entries // 2, 200)     # modules/DegenerusGameDecimatorModule.sol:487 _quota
def dec_back(pool, winners):                    # ...DecimatorModule.sol:435 _payTerms: whale-pass ETH that goes back to the futurepool
    if winners == 0: return pool
    base = (pool - pool // 20) // winners
    champ = pool - base * (winners - 1)
    back = champ // 2 // HALF_PASS * HALF_PASS
    if winners > 1 and base >= HALF_PASS:
        p = (winners - 1) // 2; e = winners - 1 - p; left = p * (base % HALF_PASS)
        back += p * (base - base % HALF_PASS) + left - left // e * e
    return back

def settle(N, F, C, A, k, level, last, add, a, b, flip, dec_entries, keep):               # ...AdvanceModule.sol:648-850 _consolidatePoolsAndRewardJackpots
    """keep = sum of five dice 0-3. Returns N, F, C, A and (skim, BAF pool, BAF ETH, Decimator pool)"""
    take, ins = skim_take(N, F, k, level, last, add, a, b), N * 100 // 10000
    N -= take + ins; F += take; A += ins
    base = F; baf = baf_out = dec = 0
    if level % 10 == 0 and flip:
        baf = base * (20 if level % 100 == 0 or level == 50 else 10) // 100
        baf_out = baf_parts(baf)[0]; F -= baf_out
    if dec_entries:
        dec = base * 30 // 100 if level % 100 == 0 else F * 10 // 100 if level % 10 == 5 and level % 100 != 95 else 0
        F -= dec
    if level % 100 == 0:
        move = F - F * (5000 + keep * 3000 // 15) // 10000
        F -= move; C += move
    C += N; N = 0
    if level % 100: N = F * 15 // 100; F -= N
    return N, F, C, A, (take, baf, baf_out, dec)

def drip(N, F, A):                              # modules/DegenerusGameJackpotModule.sol:318-332
    """returns N, F, A, ETH paid out, ETH moved to the nextpool"""
    s = F // 25; t = s * 7500 // 10000; i = s * 200 // 10000
    return N + t, F - s, A + i, s - t - i, t

def pass_eth(share): return share // (8 * HALF_PASS) * 2 * HALF_PASS     # ...JackpotModule.sol:505-507, 725: each full 18 ETH of a share pays one 4.5 ETH whale pass
def jackpot_day(N, F, C, day, last_day, bps, king=False, solo_cards=False, dec_pool=0, dec_entries=0):   # ...JackpotModule.sol:296-316, 540-560, 948
    """returns N, F, C and (ETH paid, pass ETH, ETH behind next-level tickets, early-bird ETH, extra Decimator ETH, extra Decimator entries)"""
    budget = C * (10000 if last_day else bps * (2 if day else 1)) // 10000
    tickets = budget // 5; leg = budget - tickets
    C -= tickets; N += tickets
    early = 0 if day else F * 300 // 10000
    F -= early; N += early
    other = [leg * x // 10000 for x in ((1333, 1333, 1334) if last_day else (2000, 2000, 2000))]
    solo = leg - sum(other)
    if dec_entries:                             # x5: the Decimator's extra entrants take most of the day (DecimatorModule.sol:252-292)
        avail = sum(other) + max(solo - leg * 35 // 100, 0)
        extra = min(avail * dec_entries // dec_pool, dec_entries)
        fund = (extra * dec_pool + dec_entries - 1) // dec_entries
        solo = min(leg - fund, solo); p = pass_eth(solo)
        return N, F + p + leg - fund - solo, C - leg, (solo - p, p, tickets, early, fund, extra)
    if king and solo_cards: half = [x // 2 for x in other]; other = [x - h for x, h in zip(other, half)]; solo += sum(half)
    elif king: half = other[0] // 2; other[0] -= half; solo += half
    p = pass_eth(solo) + sum(map(pass_eth, other))
    return N, F + p, C - leg, (leg - p, p, tickets, early, 0, 0)

def ending_paid(n):                             # GameOverModule.sol:723-762, JackpotModule.sol:207-222, 911-930, DegenerusTraitUtils.sol:124-135
    """The average share of the last pot that n tickets win: 53% with 100 tickets, 80% with 500, 96% with 2,000, all of it from about 5,000"""
    miss = [(1 - w / 2048) ** n for w in (64, 64, 64, 32, 16, 8, 6, 2)]     # nobody holds a drawn trait of this color; the colors are drawn evenly, and gold (last) takes the 60% whenever it's drawn
    other = sum(miss[:7]) / 7; gold = 1 - (7 / 8) ** 4; rest = (0.5 - gold) / 3
    return 1 - 0.6 * (gold * miss[7] + (1 - gold) * other) - 0.4 * (rest * miss[7] + (1 - rest) * other)

# ---------------------------------------------------------------- the game
def century_bonus(rating):                      # libraries/ActivityCurveLib.sol:110: extra tickets at x00 (rating 305 = 3.05), at most 20 ETH of them per wallet and level
    if rating <= 305: return rating * 0.90 / 305
    if rating <= 500: return 0.90 + (rating - 305) * 0.08 / 195
    return min(0.98 + (rating - 500) * 0.02 / 29500, 1.0)

class Game:
    """Pools are whole wei (N next, F future, C current, A reserve). g.next, g.future, g.current and g.reserve show them in ETH."""
    def __init__(self, level=0, next=0, future=0, reserve=0, target=50, seed=0, last_century=0, dec_entries=200):
        self.level = level                      # last finished level; the one on sale is level + 1
        self.N, self.F, self.C, self.A = wei(next), wei(future), 0, wei(reserve)
        self.vault_budget = 0.0                 # the vault's quarter of the Degenesis boxes. Its owner can only play with it, and what's left joins the last pot
        self.record = {level: wei(target)}      # what each level took in, which is the next one's target
        self.century = wei(last_century)        # what the last x00 took in
        self.dec_entries = dec_entries          # how many people enter each Decimator (they burn FLIP for it)
        self.day = 0                            # days done on this level
        self.full, self.one_day, self.jackpot, self.dead = False, False, None, False
        self.dec_pool = self.dec_n = self.dec_returned = 0
        self.rng, self.fix = random.Random(seed), {}
        self.tix = defaultdict(lambda: defaultdict(float))   # level -> holder -> tickets
        self.cash = defaultdict(float)          # holder -> ETH got minus ETH paid
        self.dec_prizes = None; self.flip_prizes = {'flip players': 1.0}    # who wins the BAF and the Decimator, {holder: share}; dec_prizes: only for the Decimator, if it's not the same. Both are won with FLIP (a BAF winner may need a ticket too), except the extra Decimator entries at x5, which go to that level's ticket holders
        for k in range(level + 1, level + 101): self.tix[k].update(vault=1.0, sDGNRS=1.0)     # the vault and sDGNRS hold one ticket each on every level (BoonModule.sol:65-100)
        self.earned, self.log = 0.0, []
        self.given = 0.0                        # staking yield the vault, sDGNRS and GNRUS got so far, each
        self.golden = None                      # who won the golden ticket that's drawn next, {holder: share}
        self.waiting = []                       # luckbox orders from the level's last day: (holder, ETH, returns, size of each box, who's in it)
        self.house_gives, self.house_saved = 1.35, 0.0      # what sDGNRS's luckboxes give, and the ETH it put in on the last day
    next = property(lambda g: g.N / ETH); future = property(lambda g: g.F / ETH)
    current = property(lambda g: g.C / ETH); reserve = property(lambda g: g.A / ETH)
    def sale(self): return self.level + 1
    def target_wei(self):                       # storage/DegenerusGameStorage.sol:2460-2493: never lower at x00 than 2x the last x00 (1.5x above 500,000 ETH, 1.3x above 1 million). Level 100 has no such minimum. Never above 50 million ETH
        t = self.record[self.level]
        if self.sale() % 100 == 0:
            c = self.century
            t = max(t, c * (13000 if c > 10**6 * ETH else 15000 if c > 500000 * ETH else 20000) // 10000)
        return min(t, TARGET_CAP)
    def target(self): return self.target_wei() / ETH
    def missing(self): return max(self.target_wei() - self.N + 1, 0) / ETH      # full means OVER the target
    def ratio(self): return self.future / self.missing() if self.missing() else float('inf')
    def pot(self): return (self.N + self.F + self.C + self.A) / ETH + self.earned + self.vault_budget     # what the last tickets split if the game ends (modules/DegenerusGameGameOverModule.sol:583-752)
    def tickets(self, level=None): return sum(self.tix[level or self.sale()].values())

    def roll(self, what):
        if what in self.fix: return self.fix[what]
        r = self.rng
        if what == 'add': return r.randrange(1001)                             # skim, 0 to 10%
        if what in ('swing_a', 'swing_b'): return r.getrandbits(256)           # skim, the swing
        if what == 'flip': return r.random() < 0.5                             # the day's coinflip, needed for a BAF
        if what == 'keep': return sum(r.randrange(4) for _ in range(5))        # x00
        if what == 'size': return 600 + r.randrange(801)                       # jackpot days 1 and 2
        if what == 'king': return r.random() < 1 / 64                          # Orange King; up to 1 in 8 if everybody's cards are on that symbol
        if what == 'four_gold': return r.random() < 1 / 4096                   # all four colors of a jackpot day are gold
        if what == 'golds': return sum(r.random() < 1 / 8 for _ in range(4))   # the golden ticket's draw
        if what == 'grand': return r.random() < 1 / 8                          # the same symbol again
        if what == 'solo_cards': return r.random() < (7 / 8) ** 3 / 4          # a gold color anywhere else takes the big prize (JackpotModule.sol:911-930)

    # ---- money in
    def add(self, next=0, future=0): self.N += wei(next); self.F += wei(future)
    def _pay_in(self, who, eth, to_next): self.N += to_next; self.F += wei(eth) - to_next; self.cash[who] -= float(eth)
    def buy(self, who, eth, bonus=0.0):         # modules/GamePurchase.sol:93: tickets, 90% next
        w = wei(eth); self._pay_in(who, eth, w - w * 1000 // 10000)
        self.tix[self._ticket_level()][who] += float(eth) / price(self._ticket_level()) * (1 + bonus)
    def _ticket_level(self): return self.sale()     # storage/DegenerusGameStorage.sol:2917: between a level's jackpot days you still buy its tickets; the ETH already goes to the next level
    def _open_level(self): return self.sale() + (1 if self.jackpot is not None else 0)    # where passes start (WhaleModule.sol:276, 607, 1139)
    def flip_tickets(self, who, n):             # modules/GamePurchase.sol:341-372: 1,000 FLIP a ticket, only for a level that's full, and at x00 not once its jackpots begin
        assert (self.full or self.N > self.target_wei()) if self.jackpot is None else self.sale() % 100, "FLIP buys no tickets now"
        self.tix[self.sale()][who] += n
    def _days(self): return TIMEOUT_DAYS + (self.sale() == 1)                  # level 1 has one more
    def last_day(self): return self.day >= self._days() and not self.full and self.jackpot is None
    def waits(self, eth):                       # modules/GamePurchaseBox.sol:120-131: on the last day, an order up to what's missing (and 0.25 ETH more) counts for the level at once and is opened when the level is full
        need = self.target_wei() - self.N + 1; return self.last_day() and need > 0 and 0 < wei(eth) <= need + MARGIN
    def box(self, who, eth, returns=1.0, box_eth=None):    # modules/GamePurchaseBox.sol:31-34, 116-136; returns = 0.9 to 1.45 by Degen Rating; box_eth = size of each box, at most 2,000 ETH
        w = wei(eth); need = max(self.target_wei() - self.N + 1, 0) if self.last_day() else 0; size = float(box_eth or min(float(eth), 2000)); waits = self.waits(eth)
        self._pay_in(who, eth, w if waits else w - (w - need) * 9000 // 10000)
        if waits: self.waiting.append((who, float(eth), returns, size, self._inside()))
        else: self._open(who, eth, returns, size, self.sale() + (1 if self.full or self.jackpot is not None else 0))      # bought after the level is full: opened once its jackpots have begun, so tickets start one level later (GameAfkingModule.sol:973)
    def _inside(self): return None
    def _last_orders(self):                     # the next random number opens them if the level is full by then, with 10% more in them. If the game ends, they're tickets for what was paid (modules/DegenerusGameGameOverModule.sol:472)
        full = self.N > self.target_wei(); L = self.sale(); orders, self.waiting = self.waiting, []
        for who, eth, returns, size, inside in orders:
            if full: self._open_last(who, eth * LAST_DAY, returns, size * LAST_DAY, inside, L)
            else: self._to_tickets(who, eth, inside, L)
    def _open_last(self, who, eth, returns, size, inside, L): self._open(who, eth, returns, size, L)
    def _to_tickets(self, who, eth, inside, L): self.tix[L][who] += eth / price(L)
    def _house_first(self):                     # modules/DegenerusGameRngModule.sol:75: the last day begins with sDGNRS, which puts in all its ETH but 1, up to what's missing. What it has set aside for its daily luckboxes goes first
        need = max(self.target_wei() - self.N + 1, 0) / ETH; aside = max(self.cash['sDGNRS aside'] - 1, 0); x = math.floor(min(aside + self.cash['sDGNRS'], need + .002) * 1000) / 1000
        if need > 0 and x > 0: k = min(aside, x); self.cash['sDGNRS aside'] -= k; self.cash['sDGNRS'] += k; self.house_saved += x; self.box('sDGNRS', x, self.house_gives)
    def _open(self, who, eth, returns, size, L):
        boons = min(size * returns * 0.10, 0.315) / size      # LootboxModule.sol:247-248
        main = float(eth) * (returns - boons)
        back = main * BOX_ETH_BACK / 0.9; self.F -= min(wei(back), self.F); self.cash[who] += back
        budget = main * 0.40 * 1.9678 * 0.941 * 1.048      # LootboxModule.sol: 40% of boxes give tickets; the ETH card spin pays about half its wins in luckboxes, which give 4.8% more
        for i in range(99):                                         # 75% for this level or the nine after it, at 0.875x, and 25% for the 89 after those, at 1.375x
            self.tix[L + i][who] += budget * (0.75 * 0.875 / 10 if i < 10 else 0.25 * 1.375 / 89) / price(L + i)
    def ten_level_pass(self, who, n=1, returns=1.0):      # modules/DegenerusGameWhaleModule.sol:577-717; on sale while levels 1-3, x0 (not x00) and x1 fill, and in the jackpots of 1, 2, x0 (not x00) and x9 (not x99). Brings a luckbox worth 10% of the price
        L = self._open_level(); assert L <= 3 or L % 10 == 1 and (L % 100 != 1 or self.jackpot is None) or L % 10 == 0 and L % 100, "no ten-level passes now"
        base = sum(price_wei(L + i) for i in range(10)); cost = ETH * 24 // 100 if L <= 3 else base
        w = cost * n; self._pay_in(who, Decimal(w) / ETH, w - w * (7000 if L == 1 else 9000) // 10000)
        for i in range(10): self.tix[L + i][who] += n
        self.tix[L][who] += (cost - base) / price_wei(L) * n
        self._open(who, w / ETH / 10, returns, cost / ETH / 10, L)
    def whale(self, who, n=1, returns=1.0):     # ...WhaleModule.sol:272-511: 2.4 ETH while it starts at level 1-4, then 4; every five bring a sixth; brings luckboxes worth 10% of the price
        L = self._open_level(); assert (2 if L % 100 == 0 else 1) <= n <= 1000, "1 to 1,000 passes a buy, at least 2 at x00"
        w = (24 * ETH // 10 if L <= 4 else 4 * ETH) * n
        self._pay_in(who, Decimal(w) / ETH, w * (3000 if L == 1 else 500) // 10000)
        for lv in range(L, L + 100): self.tix[lv][who] += (n + n // 5) * (5 if lv <= 9 else 0.5)
        self._open(who, w / ETH / 10, returns, w / ETH / 10 / n, L)

    # ---- money out, by share of tickets
    def _shares(self, level):
        t = self.tix[level]; n = sum(t.values())
        return {h: x / n for h, x in t.items()} if n else {}
    def _cash(self, level, w, who=None):
        for h, s in (who or self._shares(level)).items(): self.cash[h] += w / ETH * s
    def _tickets(self, holders, level, w):      # ...JackpotModule.sol:651-708: at most 96 winners (192 from 40 ETH, 384 from 160 ETH) with 25 tickets each, the rest is given as whole whale passes
        who = self._shares(holders); most = 96 * (4 if w >= 160 * ETH else 2 if w >= 40 * ETH else 1) * 25 * price_wei(level)
        over = max(w - most, 0) // (2 * HALF_PASS) * 2 * HALF_PASS
        if over and who: w = most; self._passes(self._open_level() - 1, over, who)
        for h, s in who.items(): self.tix[level][h] += w / price_wei(level) * s
    def _passes(self, level, w, who=None):      # a 4.5 ETH prize pass is half a ticket on each of the next 100 levels
        for h, s in (who or self._shares(level)).items() if w else ():
            for lv in range(level + 1, level + 101): self.tix[lv][h] += w / (2 * HALF_PASS) * 0.5 * s

    def _golden(self):                          # JackpotModule.sol:1020, JackpotDrawModule.sol:43: drawn on the next jackpot or daily draw after it was won, before anything else is paid
        if not self.golden: return
        who, self.golden, n = self.golden, None, self.roll('golds'); F = self.F
        eth = (0, 0, F // 50, F // 20, F // 10)[n]; passes = (0, 2 * HALF_PASS, eth, eth, 2 * eth)[n]
        if n == 4 and self.roll('grand'): eth = F // 4; passes = (self.N + F + self.C + self.A - eth) * 3 // 4      # the other quarter of this, and half the ETH when it's not the grand one, comes as FLIP. That's left out
        self.F -= eth; self._cash(self.sale(), eth, who); self._passes(self._open_level() - 1, passes, who)      # these passes cost the pools nothing

    # ---- one day
    def next_day(self):
        """Runs the day's random number. Returns 'drip', 'full', 'jackpot', 'level done' or 'dead'."""
        if self.dead: return 'dead'
        self.earned += self.pot() * YIELD_APR / 365
        if self.jackpot is not None: return self._jackpot_day()
        self.day += 1; L = self.sale()
        if self.last_day() and self.day == self._days(): self._house_first()
        if self.waiting and (self.N > self.target_wei() or self.day > self._days()): self._last_orders()
        if self.day <= 1 + (L == 1) and L % 10 and not self.full and self.N > self.target_wei():     # AdvanceModule.sol:460-470: full before the first drip, so a one-day jackpot today
            self.full = self.one_day = True
            return self._finish(1)
        if self.full: return self._finish(self.day - 1)                        # one more day of buying after the level is full
        if self.day > self._days() and self.N <= self.target_wei():            # storage/DegenerusGameStorage.sol:3393-3413
            n = self.tickets(); won = ending_paid(n); pot = self.N + self.F + self.C + self.A + wei(self.earned + self.vault_budget)
            self.dead = True; self.end = dict(level=L, pot=pot / ETH, tickets=n, pays=pot / ETH * won / (n * price(L)) if n else None)
            self._cash(L, pot * won); self._cash(L, pot * (1 - won), {w: 1 / 3 for w in HOUSE}); self.N = self.F = self.C = self.A = 0; self.earned = self.vault_budget = 0.0
            return 'dead'
        if L > 1:
            self._golden(); self.N, self.F, self.A, paid, moved = drip(self.N, self.F, self.A)
            if not self.tickets(L): self.F += paid; paid = 0                   # what nobody can win stays in the pool
            self._cash(L, paid); self._tickets(L, L, moved // 2)
        if self.N > self.target_wei():                                         # AdvanceModule.sol:858 _sealPurchaseDay
            self.full = True
            self.one_day = (L % 10 == 5 and L % 100 != 95) or (L % 10 == 0 and self.day <= 1)
            return 'full'
        return 'drip'
    def _enter(self):                           # AdvanceModule.sol:532-538: 40% of the reserve goes to the futurepool on entering x00
        if self.sale() % 100 == 0: m = self.A * 40 // 100; self.A -= m; self.F += m
    def _finish(self, k):
        self._enter(); L = self.sale()
        self.record[L] = took = self.N
        if L % 100 == 0: self.century = took
        share = self.earned * 0.23; self.A += wei(share); self.given += share; self.earned *= 0.08      # JackpotModule.sol:743-781: 23% of the stETH yield, and as much for the vault, sDGNRS and GNRUS each. 8% stays
        for w in HOUSE: self.cash[w] += share
        self.dec_n = self.dec_entries if L % 100 == 0 or (L % 10 == 5 and L % 100 != 95) else 0
        self.N, self.F, self.C, self.A, (take, baf, baf_out, self.dec_pool) = settle(self.N, self.F, self.C, self.A, max(k - (L == 1), 1), L, self.record[L - 1],
            self.roll('add'), self.roll('swing_a'), self.roll('swing_b'), L % 10 == 0 and self.roll('flip'), self.dec_n, self.roll('keep') if L % 100 == 0 else 0)
        if not (self.flip_prizes or self.tickets(L)): self.F += baf_out; baf = baf_out = 0
        self._cash(L, baf_out, self.flip_prizes)
        if baf:
            half, near = baf_parts(baf)[1:]; self._passes(L, half, self.flip_prizes); first = L + self.one_day
            for h, s in (self.flip_prizes or self._shares(L)).items():         # smaller prizes are tickets: 30% this level (the next one in a one-day jackpot), 65% the four after it, 5% the 46 after those (JackpotDrawModule.sol:753-773)
                for i in range(51): self.tix[first + i][h] += near / ETH * s * (0.30 if i == 0 else 0.65 / 4 if i < 5 else 0.05 / 46) / price(first + i)
        self.log.append(dict(level=L, days=k, took=took / ETH, skim=take / took, baf=baf / ETH, decimator=self.dec_pool / ETH, jackpot=self.C / ETH))
        self.jackpot = 0
        return self._jackpot_day()
    def _dec_pay(self, entries, extra=0):       # extra = entries drawn from this level's ticket holders at x5 (DecimatorModule.sol:297-333), paid for by the jackpot
        nobody = not (self.flip_prizes or self.tickets(self.sale()))
        self.dec_returned = back = self.dec_pool if nobody else dec_back(self.dec_pool, dec_places(entries)); self.F += back
        cash = self.dec_pool - back; mine, yours = cash * extra // max(entries, 1), back * extra // max(entries, 1)
        self._cash(self.sale(), mine); self._passes(self.sale(), yours)
        who = self.dec_prizes or self.flip_prizes; self._cash(self.sale(), cash - mine, who); self._passes(self.sale(), back - yours, who); self.dec_pool = 0
    def _jackpot_day(self):
        L = self.sale(); d = self.jackpot; last = self.one_day or d == 2; self._golden()
        mode = self.dec_n if self.dec_pool and L % 100 and self.tickets(L) else 0
        self.N, self.F, self.C, (paid, passes, tickets, early, extra, more) = jackpot_day(self.N, self.F, self.C, d, last, self.roll('size'),
            self.roll('king'), self.roll('solo_cards'), self.dec_pool, mode)
        if not self.tickets(L) and not mode:                                   # nobody holds a ticket: the ETH part stays, and goes to the futurepool on the last day
            self.F -= passes
            if last: self.F += paid + passes
            else: self.C += paid + passes
            paid = passes = 0
        self._cash(L, paid); self._passes(L, passes); self._tickets(L + 1, L + 1, early); self._tickets(L, L + 1, tickets)      # the early bird is drawn first (AdvanceModule.sol:288)
        if self.dec_pool: self.dec_pool += extra; self._dec_pay(self.dec_n + more, more)      # paid after the first jackpot day's draws
        if self.tickets(L) and self.roll('four_gold'): self.golden = self._shares(L)
        self.jackpot += 1
        if not last: return 'jackpot'
        if L % 100 == 0: self.record[L] = (self.F - (self.dec_returned if self.one_day and self.dec_n else 0)) * 40 // 100     # AdvanceModule.sol:601-603; in a one-day x00 jackpot the Decimator is paid after this is set
        self.tix[L + 100]['vault'] += 1.0; self.tix[L + 100]['sDGNRS'] += 1.0
        del self.tix[L]
        self.level, self.day, self.jackpot, self.full, self.one_day = L, 0, None, False, False
        self.log[-1].update(next=self.next, future=self.future, reserve=self.reserve, target=self.target(), ratio=self.ratio())
        return 'level done'
    def skip_to_sale(self):
        """Runs the rest of the jackpot days."""
        while self.jackpot is not None: self.next_day()

def launch(seed=0):
    """The day Degenesis opens: nobody has bought anything yet. Returns (g, rows) like first_ten. The rows only say that there were no levels before this one."""
    return Game(seed=seed), [dict(level=i - 9, target=50, days=0, smart=0) for i in range(10)]
def degenesis_flip(day, eth):                   # modules/DegenerusGameDegenesisModule.sol: the FLIP that 1 ETH of Degenesis boxes brings on average, by what it buys: half the boxes give FLIP. Less on later days (1 to 7), and the more ETH of them is bought that day
    return 2.5 * (21 - day) / 20 * 46 / (46 + eth)

def first_ten(seed=0):
    """Level 11 opens: a real game, played on the contracts from Degenesis to the end of level 10 (real_game.py loads the same one). Returns (g, rows): level 11 is on sale in g,
    and rows is the table in challenge.md. Another seed is other luck from here on."""
    g = Game(level=10, next=158.791, future=654.794, reserve=22.369, target=202.18, seed=seed)
    owned = {12: (1089, 1, 16, 3), 13: (1318, 2, 14, 2), 14: (491, 2, 15, 2), 15: (980, 3, 1, 1), 16: (659, 0, 1, 1), 17: (255, 10, 1, 1), 18: (334, 6, 1, 1), 19: (181, 8, 1, 1), 20: (158, 0, 1, 1), 21: (93, 0, 1, 1), 22: (302, 3, 1, 1), 23: (93, 0, 1, 1), 24: (93, 2, 1, 1), 25: (93, 0, 1, 1), 26: (162, 4, 1, 1), 27: (244, 0, 1, 1), 28: (109, 0, 1, 1), 29: (237, 0, 1, 1), 30: (95, 0, 1, 1), 31: (134, 0, 1, 1), 32: (93, 0, 1, 2), 33: (132, 0, 1, 1), 34: (93, 2, 1, 1), 35: (93, 0, 1, 1), 36: (107, 0, 1, 1), 37: (93, 0, 1, 1), 38: (93, 1, 1, 1), 39: (122, 0, 1, 1), 40: (344, 0, 1, 1), 41: (174, 0, 1, 1), 42: (141, 0, 1, 1), 43: (136, 0, 1, 1), 44: (229, 0, 1, 1), 45: (93, 0, 1, 1), 46: (93, 0, 1, 1), 47: (176, 0, 1, 1), 48: (93, 0, 1, 1), 49: (96, 0, 1, 1), 50: (164, 0, 1, 1), 51: (93, 0, 1, 1), 52: (93, 5, 1, 1), 53: (117, 0, 1, 1), 54: (223, 0, 1, 1), 55: (219, 0, 1, 1), 56: (226, 0, 1, 1), 57: (93, 0, 1, 1), 58: (93, 0, 1, 1), 59: (101, 2, 1, 1), 60: (93, 0, 1, 1), 61: (102, 0, 1, 1), 62: (140, 0, 1, 1), 63: (93, 0, 1, 1), 64: (157, 1, 1, 1), 65: (97, 1, 1, 1), 66: (99, 1, 1, 1), 67: (109, 0, 1, 1), 68: (93, 0, 1, 1), 69: (93, 2, 1, 1), 70: (93, 0, 1, 1), 71: (93, 0, 1, 1), 72: (105, 0, 1, 1), 73: (93, 0, 2, 2), 74: (99, 0, 1, 1), 75: (93, 1, 1, 1), 76: (110, 0, 1, 1), 77: (93, 1, 1, 1), 78: (93, 0, 1, 1), 79: (93, 4, 1, 1), 80: (108, 0, 1, 1), 81: (107, 0, 1, 1), 82: (122, 1, 1, 1), 83: (164, 1, 1, 1), 84: (130, 3, 1, 1), 85: (121, 0, 1, 1), 86: (144, 9, 1, 1), 87: (97, 1, 1, 1), 88: (161, 0, 1, 1), 89: (141, 1, 1, 1), 90: (140, 0, 1, 1), 91: (93, 0, 1, 1), 92: (100, 0, 1, 1), 93: (93, 0, 1, 1), 94: (98, 0, 1, 1), 95: (130, 1, 1, 1), 96: (93, 0, 1, 1), 97: (101, 0, 1, 1), 98: (130, 0, 1, 1), 99: (93, 0, 1, 1), 100: (106, 0, 1, 1), 101: (72, 0, 1, 1), 102: (197, 0, 1, 1), 103: (144, 0, 1, 1), 104: (42, 0, 1, 1), 105: (33, 0, 1, 1), 106: (24, 0, 1, 1), 107: (18, 0, 1, 1), 108: (12, 0, 1, 1), 109: (6, 0, 1, 1), 110: (0, 0, 1, 1)}      # tickets already owned: smart money, gamblers, the vault, sDGNRS
    for l, n in owned.items():
        g.tix[l].clear()
        for who, k in zip(('smart money', 'gamblers', 'vault', 'sDGNRS'), n): g.tix[l][who] = k
    g.cash.update({'vault': 9.456, 'sDGNRS': 1.525, 'sDGNRS aside': 10.0, 'GNRUS': .26}); g.given = .26      # what they have
    g.tix[11].clear(); g.tix[11]['smart money'] = 2142.0      # nearly all of them are smart money's
    rows = [dict(zip(('level', 'target', 'next', 'future', 'days', 'prize', 'gamblers', 'smart'), x)) for x in [(1, 50, 33.213, 75.167, 4, 11.6, 10, 77), (2, 55.916, 34.897, 134.661, 4, 16.5, 3.7, 98), (3, 62.099, 47.738, 182.283, 3, 16, 4, 90), (4, 73.25, 56.984, 227.853, 3, 13.5, 3.8, 97), (5, 86.754, 67.581, 276.498, 3, None, 3.2, 135), (6, 104.982, 77.126, 333.497, 3, 24.4, 3.2, 152), (7, 121.621, 99.672, 398.672, 2, 21.3, 3.9, 126), (8, 134.614, 110.71, 467.607, 2, 31, 3.4, 141), (9, 151.445, 127.688, 526.949, 2, 30.6, 5, 170), (10, 176.957, 146.08, 605.456, 2, None, 4.9, 182)]]
    return g, rows

def if_nobody_buys(g, seed=0):
    """Day-1 ticket on the level on sale, if nobody else buys anything: (what it gets back in ETH per ETH paid, how the level ends, days)"""
    h = copy.deepcopy(g); L = h.sale(); h.rng = random.Random(seed)
    h.buy('you', price(L)); h.cash['you'] = 0.0
    while not h.full and h.next_day() not in ('dead', 'level done'): pass
    if not h.dead:
        while h.level < L: h.next_day()
    return h.cash['you'] / price(L), 'dies' if h.dead else 'fills', h.day if h.dead else h.log[-1]['days']
