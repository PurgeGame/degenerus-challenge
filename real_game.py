"""Degenerus on its real contracts, on a private chain on this computer. Nothing here touches Ethereum.
Needs Python 3 and anvil (part of Foundry, https://getfoundry.sh). Nothing else to install.

    from real_game import Real
    g = Real()                        # loads the saved game: the first day of Degenesis, nobody has bought anything. Real(11): level 11 of a normal game has just opened (only for the spite bonus)
    print(g.status())
    g.buy(g.me, 5)                    # 5 ETH of tickets for your player
    g.box(g.me, 2)                    # a luckbox of 2 ETH
    g.whale(g.me, 5)                  # five whale passes (a sixth comes free)
    g.degenesis(g.me, g.credit(g.me)) # during Degenesis: boxes for all the credit you have, a quarter of what you've spent
    g.next_day()                      # the day's random number, jackpots, everything the contracts do
    w = g.wallet(1000)                # another wallet for your player, with 1,000 ETH
    s = g.snapshot(); g.revert(s)     # try something, then go back

Random numbers come from the seed, like Chainlink would send them: Real(seed='abc') is another future from the same start.
g.send(who, 'signature(uint256,...)', args, eth) calls anything else in the contracts."""
import atexit, gzip, hashlib, http.client, json, os, shutil, signal, socket, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); ETH = 10**18
SEL = {"E()":"0x92bbf6e8","purchaseOrderFor(uint32,uint256,uint256,bytes32,uint8,bool)":"0x0049ad2f","purchaseWhalePass(uint32,uint256,bytes32)":"0x9e2dbae4","purchaseLazyPass(uint32,bytes32)":"0x0811f604","purchaseDegenesisBox(uint32,uint256)":"0x28c6ca52","redeemFlip(uint32,uint256)":"0x377a4803","claimWinnings(uint32,uint256)":"0x3046f499","betDegenerette(uint32,uint8,uint128,uint8,uint8)":"0x16c6bd96","mineRun(uint32)":"0x03431f36","fulfillRandomWords(uint256,uint256)":"0x90b356bd","lastRequestId()":"0xfc2a88c3","nextMinerAction()":"0x6ade4b77","currentDayView_g542950()":"0x000002ea","prizePoolTargetView()":"0xfea12770","nextPrizePoolView()":"0x849c258c","futurePrizePoolView()":"0xba5f711f","currentPrizePoolView()":"0x9a6a9109","yieldAccumulatorView()":"0x3a6eec6c","claimablePoolView()":"0xb9b1adcb","mintPrice()":"0x6817c76c","currentLvl()":"0x095e9593","jackpotPhase()":"0x9a0c6557","rngLocked()":"0x0f3b90b5","gameOverTimestamp()":"0x1133421d","livenessTriggered()":"0x72d98d96","degenesisCreditOf(address)":"0x464cbcf2","walletIdOf_g3120(address)":"0x00045daf","playerActivityScoreById(uint32)":"0xe869ad7d","afkingFundingOf(address)":"0x4bf2d128","balanceOf(address)":"0x70a08231","claimCoinflips(uint32,uint256)":"0x011cfdd7","playCoinflip(uint32,uint256)":"0x07d3289f","decimatorBurn(uint32,uint256,uint32)":"0x62eb3fdb","burn(uint256)":"0x42966c68","NoWork()":"0x5c78c46f","RngNotReady()":"0xbb3e844f","playCraps(uint32,uint32,uint16)":"0x2879e121","claimWhalePass(uint32)":"0x947219fc","claimableWinningsOf(address)":"0x282f19b8","spendDegenesis(uint32,bool,uint256,uint256,uint256)":"0x551708ad","subscribe(uint32,bool,uint8,uint256)":"0x4ee59ad5","previewClaimCoinflips(address)":"0x0e75a93e","decimatorActive()":"0x27078201","entriesOwedView(uint24,address)":"0x6a567760"}
DAY0 = 82620                                   # the daily reset, 22:57 UTC

