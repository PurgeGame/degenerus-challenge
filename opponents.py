"""The opponents in "How does this game die?", every one of them with their own wallet. The six rules, the forecast and the pools are in rules.py. This file says who the players are.

  Gamblers. Together they spend exactly what rule 1 says. Every day it's a different mix of people:
    - A bet is about 0.09 ETH on average at first. Half are below 0.03 ETH, one in ten is above 0.2. When the target doubles, they spend twice as much together: about 1.7 times as many people come, and each bets about 1.2 times as much.
    - Three quarters of the money buys tickets, a quarter luckboxes. Each person buys one or the other.
    - One newcomer in 100 becomes a regular, who plays every other day and stops after 100 days on average. At most half of a day's players are regulars. Their Degen Rating grows with every day they play, so their luckboxes get better.
  Smart money. Every player has their own start day, Degen Rating, luckbox returns (1.05 when new, 1.35 after 180 days) and the APR they ask, anywhere from 100% to 200%.
    - They decide with their own returns. Who gets the most compared with what they ask goes first, up to 10 ETH a level each (five whale passes count for two levels).
    - Somebody new starts when there's more to win than those who play can take, counting on 1.20, what luckboxes give on average in the first 180 days.
    - After every level, they add up what all their bets of the last ten levels were worth: tickets by what they really won, the rest by the forecast, with the daily luckbox and the levels they saved. If that's less than the APR they ask, they quit, at most one in ten per level, whoever does worst first. They keep their tickets, still help save a level, and come back when it pays again, with a new streak.
  Everybody has their own tickets, FLIP and wins. A luckbox rolls for one level, like in the game. Who wins a prize is drawn by tickets (BAF and Decimator: by FLIP).
  When there would be more than 200 gamblers a day or 5 new smart players, each one here stands for several people just like them. All limits still count per person.

    from opponents import start
    p = start(seed=1); g = p.g                  # the first day of Degenesis. level=11: level 11 of a normal game opens (only for the spite bonus)
    while not g.dead and g.sale() < 200:
        # your moves: p.buy('me', 5)   p.box('me', 10, wallets=3)   p.passes('me', 5)
        # in Degenesis week (p.week days to go) your Degenesis boxes are bought for you, for all your credit. p.no_boxes.add('me') stops that
        p.day()                                 # everybody else plays, then the day ends
    print(p.rows[-1], p.worth('me'))            # worth = ETH out minus ETH in, and what 'me' still owns
Use other names ('copy1', ...) for people who copy you. p.quote() shows what every bet makes right now for smart money on average. p.fork() is a copy to try things on. p.people('gamblers') and p.people('smart money') list the players."""
from rules import *
BET, SIZES, MOST, NEW, STAYS, QUITS = .04, 1.5, 200, .01, .5, .01          # gamblers: the middle bet, how far bets are apart, wallets a day, how many newcomers become regulars, how often those play, how many of them stop each day
FIRST, START, GROWING, FULL, GRID = 175.2, 1.05, 1.20, 180, (1.0, 1.25, 1.5, 1.75, 2.0)      # level 10's target; what luckboxes give a new smart player, on average over the first 180 days, and after how many days they give the most
QUIT = .1                                               # at most this share of the smart players quits after one level, whoever's doing worst first. The others wait and see if it gets better with fewer players

class Paying(Pools):
    """The pools, with one roll per luckbox and a note of who gets paid."""
    boxes = None; paid = (); who_is = None             # who_is(group): that group's luck and book, for orders that waited until the level was full
    def _cash(self, level, w, who=None):
        by = None if who is None else 'FLIP'; who = who or self._shares(level); super()._cash(level, w, who)
        for group in ('gamblers', 'smart money'):
            if who.get(group) and w: self.paid.append((group, by, float(w) / ETH * who[group]))
    def _inside(self): return self.boxes and self.boxes[2]
    def _open_last(self, who, eth, returns, size, inside, L):
        if inside: self.boxes = *self.who_is(who), [(i, x * LAST_DAY, ret, n) for i, x, ret, n in inside]
        self._open(who, eth, returns, size, L); self.boxes = None
    def _to_tickets(self, who, eth, inside, L):
        super()._to_tickets(who, eth, inside, L)
        for i, x, _, _ in inside or (): self.who_is(who)[1].add(L, i, x / price(L))
    def _open(self, who, eth, returns, size, L):
        if self.boxes is None: return super()._open(who, eth, returns, size, L)
        r, book, orders = self.boxes; back = 0.0
        for i, x, ret, n in orders:                     # wallet, ETH, what luckboxes give it, how many boxes
            back += x * ret * CASH; book.out[i] += x * ret * CASH; k = max(1, min(int(n), 4))
            for _ in range(k):
                if r.random() < .4:                     # 40% of boxes give tickets, all for one level
                    far = r.random() < .25; l = L + (10 + r.randrange(89) if far else r.randrange(10))
                    t = x / k * ret * TICKETS / .4 * (1.375 if far else .875) * _luck(r) / .941 / price(l); self.tix[l][who] += t; book.add(l, i, t)
        self.F -= min(wei(back), self.F); self.cash[who] += back
