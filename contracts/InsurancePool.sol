// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.39;

contract InsurancePool {
    uint public constant MIN_PREMIUM = 0.01 ether;
    uint public constant MAX_PREMIUM = 100 ether;

    address public immutable owner;
    address public claimManager;
    uint public totalPremiums;
    uint public totalCompensations;
    mapping(address => uint) public premiums;

    event ClaimManagerSet(address indexed claimManager);
    event PremiumPaid(address indexed payer, uint amount);
    event ExcessReturned(address indexed payer, uint amount);
    event CompensationPaid(address indexed recipient, uint amount);

    modifier onlyOwner() {
        require(msg.sender == owner, "Not owner");
        _;
    }

    modifier onlyClaimManager() {
        require(msg.sender == claimManager, "Not claim manager");
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    receive() external payable {
        _acceptPremium();
    }

    function setClaimManager(address newClaimManager) external onlyOwner {
        require(claimManager == address(0), "Claim manager already set");
        require(newClaimManager != address(0), "Invalid claim manager");
        claimManager = newClaimManager;
        emit ClaimManagerSet(newClaimManager);
    }

    function payPremium() external payable {
        _acceptPremium();
    }

    function payCompensation(address payable recipient, uint amount) external onlyClaimManager {
        require(recipient != address(0), "Invalid recipient");
        require(amount > 0, "Invalid amount");
        require(address(this).balance >= amount, "Insufficient pool balance");
        totalCompensations += amount;
        (bool success,) = recipient.call{value: amount}("");
        require(success, "Transfer failed");
        emit CompensationPaid(recipient, amount);
    }

    function getBalance() external view returns (uint) {
        return address(this).balance;
    }

    function _acceptPremium() private {
        require(msg.value >= MIN_PREMIUM, "Premium too small");
        uint amount = msg.value > MAX_PREMIUM ? MAX_PREMIUM : msg.value;
        uint excess = msg.value - amount;
        premiums[msg.sender] += amount;
        totalPremiums += amount;
        emit PremiumPaid(msg.sender, amount);
        if (excess > 0) {
            payable(msg.sender).transfer(excess);
            emit ExcessReturned(msg.sender, excess);
        }
    }
}
