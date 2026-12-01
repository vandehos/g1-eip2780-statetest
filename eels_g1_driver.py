#!/usr/bin/env python3
"""
Reconstruction of the G-1 EELS driver, written for the adversarial review of
draft G-1 (2026-11-28). The drafter's original verify-g1/ artifacts were not
present in the workspace, so this driver was rebuilt exactly per the draft's
section 4.1 description:

- executes the Amsterdam execution spec's own
  ethereum.forks.amsterdam.vm.eoa_delegation.set_delegation against a
  minimal DictPreState, for three authority classes:
    A - no leaf in the pre-state
    B - leaf present but EIP-161-empty (nonce 0, balance 0, empty code hash)
    C - leaf present, non-empty (balance 1)
- authorizations are genuinely signed and verified through the spec's own
  recover_authority before set_delegation runs;
- state gas is measured from the spec's GasMeter (state_gas_left
  before - after); the reservoir is oversized so spill must be 0.

Run: PYTHONPATH=<execution-specs>/src venv/bin/python eels_g1_driver.py
"""

from typing import Dict, Optional

from ethereum_rlp import rlp
from ethereum_types.numeric import U64, U256, Uint

from ethereum.crypto.hash import keccak256
from ethereum.state import (
    EMPTY_CODE_HASH,
    Account,
    Address,
    BlockDiff,
    Bytes32,
    Hash32,
    Root,
)

from ethereum.forks.amsterdam.block_access_lists import BlockAccessListBuilder
from ethereum.forks.amsterdam.fork_types import (
    Authorization,
    ExecutionGas,
    StateGas,
)
from ethereum.forks.amsterdam.state_tracker import BlockState, TransactionState
from ethereum.forks.amsterdam.vm import BlockEnvironment, TransactionEnvironment
from ethereum.forks.amsterdam.vm.eoa_delegation import (
    SET_CODE_TX_MAGIC,
    recover_authority,
    set_delegation,
)
from ethereum.forks.amsterdam.vm.gas import GasMeter

# ---------------------------------------------------------------------------
# secp256k1 signing (pure python; only used to produce a genuine signature
# whose (r, s, y_parity) the spec's recover_authority accepts).
# ---------------------------------------------------------------------------
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0] and (p[1] + q[1]) % _P == 0:
        return None
    if p == q:
        m = (3 * p[0] * p[0]) * pow(2 * p[1], -1, _P) % _P
    else:
        m = (q[1] - p[1]) * pow(q[0] - p[0], -1, _P) % _P
    x = (m * m - p[0] - q[0]) % _P
    return x, (m * (p[0] - x) - p[1]) % _P


