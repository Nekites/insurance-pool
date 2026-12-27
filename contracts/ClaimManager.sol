// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.39;

interface IInsurancePool {
    function premiums(address user) external view returns (uint);
    function payCompensation(address payable recipient, uint amount) external;
}

contract ClaimManager {
    enum ClaimStatus {
        Pending,
        Paid,
        Rejected
    }

    struct Claim {
        address payable claimant;
        uint amount;
        string description;
        ClaimStatus status;
    }

    uint public constant COVERAGE_MULTIPLIER = 5;

    address public immutable owner;
    IInsurancePool public immutable insurancePool;
    Claim[] private claims;
    mapping(address => uint) public compensated;
    mapping(address => bool) public hasPendingClaim;

    event ClaimSubmitted(uint indexed claimId, address indexed claimant, uint amount);
    event ClaimPaid(uint indexed claimId, address indexed claimant, uint amount);
    event ClaimRejected(uint indexed claimId, address indexed claimant);

    modifier onlyOwner() {
        require(msg.sender == owner, "Not owner");
        _;
    }

    constructor(address insurancePoolAddress) {
        require(insurancePoolAddress != address(0), "Invalid insurance pool");
        owner = msg.sender;
        insurancePool = IInsurancePool(insurancePoolAddress);
    }

    function submitClaim(uint amount, string calldata description) external returns (uint claimId) {
        require(insurancePool.premiums(msg.sender) > 0, "Not insured");
        require(!hasPendingClaim[msg.sender], "Claim already pending");
        require(amount > 0, "Invalid amount");
        require(bytes(description).length > 0, "Empty description");
        require(amount <= getAvailableCoverage(msg.sender), "Coverage exceeded");
        claimId = claims.length;
        claims.push(Claim(payable(msg.sender), amount, description, ClaimStatus.Pending));
        hasPendingClaim[msg.sender] = true;
        emit ClaimSubmitted(claimId, msg.sender, amount);
    }

    function approveClaim(uint claimId) external onlyOwner {
        Claim storage claim = _getPendingClaim(claimId);
        require(claim.claimant != msg.sender, "Own claim");
        claim.status = ClaimStatus.Paid;
        hasPendingClaim[claim.claimant] = false;
        compensated[claim.claimant] += claim.amount;
        insurancePool.payCompensation(claim.claimant, claim.amount);
        emit ClaimPaid(claimId, claim.claimant, claim.amount);
    }

    function rejectClaim(uint claimId) external onlyOwner {
        Claim storage claim = _getPendingClaim(claimId);
        claim.status = ClaimStatus.Rejected;
        hasPendingClaim[claim.claimant] = false;
        emit ClaimRejected(claimId, claim.claimant);
    }

    function getAvailableCoverage(address user) public view returns (uint) {
        return insurancePool.premiums(user) * COVERAGE_MULTIPLIER - compensated[user];
    }

    function getClaims() external view returns (Claim[] memory) {
        return claims;
    }

    function _getPendingClaim(uint claimId) private view returns (Claim storage claim) {
        require(claimId < claims.length, "Claim not found");
        claim = claims[claimId];
        require(claim.status == ClaimStatus.Pending, "Claim already processed");
    }
}
