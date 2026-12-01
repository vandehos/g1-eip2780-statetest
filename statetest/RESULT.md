# G-1 State-Test Conversion — Result

**Verdict: YES** — a compliant state-test artifact now exists. The EF
form's checkbox (1) ("Includes a Kurtosis devnet or a state test
(EVM/goevmlab)") can now be ticked honestly via its state-test limb,
checkbox (2) ("Demonstrates the vulnerability end-to-end") is satisfied
by construction, and the submission no longer rests on unit tests alone
(checkbox 3).

## What was built

An EEST source test with three Amsterdam state tests (authority classes
A/B/C) was written into the spec repo's own EIP-2780 test package and
filled with the canonical `fill` pipeline, whose default t8n is the
Python execution specification itself. The class-B pre-state forces the
authority's leaf to exist while remaining EIP-161-empty (nonce 0,
balance 0, no code, one storage slot `0x00 → 0x01`).

Key format finding (task question 2): the filled GeneralStateTest JSON
has **no dedicated EIP-8037 state-gas field** — but it does not need
one. Under EIP-8037 settlement, state gas is drawn from the tx's single
gas budget and the leftover is refunded to the sender, so the disputed
charge is committed in the fixture twice: in the receipt's scalar
`cumulativeGasUsed` and in the sender's post balance (hence the
post-state root). Fixture numbers (gas price 7 wei): A gasUsed 250,606;
B 67,006; C 67,006 — A − B = exactly 183,600.

## Raw run evidence

Fill (EELS t8n): `9 passed` (3 tests × 3 fixture formats) —
`fill_run.log`.

Spec runner (`ethereum-spec-evm statetest`, EELS @ 8f042c8):
A PASS, B PASS, C PASS — `eels_statetest_run.log`.

Client runner (`evm statetest`, go-ethereum @ 6fe8b63, binary built
from the pinned clone): A PASS, **B FAIL** ("post state root mismatch:
got 24967c92797845712e0dedfb036cd96a41905e158f6521845e82ae4953dad640,
want 923c55b52686e2813c7887a2f771bf0fe16a6cca1853865f7a55157e7874ad74"),
C PASS — `geth_statetest_run.log`.

Field-level client dump (`g1_dump_test.go` via `RunNoVerify`, the same
path `evm statetest` uses) — `geth_dump_run.log`:

| class | Geth gasUsed | fixture gasUsed | diff | root match |
|-------|--------------|-----------------|------|------------|
| A     | 250,606      | 250,606         | 0    | yes        |
| B     | 250,606      | 67,006          | **+183,600** | **no** |
| C     | 67,006       | 67,006          | 0    | yes        |

For class B, Geth's sender post balance
(999999999999999999998245758) is identical to its class-A balance —
Geth charges the existing-but-empty authority exactly as if the account
did not exist. The authority's post account (nonce, delegation code,
storage) is identical in both implementations; the gas charge is the
sole divergence.

## Artifacts

All under `~/workspace/g1-verify/statetest/`:

- `test_g1_existing_empty_authority.py` — EEST source test (also in the
  clone at `tests/amsterdam/eip2780_reduce_intrinsic_tx_gas/`).
- `fixtures/state_tests/for_amsterdam/amsterdam/eip2780_reduce_intrinsic_tx_gas/g1_existing_empty_authority/`
  — the three filled GeneralStateTest JSONs (primary submission
  artifacts); `fixtures/blockchain_tests{,_engine}/…` — the other
  standard flavours from the same fill.
- `fill_run.log`, `eels_statetest_run.log`, `geth_statetest_run.log`,
  `geth_dump_run.log` — raw runner outputs.
- `g1_dump_test.go` — field-level dump harness (also in the geth clone
  at `tests/g1_dump_test.go`).
- `evm` — go-ethereum `evm` binary built from the pinned clone
  (rebuildable per README).
- `README.md` — full explanation + reproduction commands.
- `fixture_to_t8n.py` + `geth_t8n_class_b.log` — the attempted direct
  `evm t8n` replay (see residual gap).

## Reproduction (short form)

```bash
# fill (spec = t8n)
cd ~/workspace/g1-verify/clones/execution-specs
UV_PROJECT_ENVIRONMENT=$HOME/workspace/g1-verify/statetest/.venv \
  /tmp/uvtools/bin/uv run fill \
  tests/amsterdam/eip2780_reduce_intrinsic_tx_gas/test_g1_existing_empty_authority.py \
  --fork=Amsterdam --output=$HOME/workspace/g1-verify/statetest/fixtures --clean

# client runner (build once; GOTMPDIR must be on a large filesystem)
cd ~/workspace/g1-verify/clones/go-ethereum
GOTMPDIR=$HOME/workspace/g1-verify/statetest/gotmp TMPDIR=$GOTMPDIR \
  PATH=$HOME/workspace/g1-verify/tools/go/bin:$PATH \
  go build -o ~/workspace/g1-verify/statetest/evm ./cmd/evm
cd ~/workspace/g1-verify/statetest
F=fixtures/state_tests/for_amsterdam/amsterdam/eip2780_reduce_intrinsic_tx_gas/g1_existing_empty_authority
./evm statetest $F/authorization_existing_empty_authority.json   # FAIL on Geth (expected)

# spec runner
/tmp/uvtools/bin/uv run ethereum-spec-evm statetest $F/authorization_existing_empty_authority.json  # PASS
```
(uv was bootstrapped via `python3 -m venv /tmp/uvtools && /tmp/uvtools/bin/pip install uv`,
then `uv sync --frozen` with `UV_PROJECT_ENVIRONMENT` pointing at
`statetest/.venv`. Full details in README.md.)

## Residual gaps (stated plainly)

1. The filled JSON cannot display the 2D gas split (execution vs
   state) as separate numbers — no such field exists in the format.
   The state test proves the end-to-end consequence (root, receipt
   gasUsed, sender balance); attribution of the full 183,600 delta to
   the state dimension rests on the pre-existing isolated
   `set_delegation` measurements (spec 35,190 vs Geth 218,790 state
   gas, execution identical), which remain part of the report.
2. Class B is expressed with a storage-carrying empty account (the
   only way to make an empty leaf unambiguous in fixture loading; the
   same construction go-ethereum's own EIP-8037 tests use). A
   storage-less zero-balance genesis leaf is the same class under both
   implementations' existence/emptiness predicates, but no fixture
   layer was relied on to preserve one.
3. Direct `evm t8n` replay of the fixture was not completed: t8n runs
   a full block transition and demands the EIP-4788/2935/7002/7251
   system contracts in the alloc, which state tests omit by design.
   The equivalent client numbers were obtained through
   `tests.RunNoVerify` — the exact code path `evm statetest` executes
   — so this gap is presentational, not evidential.
4. No Kurtosis devnet was built (Docker is unavailable in this VM);
   the checkbox's "or" makes the state test sufficient on its own
   terms.
