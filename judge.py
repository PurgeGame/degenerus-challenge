"""Did the game really die, or did the script miss a good bet? The forecast in rules.py only looks at the last ten levels, so it can be fooled. This doesn't use it: it plays on and counts what everybody really won.

    from judge import replay
    while not g.dead and ...:
        # your moves
        if g.last_day(): print(replay(p))       # after your moves on the last day, before p.day()
        p.day()

It plays that last day again 20 times with other luck, without any more help from you. A kill doesn't count if one of these is true on average:
  1. Saving the level was a good bet. Somebody buys luckboxes for all that's missing, like in rule 5, and every later level that's short on its last day too. All of that together makes 1.05 at 100% APR.
  2. It was worth it to save what they have (number 6). What everybody else's tickets for later levels really win, plus their FLIP, is ten times what saving loses.
  3. Betting on the ending would have filled the level. Somebody buys tickets for all that's missing in the last hour and counts on a chance of at least 50% that it still dies. That makes 1.05.
It plays until the level's own tickets and the next 100 levels are over. What's still open then counts as nothing, which is good for you."""
import multiprocessing, os
from rules import LAST, SAVE, ETH
WORKERS = 8                                             # how many futures it plays at the same time, at most
TINY = 1e-6                                             # a millionth of the tickets goes by another name, to see what they win
def _others(d): return sum(x for w, x in d.items() if w not in ('me', 'protocol') and not w.startswith('judge'))
def _play(p, seed, how):
    """One more future. how: 'save' with luckboxes, 'fill' with tickets, or 'die' (nearly all of those tickets, but the level still falls short)."""
    q = p.fork(seed); g = q.g; L = g.sale(); t0 = q.t; o = dict(cost=0.0, won=0.0, held=0.0, flip=0.0, missing=0.0, own=False, saves=0); mark = lambda: 1 / (1 + (q.t - t0) / 365)
    for d in g.tix.values():
        for w in ('judge', 'judge held'): d.pop(w, None)
    def buy(do):                                        # whatever smart money buys here, and a millionth of what it gets for it
        had = {l: d.get('smart money', 0.0) for l, d in g.tix.items()}; c, f = g.cash['smart money'], q.flips['smart money']; do(); m = mark()
        back = g.cash['smart money'] - c
        for l in range(g.sale(), g.sale() + 101): n = g.tix[l]['smart money'] - had.get(l, 0.0); g.tix[l]['judge'] += TINY * n
        return -back * m, (q.flips['smart money'] - f) * q.coin * m
    def rescue():
        miss = max((g.target_wei() - g.N) // 10**15, 0) / 1000; first = g.sale() == L
        if g.N > g.target_wei(): o['own'] = o['own'] or first; return
        if first:
            for i in range(1, 101): g.tix[L + i]['judge held'] = TINY * _others(g.tix[L + i])
            o['flip'] = sum(x for w, x in q.flips.items() if w != 'me') * q.coin; o['missing'] = miss
        if first and how != 'save':
            gap = (g.target_wei() - g.N + 1) / ETH / .9; c, f = buy(lambda: q.buy('smart money', gap * (.98 if how == 'die' else 1.001) + (.001 if how == 'fill' else 0)))
        else:
            o['saves'] += 1; c, f = buy(lambda: (q.save_with(miss) if miss else None, q.buy('smart money', .02)))
        if first or how == 'save': o['cost'] += c; o['won'] += f * (how != 'die')
    if how == 'die': q.join = lambda: None              # or a newcomer's whale pass could fill it after all
    q.rescue = rescue; g.cash['judge'] = g.cash['judge held'] = 0.0; was = {'judge': 0.0, 'judge held': 0.0}
    while not g.dead and g.sale() <= L + 100:
        q.day()
        for w, k in (('judge', 'won'), ('judge held', 'held')): x = g.cash[w]; o[k] += (x - was[w]) / TINY * mark(); was[w] = x
        if how == 'die' or o['own']: break
    return o
def _job(a): return _play(_p, *a)
def _many(p, jobs):                                     # on all your processors if it can, or one after the other
    global _p; _p = p
    try: pool = multiprocessing.get_context('fork').Pool(min(len(jobs), os.cpu_count() or 1, WORKERS))
    except (ValueError, OSError): return [_job(a) for a in jobs]
    with pool: return pool.map(_job, jobs, 1)
def replay(p, n=20, seed='judge'):
    """p: the game on a level's last day, before p.day(). Returns the numbers, and if the kill counts."""
    assert p.g.last_day() and not p.g.dead, "only on a level's last day, before p.day()"
    R = _many(p, [('%s-%s-%d' % (seed, how, k), how) for how in ('save', 'fill', 'die') for k in range(n)]); R = dict(save=R[:n], fill=R[n:2 * n], die=R[2 * n:]); S = [o for o in R['save'] if not o['own']]
    if not S: return dict(counts=False, why='gamblers fill it on their own')
    mean = lambda O, k: sum(o[k] for o in O) / max(len(O), 1); part = lambda O: mean(O, 'won') / max(mean(O, 'cost'), 1e-9)
    cost, won = mean(S, 'cost'), mean(S, 'won'); save = won / cost; loss = max(cost - won, 0); have = mean(S, 'held') + mean(S, 'flip')
    f, d = ([o for o in R[h] if not o['own']] for h in ('fill', 'die')); risk = max(p.chance(), LAST); end = risk * part(d) + (1 - risk) * part(f)
    why = 'saving it was a good bet' if save >= 1.05 else 'their later tickets and FLIP were worth ten times the loss' if have >= SAVE * loss else 'betting on the ending would have filled it' if end >= 1.05 else None
    return dict(counts=why is None, why=why, missing=round(mean(S, 'missing'), 2), saving_makes=round(save, 3), saving_loses=round(loss, 2), later_tickets_and_flip=round(have, 2), last_hour_makes=round(end, 3), levels_saved=round(mean(S, 'saves'), 1), filled_on_its_own=n - len(S), futures=n)