class Reverted(Exception): pass
def keccak(b):                                 # Ethereum's hash, to call functions that aren't in the list above
    M = 2**64 - 1; rol = lambda x, n: (x << n | x >> (64 - n)) & M if n else x; A = [0] * 25; b += b'\x01' + bytes(-(len(b) + 1) % 136); b = b[:-1] + bytes([b[-1] | 128])
    for i in range(0, len(b), 136):
        for j in range(17): A[j] ^= int.from_bytes(b[i + 8 * j:i + 8 * j + 8], 'little')
        r = 1
        for _ in range(24):
            C = [A[x] ^ A[x + 5] ^ A[x + 10] ^ A[x + 15] ^ A[x + 20] for x in range(5)]; D = [C[x - 1] ^ rol(C[(x + 1) % 5], 1) for x in range(5)]; A = [A[k] ^ D[k % 5] for k in range(25)]
            x, y, c = 1, 0, A[1]
            for t in range(24): x, y = y, (2 * x + 3 * y) % 5; c, A[x + 5 * y] = A[x + 5 * y], rol(c, (t + 1) * (t + 2) // 2 % 64)
            for k in range(0, 25, 5): R = A[k:k + 5]; A[k:k + 5] = [R[x] ^ (~R[(x + 1) % 5] & M & R[(x + 2) % 5]) for x in range(5)]
            for j in range(7):
                if r & 1: A[0] ^= 1 << (2**j - 1)
                r = (r << 1) ^ (0x171 if r & 128 else 0)
    return b''.join(a.to_bytes(8, 'little') for a in A[:4])
def enc(sig, args):                            # numbers, addresses, true/false, bytes32 and lists of them and bytes (no strings or structs)
    if not sig: return '0x'                    # just send ETH
    if sig not in SEL: SEL[sig] = '0x' + keccak(sig.encode())[:4].hex()
    word = lambda a: format(int(a, 16) % 2**256 if isinstance(a, str) else int(a) % 2**256, '064x'); head = tail = ''
    for a in args:
        if isinstance(a, bytes): head += word(32 * len(args) + len(tail) // 2); tail += word(len(a)) + a.hex() + '00' * (-len(a) % 32)
        elif isinstance(a, (list, tuple)): head += word(32 * len(args) + len(tail) // 2); tail += word(len(a)) + ''.join(map(word, a))
        else: head += word(a)
    return SEL[sig] + head + tail

class Real:
    def __init__(self, level=1, state=None, seed='1', rpc=None, info=None):
        self.p = self.con = None; self.url = rpc; self.info = info or json.load(open(HERE + '/addresses.json')); self.seed = str(seed); self.n = 0
        self.tmp = None
        if rpc is None:
            self.tmp = tempfile.mkdtemp(prefix='degenerus-'); f = self.tmp + '/state.json'
            with gzip.open(state or HERE + ('/launch.json.gz' if level == 1 else '/level-11.json.gz'), 'rb') as a, open(f, 'wb') as b: shutil.copyfileobj(a, b)
            for attempt in range(8):                    # another port if this one was just taken
                s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close(); rpc = 'http://127.0.0.1:%d' % port
                self.p = subprocess.Popen(['anvil', '--host', '127.0.0.1', '--port', str(port), '--hardfork', 'osaka', '--timestamp', '86400', '--gas-limit', '30000000', '--code-size-limit', '65536', '--block-base-fee-per-gas', '0', '--disable-min-priority-fee',
                                           '--accounts', '80', '--prune-history', '--balance', '1000000', '--load-state', f, '--silent'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.url = rpc; self.con = None
                for i in range(600):
                    if self.p.poll() is not None: break
                    try: self.rpc('eth_chainId'); time.sleep(0.5); break
                    except OSError: time.sleep(0.1)
                if self.p.poll() is None: break
            else: raise SystemExit('anvil stopped: is the version new enough?')
            atexit.register(self.close)
            try: signal.signal(signal.SIGTERM, lambda *a: sys.exit(1))      # so a stopped script doesn't leave anvil running
            except ValueError: pass
        self.url = rpc; self.game = self.info['GAME']; self.vrf = self.info['VRF']
        self.ts = int(self.rpc('eth_getBlockByNumber', 'latest', False)['timestamp'], 16); self.accounts = self.rpc('eth_accounts')
        self.me = self.accounts[-1]; self.rpc('anvil_setBalance', self.me, hex(100_000 * ETH)); self.keeper = self.accounts[0]; self.done = self.view('lastRequestId()', to=self.vrf); self.spent = {}
        self.prize = self.info.get('prize', 0) if level != 1 else 0; self.owner = self.info['OWNER_GOVERNANCE']; self.rpc('anvil_impersonateAccount', self.owner)      # only for the spite bonus: owner calls the owner functions,
        self.creator = self.accounts[0]                     # and creator is the creator's own wallet, with all the vault's shares. Its test ETH isn't yours
    def close(self):
        if self.p: self.p.terminate(); self.p.wait(); self.p = None
        if self.tmp: shutil.rmtree(self.tmp, ignore_errors=True)
    __enter__ = lambda s: s
    def __exit__(self, *a): self.close()

    # ---- the chain
    def http(self, body):
        if self.con is None: self.con = http.client.HTTPConnection(self.url.split('//')[1], timeout=600)
        try: self.con.request('POST', '/', json.dumps(body).encode(), {'content-type': 'application/json'}); return json.loads(self.con.getresponse().read())
        except OSError: self.con.close(); self.con = None; raise
    def rpc(self, method, *params):
        self.n += 1; d = self.http(dict(jsonrpc='2.0', id=self.n, method=method, params=params))
        if 'error' in d: raise Reverted(json.dumps(d['error'])[:400])
        return d['result']
    def view(self, sig, *args, to=None):
        r = self.rpc('eth_call', dict(to=to or self.game, data=enc(sig, args)), 'latest'); return int(r[2:66] or '0', 16)
    def batch(self, calls):                    # many reads in one go: [(method, params), ...]
        if not calls: return []
        return [d['result'] for d in sorted(self.http([dict(jsonrpc='2.0', id=i, method=m, params=p) for i, (m, p) in enumerate(calls)]), key=lambda d: d['id'])]
    def tickets(self, level):                  # whole tickets there are for the level on sale or the one after: drawn into the lists, plus still waiting
        p = level & 1; word = int(self.rpc('eth_getStorageAt', self.game, '0x4', 'latest'), 16); live = int(self.rpc('eth_getStorageAt', self.game, hex(52 + p), 'latest'), 16); n = 0      # storage slots 4, 52 and 69 of the game
        if (word >> (80 + 24 * p)) & 0xffffff == level and not (word >> (184 + p)) & 1:
            n = sum(int(x, 16) & 0xffffffff for x in self.batch([('eth_getStorageAt', [self.game, hex(69 + 256 * p + t), 'latest']) for t in range(256) if live >> t & 1]))
        return (n + sum(self.waiting([level]).values()) * 4) / 4
    def waiting(self, levels, who=None):       # {wallet: tickets on these levels that aren't in the lists yet}
        who = who or sorted({*self.accounts, *self.spent, self.info['VAULT'], self.info['SDGNRS'], self.info['GNRUS']}); out = {}
        calls = [(w, ('eth_call', [dict(to=self.game, data=enc('entriesOwedView(uint24,address)', (l, w))), 'latest'])) for w in who for l in levels]
        for i in range(0, len(calls), 2000):
            for (w, _), r in zip(calls[i:i + 2000], self.batch([c for _, c in calls[i:i + 2000]])): out[w] = out.get(w, 0) + int(r, 16) / 4
        return out
    def send(self, who, sig, args=(), eth=0, to=None, gas=16_000_000, ts=None):
        wei_ = eth if isinstance(eth, int) and eth > 10**9 else round(eth * 10**9) * 10**9
        self.ts = ts or self.ts + 1; self.rpc('evm_setNextBlockTimestamp', self.ts)
        t = dict(**{'from': who}, to=to or self.game, data=enc(sig, args), value=hex(wei_), gas=hex(gas), gasPrice='0x0')
        h = self.rpc('eth_sendTransaction', t); r = None; end = time.time() + 60
        while r is None:
            r = self.rpc('eth_getTransactionReceipt', h)
            if r is None:
                if time.time() > end: raise RuntimeError('transaction not mined: ' + sig)
                time.sleep(0.002)
        if r['status'] != '0x1':
            d = self.http(dict(jsonrpc='2.0', id=0, method='eth_call', params=[t, 'latest'])).get('error', {}).get('data'); out = d if isinstance(d, str) else '0x'      # the same call again, to read why
            name = next((k for k, v in SEL.items() if out.startswith(v)), out[:10]); raise Reverted(name)
        self.spent[who] = self.spent.get(who, 0) + wei_ / ETH
        return r
    def vault(self, sig, args=(), eth=0, to=None):      # only for the spite bonus: play for the vault, with the vault's own ETH. Its account is number 1
        return self.send(self.owner, 'playerAction(address,bytes,uint256)', (to or self.game, bytes.fromhex(enc(sig, args)[2:]), round(eth * 10**9) * 10**9), to=self.info['VAULT'])
    def wallet(self, eth):
        a = '0x' + hashlib.sha256(('wallet%d' % len(self.spent) + str(self.n)).encode()).hexdigest()[:40]
        self.rpc('anvil_setBalance', a, hex(round(eth * 10**9) * 10**9)); self.rpc('anvil_impersonateAccount', a); return a
    def snapshot(self): return [self.rpc('evm_snapshot'), self.ts, self.done, dict(self.spent), self.prize]      # go back to it as often as you like
    def revert(self, s):
        if not self.rpc('evm_revert', s[0]): raise RuntimeError('this snapshot is gone: you went back to an earlier one')
        s[0] = self.rpc('evm_snapshot'); self.ts, self.done, self.spent, self.prize = s[1], s[2], dict(s[3]), s[4]

    # ---- what players do
    def price(self): return self.view('mintPrice()')
    def buy(self, who, eth):                   # tickets, rounded down to a hundredth of a ticket
        q = int(eth * ETH * 400 // self.price() // 4 * 4); return self._order(who, q, 0, q * self.price() // 400) if q else None
    def box(self, who, eth, count=1):          # up to 1,000 equal luckboxes for eth together, 0.01 to 2,000 ETH each
        u = int(round(eth * 1000 / count)); return self._order(who, 0, count & 127 | 3 << 7 | u << 9 | count >> 7 << 30, count * u * 10**15)
    def _order(self, who, q, box, cost): return self.send(who, 'purchaseOrderFor(uint32,uint256,uint256,bytes32,uint8,bool)', (0, q, box, 0, 0, 0), cost)
    def steth(self, who, eth): return self.send(self.keeper, 'mint(address,uint256)', (who, round(eth * 10**9) * 10**9), to=self.info['STETH'])      # test stETH for a wallet
    def save_steth(self, who, steth, eth=0):   # luckboxes paid with stETH, and ETH if you like. Only on a level's last day, and at most 0.25 ETH past what's missing
        u = int(round((steth + eth) * 1000)); self.send(who, 'approve(address,uint256)', (self.game, 2**255), to=self.info['STETH'])
        return self.send(who, 'saveLevelWithSteth(uint32,uint256,bytes32)', (0, 1 | 3 << 7 | u << 9, 0), eth)
    def whale(self, who, n=1): return self.send(who, 'purchaseWhalePass(uint32,uint256,bytes32)', (0, n, 0), n * (2.4 if self.sale() <= 4 else 4))
    def ten_level_pass(self, who, eth): return self.send(who, 'purchaseLazyPass(uint32,bytes32)', (0, 0), eth)
    def credit(self, who): return self.view('degenesisCreditOf(address)', who) // 10**14 / 10**4      # ETH of Degenesis boxes this wallet may still buy
    def degenesis(self, who, eth): return self.send(who, 'purchaseDegenesisBox(uint32,uint256)', (0, round(eth * 10**4) * 10**14), eth)
    def flip(self, who):                       # FLIP this wallet can use: in the wallet plus won coin flips
        return self.view('balanceOf(address)', who, to=self.info['COIN']) + self.view('previewClaimCoinflips(address)', who, to=self.info['COINFLIP'])
    def decimator(self, who, flip): return self.send(who, 'decimatorBurn(uint32,uint256,uint32)', (0, int(flip), 0), to=self.info['COIN'])      # at least 2,000 FLIP, while g.view('decimatorActive()')
    def flip_tickets(self, who, tickets): return self.send(who, 'redeemFlip(uint32,uint256)', (0, int(tickets * 400)))
    def claim(self, who): return self.send(who, 'claimClaimable(uint32)', (0,))      # everything this wallet has won
    def won(self, who): return self.view('claimableWinningsOf(address)', who) / ETH

    # ---- time
    def word(self, i): return int.from_bytes(hashlib.sha256(('degenerus:%s:%d' % (self.seed, i)).encode()).digest(), 'big') or 1
    def day(self): return (self.ts - DAY0) // 86400 + 1
    def work(self):                            # what miners and Chainlink do: every open job, until there's none left
        for i in range(5000):
            last = self.view('lastRequestId()', to=self.vrf)
            if last > self.done: self.send(self.keeper, 'fulfillRandomWords(uint256,uint256)', (last, self.word(last)), to=self.vrf); self.done = last; continue
            try: self.send(self.keeper, 'mineRun(uint32)', (0,), gas=29_000_000)
            except Reverted as e:
                if str(e) == 'NoWork()': return i
                if str(e) == 'RngNotReady()' and self.view('lastRequestId()', to=self.vrf) > self.done: continue
                raise
        raise RuntimeError('work never ends')
    def next_day(self):
        """The next daily round. Returns status()."""
        if self.view('jackpotPhase()'): self.pot = self.view('currentPrizePoolView()') / ETH
        self.ts = DAY0 + self.day() * 86400 + 120; self.send(self.keeper, 'rebase()', to=self.info['STETH']); self.work(); return self.status()      # rebase: a day of staking yield, 2.5% a year on the game's stETH
    def sale(self): return self.view('currentLvl()') + (0 if self.view('jackpotPhase()') else 1)
    def status(self):
        v = lambda s: self.view(s) / ETH
        return dict(day=self.day(), level=self.sale(), jackpots=bool(self.view('jackpotPhase()')), target=round(v('prizePoolTargetView()'), 3), next=round(v('nextPrizePoolView()'), 3), future=round(v('futurePrizePoolView()'), 3),
                    current=round(v('currentPrizePoolView()'), 3), reserve=round(v('yieldAccumulatorView()'), 3), over=bool(self.view('gameOverTimestamp()')))
