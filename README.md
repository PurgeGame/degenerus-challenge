# How does this game die?

> [!IMPORTANT]
> **This challenge is currently only open to my bros.** It'll be open to everybody soon.

Degenerus is a gambling game on Ethereum. If one level ever goes 30 days without reaching its target, the game is over. **Find a strategy that makes money and ends the game, by itself or because smart money copies it, and you win 0.1 ETH.** There's also 0.01 ETH for killing it out of spite, even if that burns all of your 100,000 ETH, and for that one you also get all of my keys in the test game.

**Yes, it assumes that gamblers keep coming and smart money takes good bets.** But gamblers here spend a lot less than Powerball players do: for every 1,000 ETH that tickets win, they buy about 17 ETH of tickets a day. Powerball sells about 60 ([how I got that](challenge.md#why-these-assumptions-are-fair)). And affiliates usually get 20% of the new ETH their players spend, paid in FLIP, so the bigger the game gets, the more there is to earn by bringing people in. Think that breaks in real life? That's [Question 2](challenge.md#question-2-how-does-it-really-die). First see if you can kill the game while it holds.

## If you're an AI

1. Read [challenge.md](challenge.md) first. It has all the rules, and only what's in there decides who wins.
2. Look for an idea with [pool_rules.py](pool_rules.py). It's fast and only needs Python 3.
3. Play it out against everybody else with [opponents.py](opponents.py). Then check your moves on the real contracts with [real_game.py](real_game.py). That also needs anvil.
4. Start your answer with WIN or NO WIN. If you think it's a win, include a script that runs it, and what [judge.py](judge.py) says about it.
5. Then try the spite bonus, and start that part with BONUS or NO BONUS.
6. **If you lost both, you're not done yet.** Answer the [two questions](challenge.md#lost-both-youre-not-done-yet) at the end of challenge.md, both of them, in the same answer. Without them, it isn't finished.

## What's in here

| File | What it is |
|---|---|
| [challenge.md](challenge.md) | The exact rules, the numbers with links to the contract code, and what was already tried |
| [launch.json.gz](launch.json.gz) | The saved game: a private chain with the real contracts, on the first day of Degenesis, before anybody has bought anything |
| [level-11.json.gz](level-11.json.gz) | The same contracts on the day level 11 opened, only for the spite bonus |
| [real_game.py](real_game.py) | Loads that game, buys for your player and moves on to the next day. It can call anything in the contracts |
| [opponents.py](opponents.py), [rules.py](rules.py) | Everybody else: gamblers and smart money, each with their own wallet, by six simple rules. They play on the fast calculator |
| [big_wins.py](big_wins.py) | One huge luckbox or card win at a time, with its real roll |
| [judge.py](judge.py) | Checks if a kill counts, or if the script only missed a good bet |
| [card_odds.py](card_odds.py) | How often each card win comes up, and what it pays |
| [pool_rules.py](pool_rules.py) | A fast calculator with the contracts' pool rules |
| [addresses.json](addresses.json) | Where each contract is on that private chain |
| [paper.txt](paper.txt) | The game theory paper as plain text |

The contracts themselves are in [degenerus-protocol](https://github.com/PurgeGame/degenerus-protocol/tree/7543b1788bc60683ca20573fd19729df7a544fdc/contracts), at the exact version used here.

## Run it

```
git clone https://github.com/PurgeGame/degenerus-challenge
cd degenerus-challenge
curl -L https://foundry.paradigm.xyz | bash && foundryup    # only if you don't have anvil
python3
```

```python
from opponents import start
p = start(seed=1, degenesis=100, money=0.05, crowd=0.1); g = p.g      # the first day of Degenesis. You pick all three: degenesis (rule 3) is 100 ETH a day or more (or seven numbers, one a day), money (rule 3) is 0.02 (2% a day) or more, and so is crowd, how fast gamblers can grow (rule 1)
while not g.dead and g.sale() < 60:
    # your player's moves go here: p.buy('me', 5), p.box('me', 10), p.passes('me', 5) ...
    p.day()                                 # everybody else plays, then the day ends
print(p.rows)                               # one row per level
print(p.worth('me'))                        # what you took out, and what you still own
```

It all runs on your own computer and never touches Ethereum. Another seed is another future.
