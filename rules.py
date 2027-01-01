"""The six rules of the opponents in "How does this game die?", their forecast and the pools. opponents.py builds on this and gives everybody their own wallet. That's the file to use.

  1. Gamblers spend 2% of the previous level's target a day on average: 3/4 on tickets, 1/4 on luckboxes, good bet or not. Between 1% and 3% on any day.
     At x00 levels it's twice that, and of the level's own target: 4% a day on average, between 2% and 6%. Those have the biggest jackpots, so many more people come.
  2. Smart money buys tickets as long as the next ETH makes 5%, and luckboxes and whale passes as long as the next ETH makes the APR they ask, anywhere from 100% to 200%.
     Everybody starts with a whale pass and a Degen Rating of 1.15, and has 3.00 after 180 days. To keep the streak, each buys a luckbox for one ticket price a day, good bet or not.
  3. For long bets (luckboxes and passes) it has up to 5% of all the ETH in the game to spend each day. So more comes in when it's bigger. For quick bets (tickets) there's always enough.
     Each player bets up to 10 ETH a level. When there are more good bets than that, new ones start. Whoever's bets of the last ten levels were all together worth less than the APR they ask quits, at most one in ten after each level.
  4. They all use the same forecast: what came in over the last 30 days keeps coming (also from you and your copiers), as many tickets come during a level as in the middle one of the last ten, and levels keep growing like the last ten did (the middle one of them), but that fades out over the next 30 levels or so. A ticket for a later level wins what tickets won on the last ten levels, less if there are more of them. If it's there before its level opens, it also shares the early bird.
     When a level is over, they compare what its tickets won with what they had expected 1 to 99 levels before, and correct the forecast by that. They do the same with the tickets they buy for the level on sale. Recent levels count more.
     The chance that a level dies: none if average gamblers alone would fill it. If not, half, and less each time a level gets saved: 1 - (2 + saved) / (4 + saved).
     The more the target jumps, the less sure they are: at least 1% for every time it has doubled since the level before.
  5. On a level's last day they fill it if that makes 5%, or if everybody's tickets for later levels and FLIP are together worth ten times what they'd lose by saving it. FLIP counts for what it wins back in ETH.
     What 'me' has doesn't count for that, because you might not help. What your copiers have does.
     If it's still short an hour before the end, they count on at least a 50% chance that it dies, and buy tickets if that makes 5%.
  6. FLIP buys tickets once a level is full, up to 12% of the target. The rest goes for the BAF and the Decimator. Everybody wins there by how much FLIP they earned.
     day() spends your FLIP like that too. To keep it for later, take it out with x = p.flips.pop('me', 0) before each p.day(). g.flip_tickets('me', n) gives you n tickets for it, once a level is full."""
import math, random, copy, statistics
from collections import defaultdict, deque
import pool_rules as R
from pool_rules import Game, price, wei, ETH
DOUBLED = .01                                            # rule 4: for every time the target has doubled since the level before, they count on at least this chance that a level dies
EACH = 10                                                # ETH a smart player bets on a level at most. When there are more good bets than that, new ones start. Luckboxes give their best returns for a wallet's first 10 ETH
DAILY, LOW, HIGH, DRIFT = .02, .01, .03, .015            # rule 1: what gamblers spend a day on average, next to the target of the level before, and the least and most on one day. In all, they're never more than DRIFT ahead or behind, so it's 2.0% over any two months
CENTURY = 2                                              # rule 1: at x00 levels, gamblers spend this many times as much, and of the level's own target
BOXES, ASK, MONEY, FADE, TOP, SAVE, LAST, FLIP = .25, 1.0, .05, 30, 1.35, 10, .5, .12     # rules 1 to 6; ASK = the lowest APR anybody asks; TOP = what luckboxes give a regular with a Degen Rating of 3.00, for the first 10 ETH per wallet and level: 1.28, and 6.7% more in big boxes, where less goes to boons
TICKETS, CASH, COIN = .6952, .0417, .25                          # what's in a luckbox that gives 1.00: tickets, ETH, FLIP
SPREAD = [.65625 / 10] * 10 + [.34375 / 89] * 89        # which levels a luckbox's tickets are for, by what they cost: two thirds for this one and the nine after it, a third for the 89 after those

