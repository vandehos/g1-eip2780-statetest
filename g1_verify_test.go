package core

// Reconstruction of the G-1 verification tests, written for the adversarial
// review of draft G-1 (2026-11-28). The drafter's original verify-g1/
// artifacts were not present in the workspace, so these tests were rebuilt
// exactly per the draft's section 4.2 description: they reuse the harness in
// core/eip8037_test.go (signAuth, setCodeTx, applyMsg, mkState,
// mkCommittedState) and measure gp.cumulativeState, which applyMsg reads
// after the full stateTransition.execute() settlement (settleGas ->
// GasPool.ChargeGasAmsterdam). The figure is therefore the final
// post-settlement block state-gas pool value, not a pre-refund figure.

import (
	"math/big"
	"testing"

	"github.com/ethereum/go-ethereum/core/types"
)

// Class A: the authority does not exist in the pre-state.
func TestG1NoLeafAuthority(t *testing.T) {
	auth, authority := signAuth(t, authKeyA, delegate8037, 0)
	sdb := mkState(senderAlloc(nil))
	if sdb.Exist(authority) {
		t.Fatalf("precondition: authority %v unexpectedly exists", authority)
	}
	_, gp, err := applyMsg(t, sdb, setCodeTx(0, senderAddr, []types.SetCodeAuthorization{auth}))
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("class A (no leaf): cumulativeState=%d", gp.cumulativeState)
	if gp.cumulativeState != authWorstState {
		t.Fatalf("state gas = %d, want %d (leaf + indicator)", gp.cumulativeState, authWorstState)
	}
}

// Class B (discriminating): the authority's leaf exists in the committed
// trie but the account is EIP-161-empty (nonce 0, balance 0, no code).
func TestG1LeafEmptyAuthority(t *testing.T) {
	auth, authority := signAuth(t, authKeyA, delegate8037, 0)
	sdb := mkCommittedState(t, senderAlloc(types.GenesisAlloc{authority: {}}))
	if !sdb.Exist(authority) {
		t.Fatalf("precondition FAILED: authority %v does not exist after committed prestate", authority)
	}
	if !sdb.Empty(authority) {
		t.Fatalf("precondition FAILED: authority %v exists but is not EIP-161-empty", authority)
	}
	t.Logf("class B precondition ok: Exist=true Empty=true for %v", authority)
	_, gp, err := applyMsg(t, sdb, setCodeTx(0, senderAddr, []types.SetCodeAuthorization{auth}))
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("class B (leaf exists, EIP-161-empty): cumulativeState=%d", gp.cumulativeState)
	if gp.cumulativeState != authWorstState {
		t.Fatalf("state gas = %d, want %d if Geth charges class B like class A", gp.cumulativeState, authWorstState)
	}
}

// Class C (control): the authority's leaf exists and is non-empty
// (balance 1 wei).
func TestG1NonEmptyAuthority(t *testing.T) {
	auth, authority := signAuth(t, authKeyA, delegate8037, 0)
	sdb := mkState(senderAlloc(types.GenesisAlloc{authority: {Balance: big.NewInt(1)}}))
	if !sdb.Exist(authority) || sdb.Empty(authority) {
		t.Fatalf("precondition FAILED: authority %v Exist=%v Empty=%v, want true/false",
			authority, sdb.Exist(authority), sdb.Empty(authority))
	}
	_, gp, err := applyMsg(t, sdb, setCodeTx(0, senderAddr, []types.SetCodeAuthorization{auth}))
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("class C (non-empty): cumulativeState=%d", gp.cumulativeState)
	if gp.cumulativeState != authBaseState {
		t.Fatalf("state gas = %d, want %d (indicator only)", gp.cumulativeState, authBaseState)
	}
}