def _luck(r):
    u = r.random()
    for c, a, b in ((.01, 4, 6.5), (.04, 2, 3.5), (.20, 1, 1.6), (.45, .5923, .9923), (.30, .36, .72)):
        if u < c: return a + (b - a) * u / c
        u -= c
    return .5

class Book:
    """What everybody in a group has: tickets per level, FLIP, ETH in and out."""
    def __init__(self): self.held, self.sum, self.flip, self.scale, self.into, self.out = defaultdict(list), defaultdict(float), defaultdict(float), 1.0, defaultdict(float), defaultdict(float)
    def add(self, level, i, n): self.held[level].append((i, n)); self.sum[level] += n
    def earn(self, i, eth, flip): self.into[i] += eth; self.flip[i] += flip / self.scale
    def draw(self, r, by, level, k):                    # k of them, by their tickets for this level or by their FLIP
        if by: ids, w = list(self.flip), list(self.flip.values())
        else: ids, w = [i for i, _ in self.held[level]], [n for _, n in self.held[level]]
        return r.choices(ids, w, k=k) if ids and sum(w) > 0 else []
    def copy(self):
        b = copy.copy(self); b.held = defaultdict(list, {l: list(x) for l, x in self.held.items()})
        for k in ('sum', 'flip', 'into', 'out'): setattr(b, k, defaultdict(float, getattr(self, k)))
        return b

class Player:                                           # n = how many people it stands for
    __slots__ = 'id', 'n', 'since', 'ask', 'room', 'net', 'quick', 'past', 'until', 'size', 'played', 'due', 'away'
    def __init__(self, id, n, since, ask=0.0, size=0.0, due=False): self.id, self.n, self.since, self.ask, self.size, self.due = id, n, since, ask, size, due; self.room, self.net, self.quick, self.past, self.until, self.played, self.away = float(EACH), 0.0, 0.0, (), 0, 0, False      # net, past: what their bets on this level and the last ten are worth above the APR they ask
    def __deepcopy__(self, memo): c = copy.copy(self); return c

