# G-1 — EVM State Test PoC (EVM/goevmlab format)

This directory contains a **filled GeneralStateTest** (the standard
ethereum/tests JSON format consumed by `evm statetest`, goevmlab, Hive
and every client test harness) that demonstrates finding G-1 end-to-end
through a complete state transition — not as a unit test.

## The finding (summary)

go-ethereum @ `6fe8b63d41be9218808adb9b25d6b21c55b37b54`,
`core/state_transition.go` `applyAuthorization` (Amsterdam branch,
line 1216) charges the NEW_ACCOUNT state-gas cost
(`AccountCreationSize` 120 × `CostPerStateByte` 1530 = **183,600**)
whenever `st.state.Empty(authority)` (EIP-161 emptiness) instead of only
when the account leaf does not exist (`!st.state.Exist(authority)`), as
required by the execution specification (ethereum/execution-specs @
`8f042c81e5f59eb1b81eac189ac2530a99b51875`, Amsterdam `set_delegation`,
`account_exists` = leaf presence) and stated normatively by EIP-2780.
Besu, Erigon, Ethrex and evm2/Reth all use existence.

## What the artifact is

- `test_g1_existing_empty_authority.py` — the EEST (execution-spec-tests)
  source test. It lives in the spec repo's own Amsterdam EIP-2780 test
  package and defines three state tests, one per authority class, each a
  single type-4 (EIP-7702 set-code) transaction carrying one genuinely
  signed authorization:
  - **A — no leaf**: authority has no account leaf. NEW_ACCOUNT due.
  - **B — leaf exists, EIP-161-empty** (the discriminator): the
    authority's leaf exists carrying one storage slot (`0x00 → 0x01`),
    with nonce 0, balance 0 and no code. Storage is the standard way to
    materialise such a leaf in a fixture (cf. go-ethereum's own
    `mkCommittedState` comment in `core/eip8037_test.go`: "EIP-161-empty
    accounts carrying only storage do not survive an in-memory
    Finalise"); EIP-161 emptiness ignores storage in both go-ethereum
    (`stateObject.empty()`: nonce/balance/codeHash only) and the spec.
    Only the AUTH_BASE charge (35,190 state gas) is due.
  - **C — leaf exists, balance 1 wei** (control): only AUTH_BASE due.
- `fixtures/state_tests/for_amsterdam/amsterdam/eip2780_reduce_intrinsic_tx_gas/g1_existing_empty_authority/*.json`
  — the filled GeneralStateTest fixtures (filled **by the Python
  execution specification itself**, the default t8n of the EEST `fill`
  pipeline). `fixtures/blockchain_tests/` and
  `fixtures/blockchain_tests_engine/` contain the other two standard
  flavours the pipeline emits from the same source.

The official EIP-2780 helpers in the spec repo cannot express class B —
`build_authorization` asserts *"An existing account must have non-zero
balance"* for existing-account actions — which is why this test builds
its scenario directly, and why the bug survived the official fixtures.

## How the 2D (EIP-8037) state gas shows up in a filled state test

The GeneralStateTest format has **no dedicated state-gas field**: a post
entry carries the post-state root `hash`, `logs`, a full `receipt`
(incl. scalar `cumulativeGasUsed`) and the full expected post `state`.
The state-gas dimension is nevertheless fully discriminating here,
because under EIP-8037 settlement the state gas is drawn from the
transaction's single gas budget (go-ethereum `settleGas`:
`gasUsedBeforeRefund = GasLimit − (executionGasLeft + stateGasLeft)`,
then the leftover is refunded to the sender). A state-gas overcharge
therefore changes both the receipt's scalar `gasUsed` and the sender's
post balance — both committed to by the fixture. Evidence from the
filled fixtures (gas price 7 wei):

| class | fixture (spec) gasUsed | sender paid (wei) |
|-------|------------------------|-------------------|
| A     | 250,606                | 1,754,242         |
| B     |  67,006                |   469,042         |
| C     |  67,006                |   469,042         |

A − B = **183,600** gas = 1,285,200 wei — exactly the disputed
NEW_ACCOUNT state-gas charge. The fixture cannot display the 2D
(execution vs state) split separately; the attribution of the entire
delta to the state dimension comes from the isolated `set_delegation`
measurements in the original report (spec B = 35,190 vs Geth
B = 218,790 state gas, execution gas identical at 9,000).

## Results (raw logs in this directory)

| class | EELS `ethereum-spec-evm statetest` | Geth `evm statetest` (@ 6fe8b63) |
|-------|------------------------------------|----------------------------------|
| A     | PASS (root 0x94805575…)            | PASS                             |
| B     | PASS (root 0x923c55b5…)            | **FAIL — post state root mismatch: got 0x24967c92…, want 0x923c55b5…** |
| C     | PASS (root 0x1bd6edfd…)            | PASS                             |

Field-level dump of Geth's actual outcome (`geth_dump_run.log`, produced
by `g1_dump_test.go`, which drives the fixtures through the same
`RunNoVerify` path `evm statetest` uses):

- B: Geth `gasUsed = 250,606` vs fixture `67,006` → **diff +183,600**;
  Geth's sender post balance equals its class-A balance exactly (Geth
  charges class B precisely like class A). The authority's post account
  is otherwise identical (nonce 1, delegation code installed, storage
  preserved) — the gas charge is the only divergence.
- A and C: Geth matches the fixture exactly (gasUsed and root).

