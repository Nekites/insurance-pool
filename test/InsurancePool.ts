import assert from "node:assert/strict";
import { beforeEach, describe, it } from "node:test";
import { network } from "hardhat";
import { parseEther } from "viem";
import InsurancePoolModule from "../ignition/modules/InsurancePool.js";

describe("InsurancePool", async () => {
  const { viem, ignition } = await network.create();
  const publicClient = await viem.getPublicClient();
  const [owner, user, stranger] = await viem.getWalletClients();
  const asUser = { account: user.account };
  const asStranger = { account: stranger.account };

  async function deploy() {
    return await ignition.deploy(InsurancePoolModule);
  }

  let pool: Awaited<ReturnType<typeof deploy>>["insurancePool"];
  let manager: Awaited<ReturnType<typeof deploy>>["claimManager"];

  beforeEach(async () => {
    ({ insurancePool: pool, claimManager: manager } = await deploy());
  });

  async function payPremium(value: string) {
    await pool.write.payPremium({ ...asUser, value: parseEther(value) });
  }

  it("accepts premiums and stores the balance", async () => {
    await payPremium("1");
    await user.sendTransaction({ to: pool.address, value: parseEther("2") });
    assert.equal(await pool.read.getBalance(), parseEther("3"));
    assert.equal(await pool.read.premiums([user.account.address]), parseEther("3"));
    assert.equal(await pool.read.totalPremiums(), parseEther("3"));
  });

  it("rejects small premiums", async () => {
    await viem.assertions.revertWith(
      pool.write.payPremium({ ...asUser, value: 1n }),
      "Premium too small",
    );
  });

  it("returns the excess over the maximum premium", async () => {
    const address = user.account.address;
    const before = await publicClient.getBalance({ address });
    const hash = await pool.write.payPremium({ ...asUser, value: parseEther("120") });
    const receipt = await publicClient.getTransactionReceipt({ hash });
    const after = await publicClient.getBalance({ address });
    const fee = receipt.gasUsed * receipt.effectiveGasPrice;
    assert.equal(before - after - fee, parseEther("100"));
    assert.equal(await pool.read.getBalance(), parseEther("100"));
    assert.equal(await pool.read.premiums([address]), parseEther("100"));
    assert.equal(await pool.read.totalPremiums(), parseEther("100"));
  });

  it("pays an approved claim from the pool", async () => {
    await payPremium("1");
    await pool.write.payPremium({ ...asStranger, value: parseEther("5") });
    await manager.write.submitClaim([parseEther("4"), "Flood"], asUser);
    const before = await publicClient.getBalance({ address: user.account.address });
    await manager.write.approveClaim([0n]);
    const after = await publicClient.getBalance({ address: user.account.address });
    assert.equal(after - before, parseEther("4"));
    assert.equal(await pool.read.getBalance(), parseEther("2"));
    assert.equal(await pool.read.totalCompensations(), parseEther("4"));
    assert.equal(
      await manager.read.getAvailableCoverage([user.account.address]),
      parseEther("1"),
    );
    assert.equal((await manager.read.getClaims())[0].status, 1);
    await viem.assertions.revertWith(
      manager.write.approveClaim([0n]),
      "Claim already processed",
    );
  });

  it("rejects a claim without payment and allows a new one", async () => {
    await payPremium("1");
    await manager.write.submitClaim([parseEther("1"), "Fire"], asUser);
    await viem.assertions.revertWith(
      manager.write.submitClaim([parseEther("1"), "Fire"], asUser),
      "Claim already pending",
    );
    await manager.write.rejectClaim([0n]);
    assert.equal(await pool.read.getBalance(), parseEther("1"));
    assert.equal((await manager.read.getClaims())[0].status, 2);
    await manager.write.submitClaim([parseEther("1"), "Fire"], asUser);
  });

  it("validates claims", async () => {
    await viem.assertions.revertWith(
      manager.write.submitClaim([1n, "Fire"], asUser),
      "Not insured",
    );
    await payPremium("1");
    await viem.assertions.revertWith(
      manager.write.submitClaim([parseEther("5") + 1n, "Fire"], asUser),
      "Coverage exceeded",
    );
    await viem.assertions.revertWith(
      manager.write.submitClaim([1n, ""], asUser),
      "Empty description",
    );
    await viem.assertions.revertWith(manager.write.approveClaim([0n]), "Claim not found");
  });

  it("keeps the claim pending when the pool lacks funds", async () => {
    await payPremium("1");
    await manager.write.submitClaim([parseEther("3"), "Fire"], asUser);
    await viem.assertions.revertWith(
      manager.write.approveClaim([0n]),
      "Insufficient pool balance",
    );
    assert.equal((await manager.read.getClaims())[0].status, 0);
  });

  it("restricts access", async () => {
    await payPremium("1");
    await manager.write.submitClaim([1n, "Fire"], asUser);
    await viem.assertions.revertWith(manager.write.approveClaim([0n], asUser), "Not owner");
    await viem.assertions.revertWith(manager.write.rejectClaim([0n], asUser), "Not owner");
    await viem.assertions.revertWith(
      pool.write.payCompensation([user.account.address, 1n], asUser),
      "Not claim manager",
    );
    await viem.assertions.revertWith(
      pool.write.setClaimManager([user.account.address]),
      "Claim manager already set",
    );
    await pool.write.payPremium({ value: parseEther("1") });
    await manager.write.submitClaim([1n, "Fire"]);
    await viem.assertions.revertWith(
      manager.write.approveClaim([1n], { account: owner.account }),
      "Own claim",
    );
  });
});
