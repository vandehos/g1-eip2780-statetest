package tests

// G-1 evidence dump (not part of the upstream test suite): loads the
// filled EEST state-test fixtures listed in the G1_FIXTURES env var
// (comma-separated paths), executes each subtest through the same
// RunNoVerify path `evm statetest` uses, and prints the resulting
// gasUsed, post-state root, and the sender/authority account fields, so
// the client's actual outcome can be compared field-by-field with the
// fixture's expected post-state.

import (
	"encoding/json"
	"math/big"
	"os"
	"strings"
	"testing"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/rawdb"
	"github.com/ethereum/go-ethereum/core/vm"
)

type g1FixtureProbe struct {
	Transaction struct {
		Sender            common.Address `json:"sender"`
		AuthorizationList []struct {
			Signer common.Address `json:"signer"`
		} `json:"authorizationList"`
	} `json:"transaction"`
	Post map[string][]struct {
		Hash    common.Hash `json:"hash"`
		Receipt struct {
			CumulativeGasUsed string `json:"cumulativeGasUsed"`
		} `json:"receipt"`
	} `json:"post"`
}

func TestG1Dump(t *testing.T) {
	paths := os.Getenv("G1_FIXTURES")
	if paths == "" {
		t.Skip("G1_FIXTURES not set")
	}
	for _, path := range strings.Split(paths, ",") {
		blob, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		var probes map[string]g1FixtureProbe
		if err := json.Unmarshal(blob, &probes); err != nil {
			t.Fatal(err)
		}
		var testsMap map[string]StateTest
		if err := json.Unmarshal(blob, &testsMap); err != nil {
			t.Fatal(err)
		}
		for name, probe := range probes {
			st := testsMap[name]
			sender := probe.Transaction.Sender
			authority := probe.Transaction.AuthorizationList[0].Signer
			for _, sub := range st.Subtests() {
				state, root, gasUsed, err := st.RunNoVerify(sub, vm.Config{}, false, rawdb.HashScheme)
				if err != nil {
					t.Fatalf("%s: run: %v", name, err)
				}
				want := probe.Post[sub.Fork][sub.Index]
				wantGas, _ := new(big.Int).SetString(want.Receipt.CumulativeGasUsed[2:], 16)
				db := state.StateDB
				t.Logf("fixture %s", path)
				t.Logf("  test      %s", name)
				t.Logf("  fork      %s index %d", sub.Fork, sub.Index)
				t.Logf("  gasUsed   geth=%d fixture=%d diff=%d", gasUsed, wantGas, int64(gasUsed)-wantGas.Int64())
				t.Logf("  postRoot  geth=%x fixture=%x match=%v", root, want.Hash, root == want.Hash)
				t.Logf("  sender    %s balance=%s nonce=%d", sender, db.GetBalance(sender), db.GetNonce(sender))
				t.Logf("  authority %s nonce=%d code=%x storage0=%x", authority, db.GetNonce(authority), db.GetCode(authority), db.GetState(authority, common.Hash{}))
				state.Close()
			}
		}
	}
}
