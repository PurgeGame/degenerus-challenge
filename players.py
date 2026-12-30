"""The other players of the challenge, on the real contracts. They follow the rules in challenge.md:
gamblers put in about 8% of the last grand prize a day, smart money takes every good bet it sees, everybody has their own guess about the end, and owners save what they own.

    from real_game import Real
    from players import Players
    g = Real(seed=1); p = Players(g)
    while not g.status()['over'] and g.sale() < 60:
        # your player's moves go here: g.buy(g.me, 5), g.box(g.me, 2), g.whale(g.me, 5) ...
        print(p.day())            # everybody else plays today, then the day ends
    print(p.levels)               # one row per level

They see what's on chain, your player's moves too, but not what your player will do next. To forecast, they use the calculator (pool_rules.py).
What they buy and win is real. s = p.snapshot(); p.revert(s) goes back in time with them. Another seed is another future.
These are one honest reading of the rules, not the rules: if a story works because these players miss a good bet, it doesn't count."""
import copy, math, random
from collections import defaultdict
import pool_rules as R
from pool_rules import Game, price, ETH
from real_game import Reverted
DAILY, BOX, FLIP, REBATE = .08, .25, .12, .12          # gamblers' day as a share of the grand prize; their share in luckboxes; FLIP tickets as a share of the target (at most); FLIP you get back on tickets, in ETH
ASK, SPREAD, MANY, POOL = (.05, .10), 1.5, 100, 10     # what smart money wants per 30 days; how far guesses differ; how many of them at most; owners pool at 10x the cost
_take = R.skim_take
def take(N, F, k, level, last, add, a, b):              # a = -1: average luck
    if a != -1: return _take(N, F, k, level, last, add, a, b)
    x = R.skim_bps(k, level) + (200 if level % 10 == 9 else 0); r = F * 100 // N; x = x + (200 - r) * 2 if r < 200 else max(x - min(r - 200, 400), 0)
    if last and N * 10000 // last > 12500: o = N * 10000 // last - 12500; x += min(o * 4000 // (o + 10000), 3500)
    return min(N * (x + add) // 10000, N * 8000 // 10000)
R.skim_take = take
AVERAGE = dict(add=500, swing_a=-1, swing_b=0, flip=False, keep=7, size=1000, king=False, solo_cards=False)

class Look(Game):                                       # a quick look ahead with average luck; everybody else is one holder
    pv = 0.0; bought = 0
    def _passes(self, level, w, who=None):
        if w: self.pv += w / ETH * (who or self._shares(level)).get('me', 0.0)
    def _open(self, *a):
        eth, ret, size, more, L = a[1], a[2], a[3], a[4], a[5]; boons = min(size * ret * 0.10, 0.315) / size; main = float(eth) * (ret - boons)
        self.F -= min(R.wei(main * R.BOX_ETH_BACK / 0.9), self.F); b = main * 0.40 * 1.9678 * 0.941 * (more + 0.048) * 0.8 * 0.875 / 5
        for i in (0, 1): self.tix[L + i]['rest'] += b / price(L + i)
    def next_day(self):
        L = self.sale()
        if self.bought != L and L % 100 and (self.full or self.N > self.target_wei()): self.bought = L; self.tix[L]['flip'] += FLIP * float(self.target()) / price(L)
        return super().next_day()

class Smart:
    def __init__(s, r, wallet, day, target):
        s.w, s.since = wallet, day; s.start = max(50.0, .002 * target) * math.exp(r.gauss(0, 1)); s.paid = s.level_paid = 0.0; s.won0 = None
        s.ask = r.uniform(*ASK); s.lean = r.gauss(0, SPREAD); s.patience = 365 * r.uniform(1, 3); s.expect = .10; s.new = True

class Players:
    def __init__(self, g, seed=None, smart=20):
        self.g = g; self.r = random.Random('players-%s' % (g.seed if seed is None else seed)); self.prize = g.prize or 30.0; self.stretch = self.r.gauss(0, 1); self.fun = g.accounts[21:61]
        T = g.view('prizePoolTargetView()') / ETH; self.t = 0; self.smart = [Smart(self.r, a, 0, T) for a in g.accounts[1:1 + smart]]
        for s in self.smart: s.new = False
        self.saved = 0; self.returns = .10; self.levels = []; self.ends = []; self.L = None; self.n = 0; self.short = []
    def snapshot(self):
        g = self.g; self.g = None; d = copy.deepcopy(self.__dict__); self.g = g; return g.snapshot(), d
    def revert(self, s): g = self.g; g.revert(s[0]); self.__dict__ = copy.deepcopy(s[1]); self.g = g

    # ---- what they see
    def money(self, s): return s.start - s.paid + self.g.won(s.w) - s.won0
    def forecast(self):
        a, L = self.a, self.L; h = Look(level=L - 1, next=a['next'], future=a['future'], reserve=a['reserve'], target=a['target']); h.fix = AVERAGE; h.day = self.d
        h.tix = defaultdict(lambda: defaultdict(float)); h.tix[L]['rest'] = self.have; h.tix[L + 1]['rest'] = self.later; h.flip_prizes = {'x': 1.0}; h.full = self.full; return h
    def crowd(self, h, d):                              # later days are a guess: today's pace, going back to normal
        f = DAILY * self.prize * (1 + (min(self.pace, 2) - 1) * math.exp(-d / 20)); h.buy('fun', f * (1 - BOX)); h.box('fun', f * BOX)
    def trial(self, x):
        h = self.forecast(); L = self.L; d = 0
        if x > 0: h.buy('me', x)
        h.cash['me'] = 0.0
        while True:
            if d: self.crowd(h, d)
            d += 1; out = h.next_day()
            if out in ('dead', 'level done'): break
        if out == 'dead': return out, h.cash['me'] / x if x else 0
        return 'fill', (h.cash['me'] + h.tix[L + 1].get('me', 0.0) * price(L + 1) + h.pv) / x + REBATE if x else 0
    def view(self):                                     # (chance it falls short, what a ticket returns if it fills, what it returns if it dies)
        a, L = self.a, self.L; h = self.forecast(); N, F, A = h.N, h.F, h.A; left = R.TIMEOUT_DAYS - self.d; T = h.target_wei()
        for d in range(left):
            if d: w = R.wei(DAILY * self.prize * (1 + (min(self.pace, 2) - 1) * math.exp(-d / 20))); up = int(w * ((1 - BOX) * .9 + BOX * .1)); N += up; F += w - up
            N, F, A, _, _ = R.drip(N, F, A)
        short = 1 / (1 + math.exp(max(min(1.7 * (N / T - 1) / (.005 + .1 * math.sqrt(max(left, 0) / 30)), 50), -50))); e = .01 * T / ETH; r = self.trial(e); fills = dies = r[1]
        if r[0] == 'dead':
            x = max((T * 1.0001 - N) / ETH / .9, e)
            for _ in range(12):
                r2 = self.trial(x)
                if r2[0] == 'fill': break
                x *= 1.1
            fills = r2[1]
        elif short >= 1e-4: dies = h.pot() / ((self.have + e / price(L)) * price(L))
        return short, fills, dies

    # ---- what they do
    def buy(self, who, eth):
        try: self.g.buy(who, eth)
        except Reverted: return False
        self.a['next'] += eth * .9; self.a['future'] += eth * .1; self.have += eth / price(self.L); return True
    def box(self, who, eth):
        k = min(max(1, math.ceil(eth)), 100)
        try: self.g.box(who, max(eth, .01 * k), k)
        except Reverted: return False
        to = 1.0 if self.last else .1; self.a['next'] += eth * to; self.a['future'] += eth * (1 - to); return True
    def filled(self): return self.a['next'] > self.a['target']
    def bets(self, point=None):                         # smart money and tickets; point = which of the four decisions on the last day
        mid = (2 + self.saved) / (4 + self.saved); st = None; since = 0.0; T = self.a['target']; self.r.shuffle(self.smart); i = more = 0
        while not (point is not None and self.filled()):
            if i == len(self.smart):                    # still good for somebody who isn't in yet
                st = st or self.view(); risk = st[0] * (1 - mid)
                if (1 - risk) * st[1] + risk * st[2] < 1.10 or more >= (12 if point is None else 60) or len(self.smart) >= 5 * MANY: return
                for _ in range(len(self.smart) // 10 + 2): self.join()
                more += 1
            s = self.smart[i]; i += 1; save = 1 / (1 + math.exp(-(math.log(mid / (1 - mid)) + s.lean + self.r.gauss(0, SPREAD / 2))))
            if point is not None: save *= 1 - (.95 if point == 3 else point / 3)
            room = .25 * (self.money(s) + s.level_paid) - s.level_paid
            while room > .05 and not (point is not None and self.filled()):
                st = st or self.view(); risk = st[0] * (1 - save)
                if (1 - risk) * st[1] + risk * st[2] < 1 + s.ask: break
                x = min(room, max(.05 * T, .05)) if point is None else min(room, max((T - self.a['next']) / .9 * 1.001, .05))
                if not self.buy(s.w, x): break
                s.paid += x; s.level_paid += x; room -= x; since += x
                if point is not None or since > .01 * T: st = None; since = 0.0
    def join(self):
        g = self.g; w = g.wallet(10**6); s = Smart(self.r, w, self.t, self.a['target']); s.won0 = g.won(w); s.expect = self.returns; self.smart.append(s); return s
    def flip(self):                                     # FLIP: burned in the Decimator while it's open, else tickets once the level is full
        g = self.g; who = [s.w for s in self.smart] + self.fun
        if g.view('decimatorActive()') and (self.L % 10 == 5 or self.L % 100 == 0):
            for w in who:
                f = g.flip(w)
                if f >= 2000:
                    try: g.decimator(w, f)
                    except Reverted: pass
        elif self.full or self.filled():
            left = FLIP * self.a['target'] / price(self.L)
            for w in who:
                n = min(g.flip(w) // 2000, int(left))    # half of what they have
                if n >= 1:
                    try: g.flip_tickets(w, n); left -= n
                    except Reverted: return
    def rescue(self):                                   # owners: together they'd lose 10x what saving the level costs
        g, L = self.g, self.L; own = g.waiting(range(L + 1, L + 101), [s.w for s in self.smart] + self.fun); per = sum(own.values()) * price(L + 1); miss = self.a['target'] - self.a['next']; cost = .25 * miss
        if per < POOL * cost: return False
        who = max(own, key=own.get); self.box(who, miss * .999)
        for _ in range(5):
            self.a = g.status()
            if self.filled(): break
            self.buy(who, max((self.a['target'] - self.a['next']) / .9 + .02, .05))
        return self.filled()

    def day(self):
        """Everybody else plays, then the day ends. Returns the status, like next_day()"""
        g = self.g; a = self.a = g.status()
        if a['over']: return a
        for s in self.smart:
            if s.won0 is None: s.won0 = g.won(s.w)
        L = a['level']; new = L != self.L
        if new: self.L, self.d, self.full, self.row = L, 0, False, dict(level=L, target=a['target'], next=a['next'], future=a['future'], gamblers=0.0, smart=0.0, others=sum(g.spent.values()), back=0.0); self.top = 0
        self.last = self.d >= R.TIMEOUT_DAYS - 1 and not a['jackpots'] and not self.filled(); self.have = g.tickets(L); self.later = g.tickets(L + 1)
        k = math.exp(-1 / 20); self.stretch = k * self.stretch + math.sqrt(1 - k * k) * self.r.gauss(0, 1); self.pace = math.exp(.3 * self.stretch - .045); f = min(DAILY * self.pace * math.exp(.35 * self.r.gauss(0, 1) - .06), .4) * self.prize
        b4 = sum(g.spent.values()); who = self.r.sample(self.fun, self.r.randrange(3, 8))
        for w in who: self.buy(w, f * (1 - BOX) / len(who))
        for w in who[:max(1, min(len(who), int(f * BOX / .02)))]: self.box(w, f * BOX / max(1, min(len(who), int(f * BOX / .02))))
        self.row['gamblers'] += sum(g.spent.values()) - b4; b4 = sum(g.spent.values())
        if new:
            if self.returns > .05 and len(self.smart) < MANY:
                for _ in range(min(round(.3 * len(self.smart)) + 2, MANY - len(self.smart))): self.join()
            for s in self.smart:
                s.level_paid = 0.0; m = self.money(s)
                if s.new and m > 8:
                    try: g.whale(s.w, 1); s.paid += 4; s.new = False; m -= 4
                    except Reverted: pass
                x = min(10.0, .1 * m)
                if x > .02 and self.box(s.w, x): s.paid += x
            self.a = g.status()
        if not a['jackpots'] and not self.full:
            if self.last:
                miss = self.a['target'] - self.a['next']
                for pt in range(4):
                    if self.filled(): break
                    self.bets(pt)
                by = 'buyers' if self.filled() else 'owners' if self.rescue() else 'nobody'; self.ends.append(dict(level=L, missing=round(miss, 2), saved_by=by)); self.saved += 1
            else: self.bets()
        self.flip(); self.row['smart'] += sum(g.spent.values()) - b4
        if a['jackpots']: self.top = a['current']
        full = self.filled() or self.full; owed = g.view('claimablePoolView()'); have = max(g.tickets(L), 1); s = g.next_day(); self.t += 1; self.d += 1
        if not (L % 5 == 0 and full and not self.full): self.row['back'] += max(g.view('claimablePoolView()') - owed, 0) / ETH / have / price(L)
        self.full = full
        if s['level'] != L or s['over']: self._level_done(s)
        return s
    def _level_done(self, s):
        g, L, r = self.g, self.L, self.row; r.update(days=self.d, others=round(sum(g.spent.values()) - r['others'] - r['gamblers'] - r['smart'], 1), over=s['over']); r['gamblers'] = round(r['gamblers'], 1); r['smart'] = round(r['smart'], 1); r['back'] = round(r['back'], 2)
        if self.top and L % 100: self.prize = self.top * .48
        r['prize'] = round(self.prize, 1); r['smart_players'] = len(self.smart); self.levels.append(r)
        if s['over']: return
        self.short = (self.short + [1 if self.ends and self.ends[-1]['level'] == L else 0])[-5:]; q = sum(self.short) / len(self.short) * 2 / (4 + self.saved); back = r['back'] if L % 5 else (self.levels[-2]['back'] if len(self.levels) > 1 else .8)
        month = lambda rate, ok: max(rate * (.6674 * back * ok ** 9.5 + .3333), .01) ** (30 / (9.5 * self.d)) - 1
        self.returns = .6 * self.returns + .4 * month(1 + (295 - 60) * .395 / 340, 1 - q); stay = []
        for x in self.smart:
            rating = 115 + (self.t - x.since) * 1.0 + 180; pays = 1 + (min(rating, 400) - 60) * .395 / 340 + (min(max(rating - 400, 0), 100) * .00044); ok = 1.0
            if q: ok = 1 / (1 + math.exp(-(math.log((1 - q) / q) + x.lean / 2 + self.r.gauss(0, SPREAD / 2))))
            x.expect += min(self.d / 60, 1) * (month(pays, ok) - x.expect); m = self.money(x)
            if self.t - x.since > 60 and x.expect < x.ask or m < 1 or self.t - x.since > x.patience and m < x.start: continue
            stay.append(x)
        self.smart = stay or self.smart[:2]