class Everybody(Opponents):
    def __init__(self, g, seed=0):
        self.cr = random.Random('players-%s' % seed); self.books = {'gamblers': Book(), 'smart money': Book()}; self.regulars, self.smart, self.away, self.count, self.moves, self.seen, self.crew = [], [], [], 0, 0, 0, []
        g.__class__ = Paying; g.paid = []; g.who_is = self.who_is; super().__init__(g, seed); self.purse = 0.0; self.had = {}
        for d, n in self.crew:                          # who's there from the first ten levels
            k = max(1, round(n))
            for _ in range(k): self.smart.append(self.person('s', 1, d, 1 + self.cr.random())); self.smart[-1].until = 100
        for k in range(8 * (not self.new)): q = self.person('g', 1, -self.cr.randrange(50), size=self.cr.lognormvariate(0, SIZES)); q.played = -q.since // 2; self.regulars.append(q)
        for w, b in self.books.items():
            ps = self.smart if w == 'smart money' else self.regulars; all_ = sum(q.n for q in ps)
            for q in ps: b.flip[q.id] = self.flips[w] * q.n / all_
            for l, d in g.tix.items():
                if d.get(w, 0) > 0:
                    for q in ps: b.add(l, q.id, d[w] * q.n / all_)
    def credit(self, who, eth, flip):                   # Degenesis boxes, for each of them by what they spent today
        b = self.books.get(who)
        if b is None: return
        had = self.had.get(who, {}); new = {i: x - had.get(i, 0.0) for i, x in b.into.items()}; all_ = sum(new.values())
        for i, x in new.items(): b.earn(i, eth * x / all_, eth * flip * x / all_)
        self.had[who] = dict(b.into)
    def who_is(self, group): return self.cr, self.books[group]
    def person(self, kind, n, since, ask=0.0, size=0.0, due=False): self.count += 1; return Player('%s%d' % (kind, self.count), n, since, ask, size, due)
    plan = None; closed = False; grid = GRID; money = MONEY; day_cap = [float('inf')] * 7
    def stress(self, level, gamblers=0.0, new=False, redraw=True):
        """Only for tests, because it breaks the assumptions. From this level on, gamblers spend this share of what rule 1 says, and no new smart players come (unless new=True). Smart money knows about it.
        redraw: on that day, everybody who plays or has quit gets a new APR they ask for, evenly spaced from 1% to 100%, and takes quick bets from 5% times that on."""
        self.plan = level, gamblers, not new, redraw; return self
    def redraw(self):
        b = self.books['smart money']; all_ = sum(q.n for q in self.smart + self.away); ps = []; parts = {}
        for q in self.smart + self.away:                            # nobody stands for more than one in 100, so they can leave one by one
            k = max(math.ceil(q.n / all_ * 100 - 1e-9), 1) if q.n >= 2 else 1; mine = [q] + [copy.copy(q) for _ in range(k - 1)]
            for j, c in enumerate(mine): c.n = q.n / k if j else c.n
            for j, c in enumerate(mine[1:]): self.count += 1; c.id = 's%d' % self.count
            q.n /= k; ps += mine
            if k > 1: parts[q.id] = [c.id for c in mine]
        for l, x in b.held.items(): b.held[l] = [(j, n / len(parts[i])) for i, n in x if i in parts for j in parts[i]] + [(i, n) for i, n in x if i not in parts]
        for d in (b.flip, b.into, b.out):
            for i, js in parts.items():
                v = d[i] / len(js)
                for j in js: d[j] = v
        self.cr.shuffle(ps); at = 0.0
        for q in ps: q.ask = .01 + .99 * (at + q.n / 2) / all_; at += q.n; q.past = ()
        self.smart = [q for q in ps if not q.away]; self.away = [q for q in ps if q.away]; self.moves += 1; self.grid = (0.0, .03, .1, .3, 1.0); self.rate = .5; self.per_ask = self.bets(1.0)[0]
    def enough(self): return 1 + .05 * min((q.ask for q in self.smart + self.away if q.room > 0), default=1.0) if self.grid is not GRID else 1.05
    def takes(self, q): return self.grid is GRID or self.makes >= 1 + .05 * q.ask      # is this quick bet good enough for them?
    def can_bet(self): return not self.closed or self.away or any(q.room > 1e-6 for q in self.smart)
    def day(self):
        if self.plan and self.g.sale() >= self.plan[0]:
            _, self.many, self.closed, new = self.plan; self.plan = None; self.look()
            if new: self.redraw()
        return super().day()
    def people(self, group='smart money'):
        """The players who are around now: what they are, and what they've put in and won so far."""
        b = self.books[group]
        return [dict(id=q.id, people=round(q.n, 1), since=q.since, rating=round(self.stars(q), 2), ask=round(q.ask, 2) or None, put_in=round(b.into[q.id], 2), won=round(b.out[q.id], 2), flip=round(b.flip[q.id] * b.scale * self.coin, 2)) for q in (self.smart if group == 'smart money' else self.regulars)]
    def stars(self, q): return 1.15 + 1.85 * min((self.t - q.since) / FULL, 1) if q.ask else 3 * min(q.played / FULL, 1)      # Degen Rating
    def gives(self, q): return START if q.away else START + (TOP - START) * min((self.t - q.since) / FULL, 1)                                      # what luckboxes give a smart player
    @staticmethod
    def kick(rating): return .20 * (1 - .75 * min(max(rating - 1, 0) / 1.55, 1))                                              # FLIP for whoever referred the buyer of a luckbox
    # ---- smart money as a whole, for the forecast
    known = None, 0.0, 0.0
    def _all(self):                                     # how many smart players there are, and how far their ratings have grown on average
        key = self.t, self.count, self.moves, len(self.smart)
        if self.known[0] != key: n = sum(q.n for q in self.smart); self.known = key, n, sum(q.n * min((self.t - q.since) / FULL, 1) for q in self.smart) / n if n else 0.0
        return self.known
    def wallets(self): return self._all()[1] if self.count else super().wallets()
    def grown(self): return self._all()[2] if self.count else super().grown()
    def fork(self, seed=None):
        g, b, c = self.g, self.books, self.cr; self.g = self.books = None; q = copy.deepcopy(self); self.g, self.books = g, b
        q.g = g.clone(); q.g.__class__ = Paying; q.g.paid = []; q.g.who_is = q.who_is; q.books = {w: x.copy() for w, x in b.items()}; q.r = random.Random(seed); q.cr = random.Random(q.r.random()); q.g.rng = random.Random(q.r.random()); return q

    # ---- rule 1
    def gamble(self, eth):
        if eth <= 0: return
        g, r, b, L, T = self.g, self.cr, self.books['gamblers'], self.g.sale(), self.t; grow = (self.draws() / FIRST) ** .25; mean = BET * math.exp(SIZES ** 2 / 2) * grow
        many = max(eth / mean, 2); k = max(2, min(MOST, round(many))); each = many / k       # that many people, as k wallets that stand for `each` of them
        self.regulars = [q for q in self.regulars if r.random() > QUITS]; back = [q for q in self.regulars if r.random() < STAYS]; r.shuffle(back); today = []; n = 0.0
        for q in back:
            if n + q.n > many / 2: continue             # number 2: it's mostly different people from day to day
            today.append(q); n += q.n
        for _ in range(max(1, round((many - n) / each))):
            q = self.person('g', each, T, size=r.lognormvariate(0, SIZES)); today.append(q); self.seen += each
            if r.random() < NEW: self.regulars.append(q)
        r.shuffle(today); cut = max(1, round(len(today) * BOXES)); price_ = price(L)
        for kind, some, money in (('box', today[:cut], eth * BOXES), ('tickets', today[cut:], eth * (1 - BOXES))):
            unit = money / sum(q.n * q.size for q in some); orders = []; flip = refer = extra = 0.0; late = self.late(money)
            for q in some:
                one = unit * q.size; x = one * q.n; star = self.stars(q)
                if kind == 'box':                       # the luckbox bonus fades between 10 and 40 ETH a person
                    top = .90 + (TOP - .90) * min(q.played / FULL, 1); ret = top if top < 1 or one <= 10 or late == 1 else 1 + (top - 1) * (10 + min(one - 10, 10) * .75 + max(min(one - 20, 20), 0) * .25) / one
                    f = x * ret * COIN * (1 + (LAST_DAY - 1) * late); refer += x * self.kick(star); orders.append((q.id, x, ret, q.n))
                else:
                    big = one >= 10 * price_; f = x * (.15 if big else .10); refer += x * (.15 if big else .20); m = min(one * R.century_bonus(round(100 * star)), 20) * q.n if L % 100 == 0 else 0.0; extra += m; orders.append((q.id, x, m))
                b.earn(q.id, x, f); flip += f
            if kind == 'box': self.order('gamblers', orders, money, late)
            else:
                g.buy('gamblers', money, extra / money); l = g._ticket_level()
                for i, x, m in orders: b.add(l, i, (x + m) / price(l))
            self.unreferred(refer * (1 - REFERRED)); refer *= REFERRED; self._paid('gamblers', money, flip); self.flips['smart money'] += refer; self.coin_in += refer; self.spread_refer(refer)
        for q in today: q.played += 1
    def late(self, money):                              # on the last day: the share of these orders that fits into what's missing. The rest comes after the level is full
        need = (self.g.target_wei() - self.g.N + 1) / ETH if self.g.last_day() else 0.0; return 0.0 if need <= 0 or money <= 0 else 1.0 if self.g.waits(money) else need / money
    def order(self, group, orders, money, late):        # luckboxes, one roll each
        g = self.g; parts = (1.0,) if late in (0, 1) else (late, 1 - late)
        for k in parts: g.boxes = *self.who_is(group), [(i, x * k, ret, n) for i, x, ret, n in orders]; g.box(group, money * k, 1.0); g.boxes = None
    def spread_refer(self, flip):                       # who referred the gamblers: any smart player
        b = self.books['smart money']; ps = self.smart or self.away
        if not ps: return                               # nobody yet
        q = self.cr.choices(ps, [q.n for q in ps])[0]; b.flip[q.id] += flip / b.scale

    # ---- rules 2 and 3
    def line(self):                                     # smart players with something left for this level, whoever gets the most for what they ask first. At x00 it's the highest rating
        if self.g.sale() % 100 == 0: return sorted((q for q in self.smart if q.room > 0), key=lambda q: q.since)
        B = self.per_ask; return sorted((q for q in self.smart if q.room > 0), key=lambda q: -self.gives(q) * self.at(B, q.ask))
    def at(self, v, ask):                               # between two points of the grid
        g = self.grid; k = 0
        while k < 3 and ask > g[k + 1]: k += 1
        w = (ask - g[k]) / (g[k + 1] - g[k]); return v[k] * (1 - w) + v[k + 1] * w
    per_ask = (1.0, .9, .8, .7, .6)
    def bets(self, step):                               # what 1 ETH of luckboxes (per 1.00 they give) and of whale passes makes, by APR asked
        f = self.kick(3.0) * self.coin; return [(self.box_makes(a, step, TOP) - self.refer('smart money') * self.coin) / TOP for a in self.grid], [self.pass_makes(a, step) for a in self.grid]
    def take(self, eth, ps):                            # who pays: (player, ETH), each up to what they have left
        out = []
        for q in ps:
            if eth <= 1e-9: break
            x = min(q.room * q.n, eth); out.append((q, x)); eth -= x
        return out, eth
    def spend(self, q, x, makes): q.room -= x / q.n; q.net += x / q.n * (makes - 1)      # what it makes: 1.00 is the APR they ask
    def daily(self, q): return (max(self.gives(q), GROWING) if self.t - q.since < FULL else TOP) * self.at(self.per_ask, q.ask) + self.kick(self.stars(q)) * self.coin      # what the luckbox for the streak makes. New players count that their rating will grow
    def newcomers(self, eth, most=2.0, makes=None):                 # as many as it takes to bet this much, asking up to `most`. Whoever quit before comes back first, with a new streak
        n = math.ceil(eth / EACH - 1e-9); out = []; L = self.g.sale()
        for q in sorted((q for q in self.away if q.ask <= most), key=lambda q: q.ask):
            if n <= 0: break
            v = GROWING * self.at(self.per_ask, q.ask) + .19 * self.coin; m = makes(q) if makes else self.makes / (1 + q.ask * self.days[1] / 365)
            if not self.takes(q) and not makes or EACH * (m - 1) < price(L) * self.days[1] * (1 - v): continue      # they only come back for a bet that also makes up for the daily luckbox
            q.since, q.room, q.net, q.past, q.due, q.away = self.t, float(EACH), 0.0, (), L >= q.until, False; out.append(q); n -= q.n
        if out: ids = {q.id for q in out}; self.away = [q for q in self.away if q.id not in ids]; self.moves += 1
        if n > 0 and not self.closed:
            n = math.ceil(n); k = min(5, n)
            for j in range(k): out.append(self.person('s', n // k + (j < n % k), self.t, 1 + (most - 1) * (j + self.cr.random()) / k, due=True))
        self.smart += out; return out
    def open_boxes(self, orders):                       # [(player, ETH)]
        g, b = self.g, self.books['smart money']; money = sum(x for _, x in orders)
        if money <= 0: return
        os = [(q.id, x, self.gives(q), max(q.n, 1)) for q, x in orders]; flip = 0.0; late = self.late(money)
        for q, x in orders: f = x * (self.gives(q) * COIN * (1 + (LAST_DAY - 1) * late) + self.kick(self.stars(q))); b.earn(q.id, x, f); flip += f
        self.order('smart money', os, money, late); self._paid('smart money', money, flip); self.long += money
    def give_passes(self, buyers, single=False):        # [(player, passes)]
        g, b = self.g, self.books['smart money']; n = round(sum(k for _, k in buyers)); L = g._open_level(); pc = PC(g)
        if n < 1: return
        had = [g.tix[L + i]['smart money'] for i in range(100)]; f = self.flips['smart money']; self.passes('smart money', n, single=single); all_ = sum(k for _, k in buyers)
        if single:
            for i in range(100): g.tix[L + i]['smart money'] -= n // 5 * TK(L + i)      # everybody buys one, so nobody gets the sixth one free
        for q, k in buyers: b.earn(q.id, pc * n * k / all_, (self.flips['smart money'] - f) * k / all_)
        for i in range(100):
            d = g.tix[L + i]['smart money'] - had[i]
            for q, k in buyers: b.add(L + i, q.id, d * k / all_)
    def left(self):                                     # how much more they can bet today, so that the Degenesis boxes and the first passes that come with it still fit into the day's cap
        return ((self.day_cap[7 - self.week] if self.week else float('inf')) / 1.25 - (self.spent['smart money'] - self.credited['smart money']) - PC(self.g) * (sum(q.n for q in self.smart if q.due) + 1)) / (1 + PC(self.g) / EACH)
    def budget(self): g = self.g; return (self.money if g.target_wei() < R.TARGET_CAP else min(self.money, MONEY)) * (g.pot() - g.earned)      # rule 3: what comes in for long bets on one day
    def week_bets(self):                                # Degenesis week: every purchase brings the same credit for boxes, so they take whatever makes the most, tickets, luckboxes or whale passes, until nothing is good enough or the day's cap is reached
        self.look(); k = 1.0
        while k > .02:
            x = min(k * max(self.g.pot(), 50) / 6, self.left())
            if x < .05: break
            self.purse = self.left(); long = self.invest(x, True); ticket = self.tickets_make(x) / self.enough(); got = 0.0
            if long >= max(ticket, 1): got = self.invest(x)
            if not got and ticket >= 1: got = self.take_tickets(x)
            if got < x / 2: k /= 2
        self.purse = 0.0
    def invest(self, one=None, ask_only=False):         # long bets, with up to 5% of all the ETH in the game a day. one: only one bet, of about this much ETH; ask_only: what the best one makes next to what they ask
        g = self.g; pk = 5 * PC(g); day = self.budget(); step = min(day / 12, max(g.pot(), 50) / 6)
        had = self.spent['smart money']
        if one: day = 12 * one; step = one
        else: self.purse = min(self.purse + day, max(day, pk))
        self.look(); ok = 1 - self.chance(); self.behind[g.day] = self.gap      # what's left can wait for the next day, up to a pack of five passes
        for _ in range(1 if one else 24):
            B, P = self.bets(step); self.per_ask = B; streak = price(g.sale()) * self.days[1] / EACH; now = [max(GROWING * x + .19 * self.coin, y) * ok - streak * max(1 - GROWING * x - .19 * self.coin, 0) for x, y in zip(B, P)]      # somebody new also has to pay for the daily luckbox
            add = self.box_adds(step, ok=ok); now = [x + add for x in now]
            box = lambda q: (self.gives(q) * self.at(B, q.ask) + self.kick(self.stars(q)) * self.coin) * ok + add; pack = lambda q: self.at(P, q.ask) * ok + self.box_adds(max(step, pk), ok=ok) if q.room >= EACH else 0.0; best = lambda q: max(box(q), pack(q))
            if ask_only: return max([now[0], *(best(q) for q in self.smart if q.room > 0)])
            if step > self.purse: step = self.purse
            if step < min(day / 100, .5) and not one: break
            good = sorted((q for q in self.smart if q.room > 0 and best(q) >= 1), key=best, reverse=True); room = sum(q.room * q.n for q in good)
            if room < step and now[0] >= 1:             # they can't take it all. Is there enough in it for somebody new?
                G = self.grid; most = G[-1] if now[-1] >= 1 else next(G[i] + (G[i + 1] - G[i]) * (now[i] - 1) / (now[i] - now[i + 1]) for i in range(4) if now[i] >= 1 > now[i + 1])
                rest = step - room - sum(q.room * q.n for q in self.smart if q.room > 0 and q.ask <= most and best(q) < 1)      # those who wait until their own returns are good enough
                if rest > 0: good += [q for q in self.newcomers(rest, most, lambda q: max(GROWING * self.at(B, q.ask) + .19 * self.coin, self.at(P, q.ask)) * ok + add) if best(q) >= 1]
            if not good: break
            if pack(good[0]) > box(good[0]):            # the best bet is a pack of whale passes
                if self.purse < pk: break               # saves up for it
                left = int(max(step, pk) / pk + 1e-9); packs = []
                for q in good:
                    if left and pack(q) >= max(box(q), 1): packs.append((q, min(q.n, left))); left -= packs[-1][1]
                self.give_passes([(q, 5 * n) for q, n in packs])
                for q, n in packs: self.purse -= pk * n; self.spend(q, pk * n, pack(q)); q.until = g.sale() + 100
            else:
                some, _ = self.take(step, [q for q in good if box(q) >= max(pack(q), 1)]); x = sum(x for _, x in some); self.open_boxes(some); self.purse -= x
                for q, x in some: self.spend(q, x, box(q))
            self.look()
        return self.spent['smart money'] - had
    def more(self, who, eth, wallets=1):                # x00 bonus tickets for the next ETH: everybody has their own rating, and 10 ETH for the level
        if who != 'smart money' or self.g.sale() % 100 or eth <= 0 or not self.smart: return super().more(who, eth, wallets) if who != 'smart money' else 0.0
        some, rest = self.take(eth, self.line()); return (sum(x * R.century_bonus(round(100 * self.stars(q))) for q, x in some) + rest * R.century_bonus(115)) / eth
    def buy(self, who, eth, wallets=1):
        if who != 'smart money': return super().buy(who, eth, wallets)
        g, b = self.g, self.books[who]; some, rest = self.take(eth, [q for q in self.line() if self.takes(q)] if not g.last_day() else self.line())
        if rest > 1e-9: more, rest = self.take(rest, self.newcomers(rest)); some += more
        if rest > 1e-9:                                   # only in tests without new players: that's all they buy, except on the last day
            if g.last_day(): ps = self.smart + self.away; n = sum(q.n for q in ps); some = some + [(q, rest * q.n / n) for q in ps]
            else: eth -= rest
        if eth <= 1e-9: return
        m = self.more(who, eth); l = g._ticket_level(); g.buy(who, eth, m); self._paid(who, eth, .30 * eth)
        g.tix[l]['slice'] += 1e-6 * eth * (1 + m) / price(l); self.quick_in += eth
        for q, x in some: q.room -= x / q.n; q.quick += x / q.n; b.earn(q.id, x, .30 * x); b.add(l, q.id, x * (1 + m) / price(l))
    def join(self):                                     # whoever is new gets a whale pass
        due = [q for q in self.smart if q.due]; n = sum(q.n for q in due)
        if n >= (1 if self.g._open_level() % 100 else 2) and self.g.jackpot is None and not self.g.full:
            self.give_passes([(q, q.n) for q in due], single=True); self.purse -= PC(self.g) * n      # comes out of the 5% a day too
            for q in due: q.due = False; q.until = self.g.sale() + 100
    def leave(self, bets):                              # everything they bet on the last ten levels, with the daily luckbox and the levels they saved: if it's worth less than the APR they ask, they quit. They keep their tickets
        for q in self.smart: q.past = (q.past + (q.net + (q.quick * (self.paid_back / (1 + q.ask * self.days[1] / 365) - 1) if q.quick else 0.0),))[-10:]; q.net = q.quick = 0.0; q.room = min(q.room + EACH, EACH)
        for q in self.away: q.room = float(EACH); q.quick = 0.0
        left = max(QUIT * self.wallets(), 1)
        for q in sorted((q for q in self.smart if len(q.past) == 10 and sum(q.past) < 0), key=lambda q: sum(q.past)):
            if left <= 0: break
            left -= q.n; q.away = True; self.away.append(q)
        self.smart = [q for q in self.smart if not q.away]; self.moves += 1
        if len(self.away) > 200 and not self.closed:                        # those who quit and ask about the same become one
            old = {}
            for q in self.away:
                a = old.setdefault((round(q.ask * 20), q.until <= self.g.sale()), q)
                if a is not q: a.n += q.n
            self.away = list(old.values())
        if len(self.smart) > 400 and not self.closed:                       # small ones that ask about the same and have their full rating become one
            all_ = self.wallets(); old = defaultdict(list); rest = []
            for q in self.smart: (old[round(q.ask * 10)] if self.t - q.since >= FULL and q.n < all_ / 1000 else rest).append(q)
            for qs in old.values():
                a = qs[0]; a.n = sum(q.n for q in qs); rest.append(a)
            self.smart = rest
    def streak(self):                                   # everybody buys a luckbox for one ticket price a day, good bet or not
        x = price(self.g.sale()); self.open_boxes([(q, q.n * x) for q in self.smart])
        for q in self.smart: q.net += x * (self.daily(q) - 1)
        return x * self.wallets()

    # ---- rule 5
    def best(self, miss, had=0.0):                      # luckboxes for all of it: 10 ETH each, the best returns first, and somebody new for the rest. had = what they've already bought that way
        out = []
        for q in sorted(self.smart, key=lambda q: q.since) + self.away:      # those who quit help too, because they still have tickets
            k = min(EACH * q.n, had); had -= k; x = min(EACH * q.n - k, miss); miss -= x
            if x > 0: out.append((q, x))
            if miss <= 1e-12: return out, 0.0
        return out, miss
    def top_for(self, miss, had=0.0): some, rest = self.best(miss, had); return (sum(x * self.gives(q) for q, x in some) + START * rest) / miss
    def save_with(self, miss, had=0.0):
        some, rest = self.best(miss, had)
        if rest > 0: more, rest = self.take(rest, self.newcomers(rest)) if not self.closed else ([], rest); some += more
        if rest > 0: n = sum(q.n for q, _ in some); some = [(q, x + rest * q.n / n) for q, x in some]      # only in tests without new players: everybody pays more than 10 ETH
        self.open_boxes(some)
        for q, x in some: q.net += x / q.n * (self.makes - 1)
    # ---- rule 6, and who won what today
    def use_flip(self):
        had = {w: self.g.tix[self.g.sale()][w] for w in self.books}; f = {w: self.flips[w] for w in self.books}; super().use_flip()
        for w, b in self.books.items():
            n = self.g.tix[self.g.sale()][w] - had[w]
            if f[w] > 0: b.scale *= max(self.flips[w] / f[w], 1e-9)
            if n > 0:
                who = b.draw(self.cr, 'FLIP', 0, 50)
                for i in who: b.add(self.g.sale(), i, n / len(who))
    def settle(self, L):
        g = self.g
        for w, b in self.books.items():
            win = b.draw(self.cr, None, L, 1)
            for group, by, eth in g.paid:
                if group == w:
                    who = b.draw(self.cr, by, L, 10)
                    for i in who: b.out[i] += eth / len(who)
            for l in range(L, L + 102):                 # tickets and passes that were won today
                d = g.tix[l][w] - b.sum[l] if l in g.tix else 0.0
                if d > 1e-9 and win: b.add(l, win[0], d)
        g.paid.clear()
    def close_level(self, L, tickets):
        super().close_level(L, tickets)
        for w, b in self.books.items():
            b.held.pop(L, None); b.sum.pop(L, None); b.scale *= keeps(L); most = max(b.flip.values(), default=0) * 1e-6; b.flip = defaultdict(float, {i: x * b.scale for i, x in b.flip.items() if x > most}); b.scale = 1.0

def start(seed=0, level=1, money=MONEY, degenesis=float('inf'), crowd=float('inf')):
    """The day Degenesis opens, with nobody in the game yet. level=11: level 11 of a normal game opens instead (only for the spite bonus, where money, degenesis and crowd are set and you can't pick them). Another seed is other luck.
    money: rule 3, the share of all the ETH in the game that smart money has for long bets each day. Pick any you like from .02 up. It stays the same for the whole game. (Once a target reaches the contracts' limit of 50 million ETH, it's .05 at most, or there soon wouldn't be enough ETH in the world.)
    degenesis: rule 3, the most ETH smart money puts in on each of the seven days of Degenesis, for everything together: one number for all of them, or a list of seven, like [100, 200, 300, 400, 500, 600, 700]. No limit, or any you like from 100 ETH a day up. money only counts after that week.
    crowd: rule 1, how fast gamblers can grow. Half of what they spend follows the target at once, the other half grows by at most this much a day. No limit, or any you like from .02 up. The doubling at x00 comes on top."""
    assert level == 1 or (money, degenesis, crowd) == (MONEY, float('inf'), float('inf')), "the spite bonus has set behavior: leave out money, degenesis and crowd"
    assert money >= .02, 'rule 3: at least 2% a day'
    assert crowd >= .02, 'rule 1: gamblers can grow by at least 2% a day'
    caps = list(degenesis) if isinstance(degenesis, (list, tuple)) else [degenesis] * 7
    assert len(caps) == 7 and min(caps) >= 100, 'rule 3: at least 100 ETH a day in Degenesis, as one number or a list of seven'
    g, _ = (R.launch if level == 1 else R.first_ten)(seed); p = Everybody(g, seed); p.money = money; p.day_cap = caps; p.crowd_grows = crowd; return p