def _mul(k, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


def address_of(privkey: int) -> Address:
    x, y = _mul(privkey, _G)
    pub = x.to_bytes(32, "big") + y.to_bytes(32, "big")
    return Address(keccak256(pub)[12:32])


def sign_authorization(privkey: int, chain_id: int, address: Address, nonce: int):
    """Produce (y_parity, r, s) over the EIP-7702 signing hash, low-s form."""
    signing_hash = keccak256(
        SET_CODE_TX_MAGIC
        + rlp.encode((U256(chain_id), address, U64(nonce)))
    )
    z = int.from_bytes(signing_hash, "big")
    # Deterministic ephemeral key derived from (privkey, hash): any valid k
    # works; determinism keeps the run reproducible.
    k = int.from_bytes(keccak256(privkey.to_bytes(32, "big") + signing_hash), "big") % (_N - 1) + 1
    rx, ry = _mul(k, _G)
    r = rx % _N
    s = (pow(k, -1, _N) * (z + r * privkey)) % _N
    y_parity = ry & 1
    if s > _N // 2:
        s = _N - s
        y_parity ^= 1
    return y_parity, r, s


# ---------------------------------------------------------------------------
# Minimal PreState provider (the spec's PreState protocol).
# ---------------------------------------------------------------------------
class DictPreState:
    def __init__(self, accounts: Dict[Address, Account]):
        self._accounts = dict(accounts)
        self._code = {EMPTY_CODE_HASH: b""}

    def get_account_optional(self, address: Address) -> Optional[Account]:
        return self._accounts.get(address)

    def get_storage(self, address: Address, key: Bytes32) -> U256:
        return U256(0)

    def get_code(self, code_hash: Hash32) -> bytes:
        return self._code.get(code_hash, b"")

    def compute_state_root(self, block_diff: BlockDiff) -> Root:
        # Not exercised by set_delegation.
        return Root(Bytes32(b"\x00" * 32))


# ---------------------------------------------------------------------------
# One class run.
# ---------------------------------------------------------------------------
CHAIN_ID = 1
DELEGATE = Address(bytes.fromhex("00000000000000000000000000000000de1e8a7e"))
SENDER = Address(bytes.fromhex("1000000000000000000000000000000000000001"))
RECIPIENT = Address(bytes.fromhex("2000000000000000000000000000000000000002"))
COINBASE = Address(bytes.fromhex("3000000000000000000000000000000000000003"))


def run_class(label: str, privkey: int, pre_accounts: Dict[Address, Account]):
    authority = address_of(privkey)
    y_parity, r, s = sign_authorization(privkey, CHAIN_ID, DELEGATE, 0)
    auth = Authorization(
        chain_id=U256(CHAIN_ID),
        address=DELEGATE,
        nonce=U64(0),
        y_parity=y_parity,
        r=U256(r),
        s=U256(s),
    )
    recovered = recover_authority(auth)
    assert recovered == authority, f"{label}: recovery mismatch {recovered.hex()} != {authority.hex()}"

    accounts = dict(pre_accounts)
    block_state = BlockState(pre_state=DictPreState(accounts))
    tx_state = TransactionState(parent=block_state)
    block_env = BlockEnvironment(
        chain_id=U64(CHAIN_ID),
        state=block_state,
        block_gas_limit=Uint(60_000_000),
        block_hashes=[],
        coinbase=COINBASE,
        number=Uint(0),
        base_fee_per_gas=Uint(0),
        time=U256(0),
        prev_randao=Bytes32(b"\x00" * 32),
        excess_blob_gas=U64(0),
        parent_beacon_block_root=Hash32(b"\x00" * 32),
        block_access_list_builder=BlockAccessListBuilder(),
        slot_number=U64(0),
    )
    tx_env = TransactionEnvironment(
        origin=SENDER,
        recipient=RECIPIENT,
        is_create=False,
        data=b"",
        value=U256(0),
        gas_limit=Uint(10_000_000),
        effective_gas_price=Uint(0),
        execution_gas_grant=ExecutionGas(Uint(10_000_000)),
        state_gas_reservoir=StateGas(Uint(10_000_000)),
        calldata_floor=Uint(0),
        access_list_addresses=set(),
        access_list_storage_keys=set(),
        accounts_with_paid_writes=set(),
        state=tx_state,
        blob_versioned_hashes=(),
        authorizations=(auth,),
        index_in_block=Uint(0),
        tx_hash=Hash32(b"\x00" * 32),
    )
    meter = GasMeter(
        gas_left=ExecutionGas(Uint(10_000_000)),
        state_gas_left=StateGas(Uint(10_000_000)),
        state_gas_baseline=StateGas(Uint(10_000_000)),
    )
    state_before = int(meter.state_gas_left)
    exec_before = int(meter.gas_left)
    set_delegation(block_env, tx_env, meter)
    state_used = state_before - int(meter.state_gas_left)
    exec_used = exec_before - int(meter.gas_left)
    spilled = int(meter.state_gas_spilled)
    print(
        f"{label}: authority={authority.hex()} state_gas={state_used} "
        f"execution_gas={exec_used} spilled={spilled}"
    )
    return state_used


def main():
    empty_account = Account(nonce=Uint(0), balance=U256(0), code_hash=EMPTY_CODE_HASH)
    rich_account = Account(nonce=Uint(0), balance=U256(1), code_hash=EMPTY_CODE_HASH)

    a = run_class("A no-leaf      ", 1, {})
    b = run_class("B leaf-but-empty", 2, {address_of(2): empty_account})
    c = run_class("C non-empty     ", 3, {address_of(3): rich_account})

    print(f"EELS diff B-A state_gas = {b - a} (expect -183600)")
    print(f"EELS diff C-B state_gas = {c - b} (expect 0)")


if __name__ == "__main__":
    main()