## Reproduce

Prerequisites: the two clones in `~/workspace/g1-verify/clones/`
(go-ethereum @ 6fe8b63…, execution-specs @ 8f042c8…), Go ≥ 1.25
(`~/workspace/g1-verify/tools/go`), Python ≥ 3.11 with `uv`.

```bash
# 0. One-time environment (uv workspace of the spec repo; the venv is
#    kept outside the clone):
python3 -m venv /tmp/uvtools && /tmp/uvtools/bin/pip install uv
cd ~/workspace/g1-verify/clones/execution-specs
UV_PROJECT_ENVIRONMENT=$HOME/workspace/g1-verify/statetest/.venv \
  /tmp/uvtools/bin/uv sync --frozen

# 1. Fill the fixtures with the specification (EELS t8n is the default).
#    (The test file also lives in the clone at
#    tests/amsterdam/eip2780_reduce_intrinsic_tx_gas/test_g1_existing_empty_authority.py)
export UV_PROJECT_ENVIRONMENT=$HOME/workspace/g1-verify/statetest/.venv
/tmp/uvtools/bin/uv run fill \
  tests/amsterdam/eip2780_reduce_intrinsic_tx_gas/test_g1_existing_empty_authority.py \
  --fork=Amsterdam \
  --output=$HOME/workspace/g1-verify/statetest/fixtures --clean
#    → "9 passed" (3 tests × state/blockchain/engine formats)

# 2. Build the client's statetest runner from the pinned clone.
#    NOTE: GOTMPDIR must point at a large filesystem — /tmp is a small
#    tmpfs in this VM and the build otherwise dies with ENOSPC.
cd ~/workspace/g1-verify/clones/go-ethereum
export PATH=$HOME/workspace/g1-verify/tools/go/bin:$PATH
export GOTMPDIR=$HOME/workspace/g1-verify/statetest/gotmp
export TMPDIR=$GOTMPDIR && mkdir -p $GOTMPDIR
go build -o ~/workspace/g1-verify/statetest/evm ./cmd/evm

# 3. Run the fixtures against go-ethereum (expect: A pass, B FAIL, C pass).
cd ~/workspace/g1-verify/statetest
F=fixtures/state_tests/for_amsterdam/amsterdam/eip2780_reduce_intrinsic_tx_gas/g1_existing_empty_authority
./evm statetest $F/authorization_no_leaf_authority.json
./evm statetest $F/authorization_existing_empty_authority.json   # FAIL: root mismatch
./evm statetest $F/authorization_existing_funded_authority.json

# 4. Run the same fixtures against the specification (expect: 3/3 PASS).
cd ~/workspace/g1-verify/clones/execution-specs
/tmp/uvtools/bin/uv run ethereum-spec-evm statetest \
  ~/workspace/g1-verify/statetest/$F/authorization_existing_empty_authority.json

# 5. Field-level dump of the client's actual gasUsed / balances / roots.
cp ~/workspace/g1-verify/statetest/g1_dump_test.go tests/g1_dump_test.go  # (already in place in this workspace)
cd ~/workspace/g1-verify/clones/go-ethereum
G1_FIXTURES=$HOME/workspace/g1-verify/statetest/$F/authorization_no_leaf_authority.json,$HOME/workspace/g1-verify/statetest/$F/authorization_existing_empty_authority.json,$HOME/workspace/g1-verify/statetest/$F/authorization_existing_funded_authority.json \
  go test ./tests/ -run TestG1Dump -v
```

## Which of the form's three checkboxes this satisfies, and how

1. **"Includes a Kurtosis devnet or a state test (EVM/goevmlab)"** —
   Satisfied by the state-test limb: the submission includes filled
   GeneralStateTest JSON in the standard ethereum/tests format (the
   format goevmlab consumes), produced by the canonical EEST pipeline
   and executed above with two independent statetest runners.
   (No Kurtosis devnet is included; the checkbox is an "or".)
2. **"Demonstrates the vulnerability end-to-end"** — Satisfied: each
   fixture runs a complete, genuinely signed type-4 transaction through
   the full state transition (pre-state → execution → settlement →
   post-state). The vulnerability manifests in the actual post-state
   root, the receipt gas used and the sender's balance — the class-B
   fixture passes on the specification and fails on go-ethereum.
3. **"I understand unit tests alone are not accepted"** — The
   submission no longer rests on unit tests alone: the state tests
   above are the primary PoC. (The original driver/Go-test evidence is
   retained in `~/workspace/g1-verify/` as supporting measurement of
   the isolated state-gas figures.)

## Known limitations / notes

- A direct `evm t8n` replay of the fixture was attempted
  (`fixture_to_t8n.py`, log `geth_t8n_class_b.log`): t8n performs a full
  *block* transition and requires the EIP-4788/2935/7002/7251 system
  contracts in the alloc, which state tests intentionally omit. The
  field-level client numbers were therefore obtained via
  `g1_dump_test.go` through the identical `RunNoVerify` code path that
  `evm statetest` itself uses — no behavioural difference for a single
  transaction.
- The state test uses a storage-carrying empty account as class B.
  Zero-balance *genesis-allocation* leaves (the same class without
  storage) behave identically in both implementations' existence/
  emptiness predicates; storage is used solely to make the leaf's
  existence unambiguous in every fixture-loading layer.
- All runs were local against the pinned clones. No network, mainnet
  or testnet interaction.
