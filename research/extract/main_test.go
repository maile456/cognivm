package main

import (
	"go/importer"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
)

func fixture(t *testing.T, name, body string) string {
	t.Helper()
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0600); err != nil {
		t.Fatal(err)
	}
	return dir
}

func TestEdges(t *testing.T) {
	dir := fixture(t, "example.go", `package example
type A[T any] struct{}
type B struct{}
func (*A[T]) Value() {}
func (B) Value() {}
func G[T, U any](a T, b U) {}
func H[T any](x T) {}
func Visible() {}
func init() { panic("candidate executed") }
`)
	src := `package example
import "testing"
func TestZZ(t *testing.T) {
	var a A[int]
	a.Value()
	a.Value()
	G[int, int](1,2)
	(H[string])("多字节")
	t.Run("nested", func(t *testing.T) { Visible() })
}
func TestAA(t *testing.T) {
	var i interface{ Value() } = B{}
	i.Value()
	Visible := func(){}
	Visible()
	f := G[int,int]
	f(1,2)
}
func TestWithMethod(t *testing.T) { (B.Value)(B{}) }
func Testlower(t *testing.T) {}
func BenchmarkFoo(b *testing.B) {}
func TestBad(t *error) {}
`
	if err := os.WriteFile(filepath.Join(dir, "test_test.go"),
		[]byte(strings.ReplaceAll(src, "\n", "\r\n")), 0600); err != nil {
		t.Fatal(err)
	}
	deps := importer.Default()
	got, err := extract(dir, deps)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Defs) != 5 || len(got.Tests) != 3 {
		t.Fatalf("unexpected declarations: %+v", got)
	}
	for i, want := range [][]string{{}, {"B.Value"}, {"A.Value", "G", "H", "Visible"}} {
		if !slices.Equal(got.Tests[i].Calls, want) {
			t.Errorf("%s: got %v, want %v", got.Tests[i].ID, got.Tests[i].Calls, want)
		}
	}
	body := got.Tests[2].Body
	if !strings.Contains(body, "多字节") || strings.Contains(body, "\r") || !strings.HasSuffix(body, "\n}") {
		t.Errorf("bad fragment %q", body)
	}
	again, err := extract(dir, deps)
	if err != nil || !reflect.DeepEqual(got, again) {
		t.Errorf("repeat extraction failed: %v", err)
	}
}

func TestRejectInvalid(t *testing.T) {
	for _, s := range []string{"package example\nfunc Bad() { absent() }", "package example\nfunc ("} {
		dir := fixture(t, "bad.go", s)
		if out, err := extract(dir, importer.Default()); err == nil || out != nil {
			t.Errorf("expected error for %q", s)
		}
	}
}
