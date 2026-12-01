# G-1 — go-ethereum EIP-7702 authorization overcharges NEW_ACCOUNT state gas for existing-but-empty accounts

Proof-of-concept evidence for a consensus-divergence finding in go-ethereum's
Amsterdam (Glamsterdam) state transition, reported to the Ethereum Foundation
Bug Bounty Programme.

## The finding

go-ethereum @ `6fe8b63d41be9218808adb9b25d6b21c55b37b54`,
`core/state_transition.go`, `applyAuthorization` (Amsterdam branch) charges the
NEW_ACCOUNT state-gas cost (`AccountCreationSize` 120 × `CostPerStateByte`
1530 = **183,600**) whenever `st.state.Empty(authority)` (EIP-161 emptiness).
The specification charges NEW_ACCOUNT only when the authority's account leaf
**does not exist**: ethereum/execution-specs @
`8f042c81e5f59eb1b81eac189ac2530a99b51875`, Amsterdam `set_delegation` uses
`account_exists` (pure leaf presence), and EIP-2780 states the charge applies
"if the authority account does not already exist". Besu, Erigon, Ethrex and
evm2/Reth all implement existence. For an authority whose leaf exists but is
EIP-161-empty (nonce 0, balance 0, no code), go-ethereum therefore meters
exactly **+183,600** state gas per authorization versus the specification and
every other client — a block-validity divergence under Amsterdam's
two-dimensional gas accounting.

Suggested fix: charge on `!st.state.Exist(authority)` instead of
`st.state.Empty(authority)`.

## Contents

Direct unit-level reproduction (three authority classes: A = no leaf,
B = leaf exists and is EIP-161-empty, C = leaf exists with balance 1):

- `eels_g1_driver.py` — drives the specification's own `set_delegation` with
  genuinely signed authorizations. Measured state gas: A = 218,790;
  B = 35,190; C = 35,190.
- `g1_verify_test.go` — go-ethereum test built on the repo's own
  `eip8037_test.go` harness, asserting the class-B precondition
  `Exist(authority) && Empty(authority)`. Measured post-settlement cumulative
  state gas: A = 218,790; **B = 218,790**; C = 35,190.
- `eels_run_mine.log`, `geth_run_mine.log` — raw run outputs.

End-to-end reproduction as canonical EEST state tests (filled fixtures run
through complete state transitions) — see `statetest/`:

- `statetest/test_g1_existing_empty_authority.py` — EEST source test.
- `statetest/fixtures/` — the three filled fixtures (state tests, blockchain
  tests, engine-format blockchain tests). Filled `gasUsed` at gas price
  7 wei: A = 250,606; B = 67,006; C = 67,006 (A − B = exactly 183,600).
- `statetest/eels_statetest_run.log` — the specification runner passes all
  three classes.
- `statetest/geth_statetest_run.log` — go-ethereum's own `evm statetest`
  passes A and C but **fails class B** (post state root mismatch), computing
  gasUsed 250,606 instead of the specification's 67,006.
- `statetest/README.md` and `statetest/RESULT.md` — full state-test write-up.

All testing was performed locally on clones at the pinned commits. No
mainnet or public testnet state was interacted with.
