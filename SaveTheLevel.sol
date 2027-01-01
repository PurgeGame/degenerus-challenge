// SPDX-License-Identifier: MIT
pragma solidity 0.8.38;

interface IGame {
    function currentLvl() external view returns (uint24);
    function jackpotPhase() external view returns (bool);
    function rngLocked() external view returns (bool);
    function livenessTriggered() external view returns (bool);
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
    uint256 private constant UNIT = 0.001 ether;       // luckbox sizes come in steps of this
    uint256 private constant SMALLEST = 0.01 ether;    // the smallest luckbox
    uint256 private constant LARGEST = 2_000 ether;    // the biggest one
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

    error NotNow(); error TooSmall(); error ApproveFirst(); error NotEnough(); error Nothing(); error SendFailed();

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

    /// @notice Pledge the ETH you send. You can add more until the level is over.
    function pledge() external payable once {
        (uint24 level, uint256 need) = missing();
        if (need == 0 || levels[level].next != 0) revert NotNow();
        if (msg.value < MIN) revert TooSmall();
        if (!_approved(msg.sender)) revert ApproveFirst();
        if (pledged[level][msg.sender] == 0) levels[level].players.push(msg.sender);
        pledged[level][msg.sender] += msg.value; levels[level].left += msg.value;
        emit Pledged(level, msg.sender, msg.value);
    }

    /// @notice On the last day, buy what's missing. Anybody can call it. With a lot of players, call it again until the level is full.
    function save(uint256 maxPlayers) external once {
        (uint24 level, uint256 need) = missing(); Level storage l = levels[level];
        if (need == 0 || !isLastDay() || GAME.rngLocked()) revert NotNow();
        if (l.left < need + (l.players.length - l.next) * UNIT) revert NotEnough();      // with room for rounding
        uint256 end = l.players.length; if (maxPlayers < end - l.next) end = l.next + maxPlayers;
        uint256 i = l.next;
        for (; i < end && need != 0; ++i) {
            address player = l.players[i]; uint256 has = pledged[level][player]; bool last = i + 1 == l.players.length;
            uint256 pay = need >= l.left ? has : need * has / l.left;
            pay = last ? (pay + UNIT - 1) / UNIT * UNIT : pay / UNIT * UNIT;      // whole steps, and the last player fills the rest
            if (pay < SMALLEST) pay = SMALLEST;
            if (pay > has) pay = has / UNIT * UNIT;
            l.left -= has; pledged[level][player] = has - pay;
            bool own = _approved(player);
            GAME.purchaseOrderFor{value: pay}(own ? GAME.walletIdOf_g3120(player) : 0, 0, _order(pay), 0, 0, false);
            emit Paid(level, player, pay, own);
            (, need) = missing();
        }
        l.next = i;
    }

    /// @notice Get back what wasn't used, once the level is full or the game is over.
    function takeBack(uint24 level) external once {
        (uint24 now_, uint256 need) = missing();
        if (level == now_ && need != 0) revert NotNow();
        uint256 x = pledged[level][msg.sender]; if (x == 0) revert Nothing();
        pledged[level][msg.sender] = 0;
        emit TakenBack(level, msg.sender, x);
        (bool ok, ) = msg.sender.call{value: x}(""); if (!ok) revert SendFailed();
    }

    function _approved(address player) private view returns (bool ok) {
        uint32 id = GAME.walletIdOf_g3120(player);
        if (id != 0) { address payee; (, payee, ok) = GAME.resolveAccount_g7029(id, address(this)); ok = ok && payee == player; }
    }

    /// @dev count | custom size | size in steps
    function _order(uint256 pay) private pure returns (uint256) {
        uint256 count = (pay + LARGEST - 1) / LARGEST;
        return count | (3 << 7) | (pay / count / UNIT << 9);
    }
}
