import { buildModule } from "@nomicfoundation/hardhat-ignition/modules";

export default buildModule("InsurancePoolModule", (m) => {
  const insurancePool = m.contract("InsurancePool");
  const claimManager = m.contract("ClaimManager", [insurancePool]);
  m.call(insurancePool, "setClaimManager", [claimManager]);
  return { insurancePool, claimManager };
});
