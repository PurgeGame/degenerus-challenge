// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

interface IGame {
    function currentLvl() external view returns (uint24);
    function jackpotPhase() external view returns (bool);
    function rngLocked() external view returns (bool);
    function livenessTriggered() external view returns (bool);
    function gameOver() external view returns (bool);
    function prizePoolTargetView() external view returns (uint256);
    function nextPrizePoolView() external view returns (uint256);
    function currentDayView_g542950() external view returns (uint24);
    function extsload_g2807007(bytes32 slot) external view returns (bytes32);
    function walletIdOf_g3120(address player) external view returns (uint32);
    function resolveAccount_g7029(uint32 id, address caller) external view returns (address key, address payee, bool authorized);
    function purchaseOrderFor(uint32 id, uint256 entries, uint256 boxOrder, bytes32 code, uint8 payKind, bool foil) external payable;
}

/// @title Save the level together
/// @notice You pledge ETH while a level is filling. If the level is still short on its last day and the pledges
///         cover what's missing, everybody pays the same share of their pledge, and it buys them luckboxes on
///         their own account, at their own Degen Rating. If they don't cover it, nobody pays anything.
///         Nobody can take a pledge back until the level is over. There is no owner and no fee.
/// @dev You need an account in the game, and you have to approve this contract there first:
///      setOperatorApproval(0, thisContract, true). It only ever uses that to buy you luckboxes. Taking the
///      approval back doesn't free your ETH: your share is still spent, but the luckboxes go to this contract,
///      where nobody can claim them.
contract SaveTheLevel {
    IGame public immutable GAME;
    uint256 public constant MIN = 0.1 ether;
    uint256 public constant MAX = 2_000_000 ether;     // per player and level: 1,000 of the biggest luckboxes
    uint256 public constant STEP = 0.01 ether;         // the smallest luckbox. Pledges and shares are whole steps of this
    uint256 private constant BIGGEST = 2_000 ether;    // the biggest luckbox
    uint24 private constant LAST_DAY = 30;             // days after the level opens for tickets
    bytes32 private constant DAY_SLOT = bytes32(uint256(0));
    uint256 private constant DAY_SHIFT = 0;             // where the game keeps the day the level opened

    struct Level { address[] players; uint256 left; uint256 next; }
    mapping(uint24 => Level) private levels;
    mapping(uint24 => mapping(address => uint256)) public pledged;
    uint256 private busy = 1;

    event Pledged(uint24 indexed level, address indexed player, uint256 amount);
    event Paid(uint24 indexed level, address indexed player, uint256 amount, bool ownAccount);
    event TakenBack(uint24 indexed level, address indexed player, uint256 amount);

    error NotNow(); error WrongAmount(); error ApproveFirst(); error NotEnough(); error Nothing(); error SendFailed();

    modifier once() { if (busy != 1) revert NotNow(); busy = 2; _; busy = 1; }

    constructor(address game) { GAME = IGame(game); }

    /// @notice The level that has to fill, and how much ETH it still needs. 0 means it's full, or this isn't the time.
    function missing() public view returns (uint24 level, uint256 need) {
        level = GAME.currentLvl() + 1;
        if (GAME.jackpotPhase() || GAME.livenessTriggered()) return (level, 0);
        uint256 target = GAME.prizePoolTargetView(); uint256 have = GAME.nextPrizePoolView();
        if (have <= target) need = target - have + 1;
    }

    function isLastDay() public view returns (bool) {
        return GAME.currentDayView_g542950() >= uint24(uint256(GAME.extsload_g2807007(DAY_SLOT)) >> DAY_SHIFT) + LAST_DAY;
    }

    /// @notice What everybody has pledged for a level and not paid yet, and how many players that is.
    function pledges(uint24 level) external view returns (uint256 total, uint256 players) {
        Level storage l = levels[level]; return (l.left, l.players.length);
    }

    /// @notice Pledge the ETH you send, in steps of 0.01 ETH. You can add more until the saving starts.
    function pledge() external payable once {
        (uint24 level, uint256 need) = missing();
        if (need == 0 || levels[level].next != 0) revert NotNow();
        uint256 mine = pledged[level][msg.sender];
        if (msg.value < MIN || msg.value % STEP != 0 || mine + msg.value > MAX) revert WrongAmount();
        if (!_approved(msg.sender)) revert ApproveFirst();
        if (mine == 0) levels[level].players.push(msg.sender);
        pledged[level][msg.sender] = mine + msg.value; levels[level].left += msg.value;
        emit Pledged(level, msg.sender, msg.value);
    }

    /// @notice On the last day, buy what's missing. Anybody can call it. With a lot of players, call it again until the level is full.
    /// @dev Everybody's share is rounded up to a whole step, and pledges are whole steps, so a share never costs more
    ///      than the pledge. After each player, the pledges that are left still cover what's still missing. So it
    ///      doesn't matter how many players one call handles, and once it has started, it can always be finished.
    function save(uint256 maxPlayers) external once {
        (uint24 level, uint256 need) = missing(); Level storage l = levels[level];
        if (need == 0 || !isLastDay() || GAME.rngLocked()) revert NotNow();
        if (l.left < need) revert NotEnough();
        uint256 end = l.players.length; if (maxPlayers < end - l.next) end = l.next + maxPlayers;
        uint256 i = l.next;
        for (; i < end && need != 0; ++i) {
            address player = l.players[i]; uint256 has = pledged[level][player];
            uint256 pay = (need * has + l.left * STEP - 1) / (l.left * STEP) * STEP;      // the same share for everybody, rounded up
            l.left -= has; pledged[level][player] = has - pay;
            bool own = _approved(player); uint32 id = own ? GAME.walletIdOf_g3120(player) : 0;
            // Only an order that fits into what's missing brings 25% extra tickets. So whoever fills the level buys the last step on its own.
            uint256 main = pay > need ? pay - STEP : pay;
            if (main >= BIGGEST) _buy(id, main / BIGGEST, BIGGEST);
            if (main % BIGGEST != 0) _buy(id, 1, main % BIGGEST);
            if (pay > need) _buy(id, 1, STEP);
            emit Paid(level, player, pay, own);
            (, need) = missing();
        }
        l.next = i;
    }

    /// @notice Get back what wasn't used, once the next level has started or the game is over.
    function takeBack(uint24 level) external once {
        if (level > GAME.currentLvl() && !GAME.gameOver()) revert NotNow();
        uint256 x = pledged[level][msg.sender]; if (x == 0) revert Nothing();
        pledged[level][msg.sender] = 0;
        emit TakenBack(level, msg.sender, x);
        (bool ok, ) = msg.sender.call{value: x}(""); if (!ok) revert SendFailed();
    }

    function _approved(address player) private view returns (bool ok) {
        uint32 id = GAME.walletIdOf_g3120(player);
        if (id != 0) { address payee; (, payee, ok) = GAME.resolveAccount_g7029(id, address(this)); ok = ok && payee == player; }
    }

    /// @dev The order is count (low 7 bits) | custom size | size in steps of 0.001 ETH | count (high 3 bits). It costs exactly what we send.
    function _buy(uint32 id, uint256 count, uint256 size) private {
        uint256 order = (count & 127) | (3 << 7) | (size / 0.001 ether << 9) | (count >> 7 << 30);
        GAME.purchaseOrderFor{value: count * size}(id, 0, order, 0, 0, false);
    }
}
