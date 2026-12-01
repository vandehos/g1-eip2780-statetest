#!/usr/bin/env python3
"""
Convert one filled GeneralStateTest fixture (EEST format) into the three
input files go-ethereum's `evm t8n` expects (alloc / txs / env), so the
exact same transition can be replayed through the local Geth build and
its actual post-state compared with the fixture's expected post-state.

Usage: fixture_to_t8n.py <fixture.json> <outdir>
Writes <outdir>/alloc.json, <outdir>/txs.json, <outdir>/env.json.
"""

import json
import sys
from pathlib import Path


def main() -> None:
    fixture_path, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    outdir.mkdir(parents=True, exist_ok=True)
    data = json.loads(fixture_path.read_text())
    (name, test), = data.items()
    print(f"test: {name}")

    # alloc: fixture `pre` is already in t8n alloc shape.
    (outdir / "alloc.json").write_text(json.dumps(test["pre"], indent=1))

    def canon(value):
        """Canonicalise hex quantities (t8n rejects leading zeros)."""
        if isinstance(value, str) and value.startswith("0x"):
            try:
                return hex(int(value, 16))
            except ValueError:
                return value
        if isinstance(value, dict):
            return {k: canon(v) for k, v in value.items()}
        if isinstance(value, list):
            return [canon(v) for v in value]
        return value

    # The signed transaction JSON lives in the blockchain-test flavour of
    # the same fixture (the state-test flavour omits the sender signature,
    # which t8n requires). Locate it by path transformation.
    bc_path = Path(
        str(fixture_path).replace(
            "/state_tests/", "/blockchain_tests/"
        )
    )
    bc_data = json.loads(bc_path.read_text())
    (bc_test,) = bc_data.values()
    signed_tx = bc_test["blocks"][0]["transactions"][0]
    tx = canon(dict(signed_tx))
    # State-test transactions index scalar fields by arrays; t8n wants
    # the plain transaction. Take index 0 of each indexed field.
    for field in ("gasLimit", "value", "data"):
        if isinstance(tx.get(field), list):
            tx[field] = tx[field][0]
    if isinstance(tx.get("accessLists"), list):
        tx["accessList"] = tx["accessLists"][0]
        del tx["accessLists"]
    # t8n's transaction JSON uses `gas` / `input` field names.
    if "gasLimit" in tx:
        tx["gas"] = tx.pop("gasLimit")
    if "data" in tx:
        tx["input"] = tx.pop("data")
    # gasPrice is a required field in t8n's transaction JSON decoder.
    tx["gasPrice"] = tx["maxFeePerGas"]
    # Strip fields t8n rejects.
    tx.pop("sender", None)
    tx.pop("secretKey", None)
    tx["authorizationList"] = [
        {k: v for k, v in auth.items() if k in ("chainId", "address", "nonce", "yParity", "r", "s")}
        for auth in tx.get("authorizationList", [])
    ]
    (outdir / "txs.json").write_text(json.dumps([tx], indent=1))

    env = dict(test["env"])
    # t8n's env decoder requires the withdrawals list post-Shanghai; the
    # state-test env omits it because there are none.
    env.setdefault("withdrawals", [])
    # Same story for the Cancun parent beacon block root (zero in the
    # state-test environment).
    env.setdefault(
        "parentBeaconBlockRoot",
        "0x0000000000000000000000000000000000000000000000000000000000000000",
    )
    (outdir / "env.json").write_text(json.dumps(env, indent=1))
    print(f"wrote alloc/txs/env to {outdir}")


if __name__ == "__main__":
    main()
