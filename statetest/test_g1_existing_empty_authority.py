"""
G-1 regression test: EIP-7702 authorization whose authority leaf exists
but is EIP-161-empty must NOT pay the NEW_ACCOUNT state-gas charge.

Finding G-1 (prepared for the Ethereum Foundation Bug Bounty Program):
go-ethereum @ 6fe8b63d41be9218808adb9b25d6b21c55b37b54 charges the
NEW_ACCOUNT state-gas cost (120 * 1530 = 183,600) in the Amsterdam branch
of `applyAuthorization` (core/state_transition.go:1216) whenever
`st.state.Empty(authority)` (EIP-161 emptiness) instead of only when the
account leaf does not exist. The execution specification
(ethereum/execution-specs @ 8f042c81, Amsterdam `set_delegation`) charges
NEW_ACCOUNT only when `account_exists` (pure leaf presence) is false, as
normatively stated by EIP-2780 ("if the authority account does not
already exist, charge STATE_BYTES_PER_NEW_ACCOUNT x CPSB") and as
implemented by Besu, Erigon, Ethrex and evm2/Reth.

These state tests encode the SPECIFICATION behaviour for three authority
classes, in one set-code transaction each:

- A (no leaf): the authority has no account leaf in the pre-state.
  NEW_ACCOUNT + AUTH_BASE state gas is due (218,790 total state gas in
  the isolated set_delegation measurement of the original report).
- B (leaf exists, EIP-161-empty): the authority's leaf exists (it
  carries one storage slot, the standard way to materialise such a leaf
  in a fixture) with nonce 0, balance 0 and no code. Only AUTH_BASE is
  due (35,190). go-ethereum charges 218,790 here: the sender's post
  balance in a client run differs by 183,600 * gas_price and the
  post-state root mismatches this fixture.
- C (leaf exists, non-empty): balance 1 wei. Only AUTH_BASE is due
  (35,190); all implementations agree.

The official EIP-2780 helpers in this directory cannot express class B
(`build_authorization` asserts "An existing account must have non-zero
balance" for existing-account actions), which is why this test builds
its scenario directly.
"""

import pytest
from execution_testing import (
    Account,
    Alloc,
    AuthorizationTuple,
    Op,
    StateTestFiller,
    Transaction,
)

from ...prague.eip7702_set_code_tx.spec import Spec as Spec7702
from .spec import ref_spec_2780

REFERENCE_SPEC_GIT_PATH = ref_spec_2780.git_path
REFERENCE_SPEC_VERSION = ref_spec_2780.version

pytestmark = pytest.mark.valid_from("Amsterdam")

# One storage slot used to materialise the class-B authority's leaf.
AUTHORITY_STORAGE = {0: 1}


def test_authorization_no_leaf_authority(
    pre: Alloc,
    state_test: StateTestFiller,
) -> None:
    """Class A: authority has no leaf; NEW_ACCOUNT + AUTH_BASE due."""
    sender = pre.fund_eoa()
    target = pre.deploy_contract(code=Op.STOP)
    recipient = pre.deploy_contract(code=Op.STOP)
    authority = pre.fund_eoa(amount=0)

    tx = Transaction(
        sender=sender,
        to=recipient,
        value=0,
        gas_limit=500_000,
        authorization_list=[
            AuthorizationTuple(
                address=target,
                nonce=0,
                signer=authority,
                creates_account=True,
            )
        ],
    )

    post = {
        authority: Account(
            nonce=1,
            balance=0,
            code=Spec7702.delegation_designation(target),
        ),
    }

    state_test(pre=pre, tx=tx, post=post)


@pytest.mark.pre_alloc_mutable
def test_authorization_existing_empty_authority(
    pre: Alloc,
    state_test: StateTestFiller,
) -> None:
    """
    Class B (the G-1 discriminator): the authority's leaf exists but the
    account is EIP-161-empty (nonce 0, balance 0, no code). Per the spec
    only AUTH_BASE state gas is due; the NEW_ACCOUNT charge must not be
    applied because the account already exists.
    """
    sender = pre.fund_eoa()
    target = pre.deploy_contract(code=Op.STOP)
    recipient = pre.deploy_contract(code=Op.STOP)
    authority = pre.fund_eoa(amount=0)

    # Materialise the authority's leaf in the pre-state while keeping the
    # account EIP-161-empty: a single storage slot. EIP-161 emptiness
    # (nonce = balance = code = 0) does not consider storage, and
    # `account_exists` in the spec is pure leaf presence.
    pre[authority] = Account(
        nonce=0,
        balance=0,
        code=b"",
        storage=AUTHORITY_STORAGE,
    )

    tx = Transaction(
        sender=sender,
        to=recipient,
        value=0,
        gas_limit=500_000,
        authorization_list=[
            AuthorizationTuple(
                address=target,
                nonce=0,
                signer=authority,
                creates_account=False,
            )
        ],
    )

    post = {
        authority: Account(
            nonce=1,
            balance=0,
            code=Spec7702.delegation_designation(target),
            storage=AUTHORITY_STORAGE,
        ),
    }

    state_test(pre=pre, tx=tx, post=post)


def test_authorization_existing_funded_authority(
    pre: Alloc,
    state_test: StateTestFiller,
) -> None:
    """Class C (control): authority leaf exists with balance 1 wei."""
    sender = pre.fund_eoa()
    target = pre.deploy_contract(code=Op.STOP)
    recipient = pre.deploy_contract(code=Op.STOP)
    authority = pre.fund_eoa(amount=1)

    tx = Transaction(
        sender=sender,
        to=recipient,
        value=0,
        gas_limit=500_000,
        authorization_list=[
            AuthorizationTuple(
                address=target,
                nonce=0,
                signer=authority,
                creates_account=False,
            )
        ],
    )

    post = {
        authority: Account(
            nonce=1,
            balance=1,
            code=Spec7702.delegation_designation(target),
        ),
    }

    state_test(pre=pre, tx=tx, post=post)
