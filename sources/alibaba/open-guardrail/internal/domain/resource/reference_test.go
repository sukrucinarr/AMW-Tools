package resource

import (
	"strings"
	"testing"
)

func TestRunReferenceUsesIdentifierValidation(t *testing.T) {
	for _, tc := range []struct {
		name string
		ref  RunReference
	}{
		{name: "invalid kind", ref: RunReference{Kind: "Release", ID: "release-1"}},
		{name: "empty ID", ref: RunReference{Kind: "release"}},
		{name: "ID control", ref: RunReference{Kind: "release", ID: "release\n1"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if tc.ref.Valid() {
				t.Fatal("invalid reference accepted")
			}
		})
	}
}

func TestValidRunReferencesLimitAndDuplicate(t *testing.T) {
	refs := make([]RunReference, MaxResources)
	for i := range refs {
		refs[i] = RunReference{Kind: "release", ID: strings.Repeat("a", i+1)}
	}
	if !ValidRunReferences(refs) {
		t.Fatal("100 distinct references rejected")
	}
	if ValidRunReferences(append(refs, RunReference{Kind: "release", ID: "extra"})) {
		t.Fatal("more than 100 references accepted")
	}
	refs[1].ID = refs[0].ID
	if ValidRunReferences(refs) {
		t.Fatal("duplicate kind and ID accepted")
	}
}