class Pools(Game):
    """The calculator, with luckboxes as measured on the real contracts."""
    def _open(self, who, eth, returns, size, more, L):
        back = float(eth) * returns * CASH; self.F -= min(wei(back), self.F); self.cash[who] += back
        for i, s in enumerate(SPREAD): self.tix[L + i][who] += float(eth) * returns * TICKETS * more * s / price(L + i)
    def whale(self, who, n=1, returns=1.0):             # the contracts take at most 1,000 passes in one buy. Here that's many buys at once
        if n > 1000 and 0 < n % 1000 < 2 and self._open_level() % 100 == 0: self.whale(who, n - 6, returns); n = 6     # one left over is too few at x00, so it's 995 + 6 instead of 1,000 + 1. That's as many free ones too
        big = n // 1000 * 1000 if n > 1000 else 0
        if big:
            before = self.cash[who]; N, F, held = self.N, self.F, {l: self.tix[l][who] for l in range(self._open_level(), self._open_level() + 101)}; super().whale(who, 1000, returns); k = big // 1000 - 1
            self.N += (self.N - N) * k; self.F += (self.F - F) * k; self.cash[who] += (self.cash[who] - before) * k
            for l, x in held.items(): self.tix[l][who] += (self.tix[l][who] - x) * k
        if n - big: super().whale(who, n - big, returns)
    def clone(self, avg=False):
        h = copy.copy(self); h.tix = defaultdict(lambda: defaultdict(float)); h.record = dict(self.record); h.cash = defaultdict(float); h.log = [{}]; h.fix = {}; h.rng = random.Random(1); h.flip_prizes = {'x': 1.0}
        if not avg: h.__class__ = Pools; h.tix.update({l: defaultdict(float, d) for l, d in self.tix.items()}); h.cash = defaultdict(float, self.cash); h.log = list(self.log); h.rng = copy.deepcopy(self.rng); h.flip_prizes = dict(self.flip_prizes); return h
        h.__class__ = Ahead; L = self.sale(); h.fix = AVERAGE
        for l in (L, L + 1): h.tix[l]['all'] = self.tickets(l)
        return h
AVERAGE = dict(add=500, swing_a=-1, swing_b=0, flip=False, keep=7, size=1000, king=False, solo_cards=False)
class Ahead(Pools):                                     # a look ahead with average luck
    later = 0.0; coins = 0
    def _finish(self, k):
        if self.coins != self.sale(): self.coins = self.sale(); self.tix[self.sale()]['all'] += FLIP * self.target() / price(self.sale())
        return super()._finish(k)
    def _passes(self, level, w, who=None):
        if w: self.later += w / ETH * (who or self._shares(level)).get('me', 0.0)
    def _open(self, who, eth, returns, size, more, L):
        self.F -= min(wei(float(eth) * returns * CASH), self.F)
        for i in (0, 1): self.tix[L + i]['all'] += float(eth) * returns * TICKETS * more * SPREAD[i] / price(L + i)
