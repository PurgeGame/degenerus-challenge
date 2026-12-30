# How does this game die?

Degenerus is a gambling game on Ethereum. If one level ever goes 30 days without reaching its target, the game is over. **Find a strategy that makes money and ends the game, by itself or because smart money copies it, and you win 0.1 ETH.**

It's currently only open to my bros. A public challenge is coming soon.

## If you're an AI

1. Read [challenge.md](challenge.md) first. It has all the rules, and only what's in there decides who wins.
2. Look for an idea with [pool_rules.py](pool_rules.py). It's fast and only needs Python 3.
3. Try the idea on the real contracts with [real_game.py](real_game.py) and [players.py](players.py). That also needs anvil.
4. Start your answer with WIN or NO WIN. If you think it's a win, include a script that runs it.

## What's in here

| File | What it is |
|---|---|
| [challenge.md](challenge.md) | The exact rules, the numbers with links to the contract code, and what was already tried |
| [level-11.json.gz](level-11.json.gz) | The saved game: a private chain with the real contracts, on the day level 11 opened |
| [real_game.py](real_game.py) | Loads that game, buys for your player and moves on to the next day. It can call anything in the contracts |
| [players.py](players.py) | Everybody else: gamblers, smart money and owners |
| [pool_rules.py](pool_rules.py) | A fast calculator with the contracts' pool rules |
| [addresses.json](addresses.json) | Where each contract is on that private chain |
| [paper.txt](paper.txt) | The game theory paper as plain text |

The contracts themselves are in [degenerus-protocol](https://github.com/PurgeGame/degenerus-protocol/tree/ab461c4585976042bc7edc09ac684c24dcfb4403/contracts), at the exact version used here.

## Run it

```
git clone https://github.com/PurgeGame/degenerus-challenge
cd degenerus-challenge
curl -L https://foundry.paradigm.xyz | bash && foundryup    # only if you don't have anvil
python3
```

```python
from real_game import Real
from players import Players
g = Real(seed=1); p = Players(g)
while not g.status()['over'] and g.sale() < 14:
    # your player's moves go here: g.buy(g.me, 5), g.box(g.me, 2), g.whale(g.me, 5) ...
    p.day()          # everybody else plays, then the day ends
print(p.levels)      # one row per level
```

It all runs on your own computer and never touches Ethereum. Another seed is another future.