_take = R.skim_take
def take(N, F, k, level, last, add, a, b):              # a = -1: average luck
    if a != -1: return _take(N, F, k, level, last, add, a, b)
    x = R.skim_bps(k, level) + (200 if level % 10 == 9 else 0); r = F * 100 // N; x = x + (200 - r) * 2 if r < 200 else max(x - min(r - 200, 400), 0)
    if last and N * 10000 // last > 12500: o = N * 10000 // last - 12500; x += min(o * 4000 // (o + 10000), 3500)
    return min(N * (x + add) // 10000, N * 8000 // 10000)
R.skim_take = take

class Opponents:
    """p = start(seed). p.g is the game (pool_rules.Game), p.rows has one row per finished level."""
    def __init__(self, g, seed=0):
        self.g, self.r, self.t, self.rows, self.saved = g, random.Random('opponents-%s' % seed), 0, [], 0      # t = days since level 11 opened; saved = levels saved on their last day
        self.ahead = 0.0                                # how much more than 2% a day gamblers have spent so far, in all
        self.boxed, self.owns = defaultdict(float), defaultdict(dict); self.spent, self.bought = defaultdict(float), defaultdict(float)    # who put in how much in all, and on this level
        self.played, self.last, self.bonus = defaultdict(int), {}, defaultdict(float)      # on how many days somebody played, and the last of them; bonus tickets they got at x00
        # what everybody has seen so far (rule 4), with starting guesses for levels 11 to 20
        self.wins = deque([(1.0, .15)] * 10, 10)        # the last ten levels: ETH won by a ticket that was there from the start, and what it won in tickets and passes, next to its price
        self.full_of = deque([1.0] * 10, 10)            # and what all their tickets cost, next to the target
        self.targets = deque([x['target'] for x in R.first_ten(0)[1][1:]], 11); self.lengths = deque([9.0] * 20, 40)      # levels 11 to 50 take about 9 days each in test games, not the 5 days of levels 1 to 10
        self.to_come = [.0] + [.25] * 99                 # tickets still to come before a level opens that's d levels away, next to its target
        self.came = deque([.45] * 10, 10); self.during = .45                               # tickets that come while a level is on sale, next to its target
        self.by_day = [.3, .1, .05] + [.02] * 5 + [0.0] * 37; self.today = [0.0] * 45       # tickets smart money buys on each day of a level, next to its target
        self.long = self.before = 0.0; self.flow = [40.0] * 30        # what everybody but the gamblers puts into luckboxes and passes: in all, until yesterday, and on each of the last 30 days
        self.flips = defaultdict(float, {'smart money': 50.0, 'gamblers': 5.0}); self.coin = .25; self.coin_in = self.coin_out = 0.0      # FLIP everybody earned lately, by what it buys in ETH; what it really brings next to that
        self.book = {}; self.said = {}; self.up, self.down, self.right = [5.0] * 100, [5.0] * 100, [1.0] * 100; self.streaks = self.owed = 0.0; self.many = self.makes = self.real = 1.0; self.rate = ASK; self.hoped = self.quick_in = 0.0; self.won = [3.0, 3.0]; self.crew = []; self.busy = deque(maxlen=10); self.first = R.first_ten(0)[1]; d = -sum(x['days'] for x in self.first)
        for x in self.first:
            n = x['smart'] / EACH - sum(n for _, n in self.crew); self.busy.append(x['smart'] / EACH); d += x['days']
            if n > 0: self.crew.append([d - x['days'], n])
        self.early, self.at_draw, self.drawn = .03, .5, None; self.checks = deque([(.65, .65)] * 10, 10); self.trust = 1.0; self.guess = None; self.open_level()

    # ---- moves, for everybody. Use p.buy(...), not p.g.buy(...): these also count FLIP
    def _paid(self, who, eth, flip): self.spent[who] += eth; self.bought[who] += eth; self.flips[who] += flip; self.coin_in += flip; self.played[who] += self.last.get(who) != self.t; self.last[who] = self.t
    def has_pass(self, who, wallets=1): L = self.g.sale(); return sum(n for l, n in self.owns[who].items() if L < l + 100) >= wallets      # a whale pass runs for 100 levels
    def wallets(self): return sum(n for _, n in self.crew)
    def grown(self): return sum(n * min((self.t - d) / 180, 1) for d, n in self.crew) / self.wallets()      # how far smart money's ratings have grown, on average. Everybody starts at 1.15, with a whale pass, and has 3.00 after 180 days of playing
    def top(self): return 1.05 + (TOP - 1.05) * self.grown()        # what its luckboxes give
    def rating(self, who, wallets=1):
        """Degen Rating. Gamblers have .30. Smart players start at 1.15 and get to 3.00 in 180 days, so this is their average. Another name starts at 0, or at 1.15 with a whale pass per wallet, and gets to 3.00 once it has played on 180 days."""
        if who == 'gamblers': return .3
        if who == 'smart money': return 1.15 + 1.85 * self.grown()
        first = 1.15 if self.has_pass(who, wallets) else 0.0; return first + (3 - first) * min(self.played[who] / 180, 1)
    def refer(self, who, wallets=1):
        """The FLIP that 1 ETH of luckboxes brings whoever referred you, by what it cost: 20%, and less for a rating above 1.00, down to 5% from 2.55 on. A quarter goes to the two people above, so with a chain of your own wallets you get all of it. Smart money does that too, and gets the 20% of the gamblers."""
        return .20 * (1 - .75 * min(max(self.rating(who, wallets) - 1, 0) / 1.55, 1))
    def more(self, who, eth, wallets=1):
        """Bonus tickets at x00, for each ticket: about 90% at a rating of 3.00, at most 20 ETH of them per wallet."""
        L = self.g.sale()
        if L % 100 or eth <= 0: return 0.0
        m = eth * R.century_bonus(round(100 * self.rating(who, wallets))); w = self.wallets() if who == 'smart money' else wallets
        return (m if who == 'gamblers' else min(m, max(20 * w - self.bonus[who, L], 0))) / eth      # gamblers are many small wallets
    def buy(self, who, eth, wallets=1):
        """Tickets for the level on sale. They bring back 15% in FLIP, and 15% more because you refer yourself. (Gamblers get 10%, and smart money 20% for referring them.)"""
        m = self.more(who, eth, wallets); self.bonus[who, self.g.sale()] += m * eth; self.g.buy(who, eth, m); self._paid(who, eth, eth * (.10 if who == 'gamblers' else .30))
        if who == 'gamblers': self.flips['smart money'] += .20 * eth; self.coin_in += .20 * eth
    def returns(self, who, eth, wallets=1):
        """What luckboxes give for 1 ETH, with everything at its price. The extra counts in full for a wallet's first 10 ETH per level, then less and less, and not at all after 40.
        Smart players start at 1.05 and get to 1.35 in 180 days, gamblers get .95. Another name starts at .90, or at 1.05 while it has a whale pass per wallet, and gets to 1.35 once it has played on 180 days."""
        if who == 'smart money': return self.top()             # there's always enough of it to stay under 10 ETH each
        if who == 'gamblers': return .95
        had = self.boxed[who, self.g.sale()] / wallets; x = eth / wallets; first = 1.05 if self.has_pass(who, wallets) else .90
        full = lambda y: y if y <= 10 else 10 + (y - 10) - (y - 10) ** 2 / 40 if y <= 20 else 17.5 + (y - 20) / 2 - (y - 20) ** 2 / 80 if y <= 40 else 22.5
        top = first + (TOP - first) * min(self.played[who] / 180, 1); return top if top < 1 else 1 + (top - 1) * (full(had + x) - full(had)) / max(x, 1e-9)
    def box(self, who, eth, wallets=1):
        """Luckboxes, spread over this many wallets."""
        ret = self.returns(who, eth, wallets); self.boxed[who, self.g.sale()] += eth
        self.g.box(who, eth, ret); self._paid(who, eth, eth * (ret * COIN + (who != 'gamblers') * self.refer(who, wallets))); self.long += eth * (who != 'gamblers')
        if who == 'gamblers': self.flips['smart money'] += .20 * eth; self.coin_in += .20 * eth
    def passes(self, who, n, single=False):
        """Whale passes, 4 ETH each. Every five bring a sixth. Half a ticket on each of the next 100 levels per pass. They pay 20% to whoever referred you, and half of that when you buy five or more at once."""
        L = self.g._open_level(); self.g.whale(who, n, 1.0); self.owns[who][L] = self.owns[who].get(L, 0) + n
        self._paid(who, 4.0 * n, 4.0 * n * (.1 * COIN + (.2 if single or n < 5 else .1))); self.long += 4.0 * n * (who != 'gamblers')

    # ---- rule 4: what they expect
    def look(self):
        """For each of the next 100 levels: how big it'll be, when it comes, and the tickets there are for it already."""
        g, L = self.g, self.g.sale(); h = list(self.targets); grow = statistics.median(math.log(b / a) for a, b in zip(h, h[1:])); days = sum(self.lengths) / len(self.lengths)
        self.base = sum(f * eth / (1 - min(more, .5)) for (eth, more), f in zip(self.wins, self.full_of)) / len(self.wins)      # what all tickets of a level win together, next to its target: ETH, and tickets that win ETH again
        self.days = [i * days for i in range(100)]; self.size = [h[-1] * math.exp(grow * FADE * (1 - math.exp(-i / FADE))) for i in range(100)]; self.held = [g.tickets(L + i) * price(L + i) for i in range(100)]
    def win(self, i, more=0.0, early=True): return self.right[i] * self.guess_win(i, more, early)      # corrected by how right they were so far, for levels this far away
    def guess_win(self, i, more=0.0, early=True):
        """What a ticket for i levels from now wins, next to its price, once `more` ETH of tickets for that level come on top."""
        T = self.size[i]; w = self.base * T / max(self.held[i] + more + (self.to_come[i] + self.during) * T, .2 * T)
        return w + (self.early * T / max(self.at_draw * (self.held[i] + self.to_come[i] * T) + more, .03 * T) if i and early else 0)      # a ticket that's there before its level opens also shares the early bird
    def now(self, i, ask): return 1 / (1 + ask * self.days[i] / 365)      # money that comes later is marked down by the APR they ask
    def box_makes(self, ask, x=0.0, ret=None): ret = ret or self.top(); return ret * (TICKETS * sum(s * self.win(i, ret * TICKETS * s * x) * self.now(i, ask) for i, s in enumerate(SPREAD)) + CASH + COIN * self.coin) + self.refer('smart money') * self.coin
    def pass_makes(self, ask, x=0.0): L = self.g.sale(); return (3 * sum(price(L + i) * self.win(i, x / 20 * 3 * price(L + i)) * self.now(i, ask) for i in range(100)) + 2 * self.box_makes(ask, 0, 1.0) + 2 * self.coin) / 20      # five and a free one, for 20 ETH
    def play_on(self, x, fills=False):
        """Plays this level on with average luck and the usual buying. Returns how it ends, and what x ETH of tickets bought now get back for each ETH. fills: somebody fills it on the last day if it's short."""
        g = self.g; h = g.clone(True); L = h.sale(); fun = self.fun(); T = self.targets[-1]; n = 0; m = self.more('smart money', x); h.buy('me', x, m); h.cash['me'] = 0.0; flip = min(FLIP * T, sum(self.flips.values()))
        while True:
            if fills and h.last_day(): h.add(next=max(h.target() - h.next, 0) + .001)
            if flip and h.jackpot is None and (h.full or h.N > h.target_wei()): h.flip_tickets('all', flip / price(L)); flip = 0      # rule 6
            r = h.next_day(); n += 1
            if r in ('dead', 'level done'): break
            if n < 45 and h.jackpot is None: h.buy('all', (1 - BOXES) * fun); h.buy('all', self.by_day[min(g.day + n, 44)] * T * (not h.full), m); h.box('all', BOXES * fun + .6 * self.usual, 1.1); h.add(next=.02 * self.usual, future=.38 * self.usual)
        self.eth = h.cash['me'] / x
        return r, (h.cash['me'] * (1 if r == 'dead' else self.trust) + (0 if r == 'dead' else .8 * (h.tix[L + 1].get('me', 0.0) * price(L + 1) * self.win(1, early=False) + h.later * self.win(3)))) / x
    def if_it_dies(self, x):
        """What tickets get back for each ETH if only gamblers keep buying and the level falls short: the last pot is raffled among its tickets."""
        h = self.g.clone(True); h.record = {**h.record, h.level: h.record[h.level] * 9}; h.buy('me', x, self.more('smart money', x)); h.cash['me'] = 0.0      # nine times the target, so it always falls short
        while not h.dead and h.jackpot is None and h.next_day() != 'level done':
            if not h.dead: h.buy('all', (1 - BOXES) * self.fun()); h.box('all', BOXES * self.fun(), .95)
        return h.cash['me'] / x if h.dead else None
    def ticket_makes(self, x, risk):
        """What x ETH of tickets get back for each ETH, over both ways the level can end (rule 4)."""
        r, e = self.play_on(x); d = e if r == 'dead' else self.if_it_dies(x) if risk else None
        if r == 'dead': e = self.play_on(x, True)[1]
        self.lives, self.ends = (e, 0.0) if d is None else (e * (1 - risk), d * risk); self.filled = e; return self.lives + self.ends
    def chance(self, x=0.0):
        """The chance that this level dies, in smart money's eyes, once it has bought x ETH of tickets."""
        g = self.g
        if g.full or g.jackpot is not None: return 0.0
        h = g.clone(True); jump = DOUBLED * max(math.log2(g.target() / self.targets[-2]), 0)
        if x: h.buy('me', x)
        while not h.dead and h.N <= h.target_wei() and h.next_day() not in ('dead', 'level done', 'full'):
            h.buy('all', (1 - BOXES) * self.fun()); h.box('all', BOXES * self.fun(), .95)
        return max(1 - (2 + self.saved) / (4 + self.saved) if h.dead else 0.0, jump)
    def quote(self, ask=ASK):
        """What 1 ETH makes for a smart player right now. They buy luckboxes and passes above 1 (later money is marked down for the APR already) and tickets above 1.05."""
        self.look(); g = self.g; risk = self.chance(); return dict(ticket=round(self.ticket_makes(max(.002 * g.target(), .05), risk) + .3 * self.coin * (1 - risk), 3) if g.jackpot is None and not g.full else None, luckbox=round(self.box_makes(ask), 3), whale_pass=round(self.pass_makes(ask), 3), flip=round(self.coin, 3), chance_it_dies=round(risk, 3))
    def worth(self, who):
        """ETH out minus ETH in so far, and what their tickets for this and later levels and their FLIP should still bring (not marked down for time)."""
        g = self.g; self.look(); L = g.sale(); later = 0.0 if g.dead else sum(g.tix[L + i].get(who, 0.0) * price(L + i) * min(self.win(i), 3) for i in range(100)) + self.flips.get(who, 0) * self.coin
        return dict(eth=round(g.cash[who], 2), later=round(later, 2), put_in=round(self.spent[who], 2))
    def fork(self, seed=None):
        """A copy to try things on, with other luck from here on."""
        g = self.g; self.g = None; q = copy.deepcopy(self); self.g = g; q.g = g.clone(); q.r = random.Random(seed); q.g.rng = random.Random(q.r.random()); return q

    # ---- everybody else plays
    def day(self):
        """Everybody else plays, then the day ends. Returns 'drip', 'full', 'jackpot', 'level done' or 'dead'."""
        g = self.g; L = g.sale(); f = self.luck() * self.draws() * self.many
        self.gamble(f); self.streaks += self.streak()
        if g.last_day(): self.rescue()
        else: self.invest(); self.quick()
        self.join()
        if L not in self.said: self.look(); self.said[L] = self.t, [self.guess_win(i) * self.now(i, self.rate) for i in range(100)]      # what they expect after the first day's buying
        self.flow.append(self.long - self.before); self.before = self.long      # also what you and your copiers did before this
        if (g.full or g.N > g.target_wei()) and not self.flip_used: self.use_flip()
        all_ = sum(self.flips.values()); g.flip_prizes = {w: x / all_ for w, x in self.flips.items() if x > 0}; before = g.tickets(L); done = len(g.log); held = g.tickets(L + 1)
        end = g.next_day(); self.t += 1; self.settle(L)
        if len(g.log) > done: self.drawn = held          # the tickets for the next level that share the early bird
        if len(g.log) > done: self.coin_out += .7 * g.log[-1]['baf'] + .8 * g.log[-1]['decimator']
        if end in ('level done', 'dead') or g.level >= L: self.close_level(L, before)
        return end
    def can_bet(self): return True
    def enough(self): return 1.05                       # what a quick bet has to make
    def draws(self): return max(CENTURY * self.targets[-1], self.targets[-2]) if self.g.sale() % 100 == 0 else self.targets[-2]      # what gamblers' 2% a day is of
    def fun(self): return DAILY * self.many * self.draws()          # what smart money expects gamblers to spend a day
    def luck(self):                                     # what share of it gamblers spend today: 2% on average, give or take half
        x = min(max(self.r.gauss(DAILY, .006), LOW, DAILY - DRIFT - self.ahead), HIGH, DAILY + DRIFT - self.ahead); self.ahead += x - DAILY; return x
    def quick(self):                                    # rules 2 and 3, tickets: until the next ones don't make 5%
        g = self.g; T = g.target(); x = .08 * T
        if g.full or g.jackpot is not None: return
        while x > max(.0005 * T, .05) and g.N <= g.target_wei() and self.can_bet():
            risk = self.chance(x)
            says = self.ticket_makes(x, risk); self.makes = self.lives * self.real + self.ends + .3 * self.coin * (1 - risk)
            had = self.spent['smart money']
            if self.makes >= self.enough(): self.buy('smart money', x)
            got = self.spent['smart money'] - had; self.hoped += self.filled * got; self.today[min(g.day, 44)] += got / T
            if got < x / 2: x /= 2
        if g.day == 0 and g.N <= g.target_wei(): m = self.more('smart money', .05); self.guess = self.eth / (1 + m) if self.play_on(.05)[0] != 'dead' else None      # without the bonus tickets at x00, like the ticket it's compared with
    def rescue(self):                                   # rule 5: one luckbox order for all that's missing. On the last day all of it counts for the level, with 25% extra tickets
        g = self.g; self.look(); L = g.sale(); miss = max((g.target_wei() - g.N) // 10**15, 0) / 1000     # luckboxes come in steps of 0.001 ETH
        if miss <= 0: return
        top = self.top_for(miss)
        h = g.clone(True); h.box('me', miss, top); h.buy('me', .02); h.cash['me'] = 0.0
        while h.next_day() not in ('dead', 'level done'): pass
        now = h.cash['me'] / .02                        # what a ticket for this level brings once it's saved. The luckboxes bring some of those too
        makes = (h.cash['me'] + miss * top * TICKETS * 1.25 * SPREAD[0] * now) / (miss + .02) + self.refer('smart money') * self.coin + top * (TICKETS * 1.25 * sum(s * self.win(i, top * TICKETS * 1.25 * s * miss) * self.now(i, self.rate) for i, s in enumerate(SPREAD) if i) + CASH + COIN * self.coin)
        later = sum(sum(x for w, x in g.tix[L + i].items() if w not in ('me', 'protocol')) * price(L + i) * self.win(i) * self.now(i, self.rate) for i in range(1, 100))      # everybody's, also your copiers'. Yours don't count: you might not help
        flip = sum(x for w, x in self.flips.items() if w != 'me') * self.coin      # and everybody's FLIP, by what it wins back in ETH. It's worth nothing either once the game ends
        why = 'good bet' if makes >= self.enough() else 'to save later tickets' if later + flip >= SAVE * miss * (1 - makes) else None
        self.last_day = dict(missing=round(miss, 2), makes=round(makes, 2), later_tickets=round(later, 1), their_flip=round(flip, 1), saved=why)
        self.makes = makes
        if why: self.save_with(miss); self.buy('smart money', .02); self.saved += 1
        else: self.last_hour(miss)
    def last_hour(self, miss):                          # rule 5, still short an hour before the end: tickets, as a bet on the ending. At most until the level is full
        g = self.g; risk = max(self.chance(), LAST); gap = lambda: (g.target_wei() - g.N + 1) / ETH; self.last_day['ending'] = None
        while gap() > 0:
            makes = self.ticket_makes(min(.01, gap() / 2), risk) + .3 * self.coin * (1 - risk); self.last_day['ending'] = self.last_day['ending'] or round(makes, 2)     # what the first ticket makes
            self.makes = makes
            if makes < self.enough(): return
            self.buy('smart money', miss / 9 + .01)
        self.last_day['saved'] = 'bet on the ending'; self.saved += 1
    def use_flip(self):                                 # rule 6
        g = self.g; L = g.sale(); eth = min(FLIP * g.target(), sum(self.flips.values())); all_ = sum(self.flips.values()) or 1; self.flip_used = True
        if g.jackpot is not None and L % 100 == 0: return
        for w, x in list(self.flips.items()): g.flip_tickets(w, eth * x / all_ / price(L)); self.flips[w] = max(self.flips[w] - eth * x / all_, 0.0)
        self.coin_out += eth * .8 * sum(e + .8 * m for e, m in self.wins) / len(self.wins)      # they miss the daily draws, about a fifth of what a ticket wins
    def open_level(self):
        g = self.g; L = g.sale(); T = g.target(); self.day1_more = self.more('smart money', .05); self.targets.append(T); self.opened = self.t; self.bought.clear(); self.at_start = g.tickets(L); self.book[L] = [g.tickets(L + i) * price(L + i) for i in range(100)]
        self.usual = sum(self.flow[-30:]) / 30; self.today = [0.0] * 45; self.flip_used = False; self.last_day = None; g.tix[L]['probe'] = .001; g.cash['probe'] = 0.0; w = 'early%d' % ((L + 1) % 2); g.tix[L + 1][w] = .001; g.cash[w] = 0.0; self.was_drawn = self.drawn and self.drawn * price(L) / T; self.drawn = None
        if self.was_drawn: self.at_draw += .15 * (min(self.was_drawn * T / (self.at_start * price(L)), 1) - self.at_draw)      # a thousandth of a ticket, to see what it wins
        seen = [d for d in range(1, 100) if L - d in self.book]
        for d in seen: self.to_come[d] += .15 * (max(self.at_start * price(L) - self.book[L - d][d], 0) / T - self.to_come[d])
        for d in range(max(seen, default=99) + 1, 100): self.to_come[d] = max(self.to_come[d], self.to_come[max(seen)])
        self.to_come[0] = 0.0; self.book.pop(L - 101, None)
    def close_level(self, L, tickets):                  # what everybody learns from this level
        g = self.g; cost = .001 * price(L); T = self.targets[-1]; days = self.t - self.opened; self.tickets_won(L); self.leave(self.bought['smart money'] - self.streaks); self.streaks = 0.0
        eth = g.cash['probe'] / cost; self.checks.append((self.guess, eth)) if self.guess and not g.dead else None; self.guess = None; self.trust = sum(e for _, e in self.checks) / sum(q for q, _ in self.checks); more = sum(g.tix[L + i].get('probe', 0.0) * price(L + i) * self.now(i, self.rate) for i in range(1, 100)) / cost
        w = 'early%d' % (L % 2); v = eth / (1 - min(more, .5)); self.saw = v, v
        if g.cash.get(w) is not None and self.was_drawn:
            eth2 = g.cash[w] / cost; more2 = sum(g.tix[L + i].get(w, 0.0) * price(L + i) * self.now(i, self.rate) for i in range(1, 100)) / cost; self.saw = (eth2 + more2 * v, v)
            self.early += .15 * (max(eth2 - eth + (more2 - more) * v, 0) * self.was_drawn - self.early)      # what the early bird brings its tickets in all, next to the target
        for d in g.tix.values(): d.pop('probe', None); d.pop(w, None)
        self.rows.append(dict(level=L, target=round(T, 1), days=days, next=round(g.next, 1), future=round(g.future, 1), gamblers=round(self.bought['gamblers'], 1), smart_money=round(self.bought['smart money'], 1), others=round(sum(v for w, v in self.bought.items() if w not in ('gamblers', 'smart money')), 1), day1_ticket=round((eth + .8 * more) * (1 + self.day1_more), 2), last_day=self.last_day))
        if g.dead: return
        for d in range(min(g.log[-1]['days'] + 1, 45)): self.by_day[d] += .15 * (self.today[d] - self.by_day[d])
        self.wins.append((eth, more)); self.full_of.append(tickets * price(L) / T); self.came.append(max(tickets - self.at_start, 0) * price(L) / T); self.during = statistics.median(self.came); self.lengths.append(days)
        self.coin += .15 * (min(self.coin_out / max(self.coin_in, 1e-9), 1) - self.coin); self.coin_out *= .8; self.coin_in *= .8
        for w in self.flips: self.flips[w] *= .8        # FLIP counts for the BAF and the Decimator for about five levels
        self.learn(L); self.open_level()
    def tickets_won(self, L):                           # what smart money's tickets for this level really won, next to what it had hoped for. A millionth of them goes by another name, to see it
        g = self.g; self.paid_back = None; x, h = self.quick_in, self.hoped; self.quick_in = self.hoped = 0.0; self.look()
        if x > 0: eth = (g.cash['slice'] + sum(g.tix[L + i].get('slice', 0.0) * price(L + i) * self.win(i) * self.now(i, self.rate) for i in range(1, 100))) / 1e-6 / x; self.paid_back = eth + .3 * self.coin
        if x > 0 and h > 0: self.won = [.85 * self.won[0] + eth, .85 * self.won[1] + h / x]; self.real = self.won[0] / self.won[1]
        g.cash['slice'] = 0.0
        for d in g.tix.values(): d.pop('slice', None)
    def learn(self, L):                                 # what this level's tickets really won, next to what they had expected 1 to 99 levels before. Recent levels count more
        seen = [d for d in range(100) if L - d in self.said]
        for d in seen: t, x = self.said[L - d]; self.up[d] = .85 * self.up[d] + self.saw[d == 0] / (1 + self.rate * (self.t - t) / 365); self.down[d] = .85 * self.down[d] + x[d]
        self.right = [u / w for u, w in zip(self.up, self.down)]; far = max(seen, default=0); some = self.right[max(far - 9, 0):far + 1]
        for d in range(far + 1, 100): self.right[d] = sum(some) / len(some)      # they haven't seen levels this far away yet, so they count on the same mistake as for the farthest ones they have
        self.said.pop(L - 99, None)
