// Command extract emits one JSON line per flat Go source directory in argument
// order. The candidate package is parsed and type-checked, never executed.
// Imports must be available from the local standard library.
package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/build"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"
)

type fragment struct {
	ID   string `json:"id"`
	File string `json:"file"`
	Body string `json:"body"`
}

type test struct {
	fragment
	Calls []string `json:"calls"`
}

type snapshot struct {
	Defs  []fragment `json:"defs"`
	Tests []test     `json:"tests"`
}

// External standard-library tests import the source under inspection,
// including its export_test.go, rather than an installed copy.
type testImporter struct {
	types.Importer
	local *types.Package
}

func (i testImporter) Import(path string) (*types.Package, error) {
	if path == i.local.Path() {
		return i.local, nil
	}
	return i.Importer.Import(path)
}

func isTest(fn *types.Func) bool {
	suffix, ok := strings.CutPrefix(fn.Name(), "Test")
	first, _ := utf8.DecodeRuneInString(suffix)
	sig := fn.Signature()
	if !ok || unicode.IsLower(first) || sig.Recv() != nil || sig.TypeParams().Len() != 0 ||
		sig.Results().Len() != 0 || sig.Params().Len() != 1 {
		return false
	}
	ptr, ok := types.Unalias(sig.Params().At(0).Type()).(*types.Pointer)
	if !ok {
		return false
	}
	n, ok := types.Unalias(ptr.Elem()).(*types.Named)
	return ok && n.Obj().Pkg() != nil && n.Obj().Pkg().Path() == "testing" && n.Obj().Name() == "T"
}

func symbol(fn *types.Func) string {
	if recv := fn.Signature().Recv(); recv != nil {
		t := types.Unalias(recv.Type())
		if ptr, ok := t.(*types.Pointer); ok {
			t = types.Unalias(ptr.Elem())
		}
		return t.(*types.Named).Obj().Name() + "." + fn.Name()
	}
	return fn.Name()
}

// Count syntactic calls anywhere in the test, including nested subtests.
// A variable holding a function, or dynamic interface dispatch, is not an
// edge to a concrete definition. Strip explicit generic type arguments.
func calls(body *ast.BlockStmt, uses map[*ast.Ident]types.Object, ids map[*types.Func]string) []string {
	hits := make(map[string]bool)
	ast.Inspect(body, func(n ast.Node) bool {
		call, ok := n.(*ast.CallExpr)
		if !ok {
			return true
		}
		f := ast.Unparen(call.Fun)
		switch v := f.(type) {
		case *ast.IndexExpr:
			f = ast.Unparen(v.X)
		case *ast.IndexListExpr:
			f = ast.Unparen(v.X)
		}
		if v, ok := f.(*ast.SelectorExpr); ok {
			f = v.Sel
		}
		id, _ := f.(*ast.Ident)
		if fn, ok := uses[id].(*types.Func); ok {
			if key, ok := ids[fn.Origin()]; ok {
				hits[key] = true
			}
		}
		return true
	})
	return slices.Sorted(maps.Keys(hits))
}

func extract(dir string, deps types.Importer) (*snapshot, error) {
	dir, err := filepath.Abs(dir)
	if err != nil {
		return nil, err
	}
	p, err := build.ImportDir(dir, 0)
	if err != nil {
		return nil, err
	}
	if len(p.CgoFiles) != 0 || (len(p.XTestGoFiles) != 0 && p.ImportPath == ".") {
		return nil, fmt.Errorf("requires pure Go and a known import path for external tests")
	}
	fset := token.NewFileSet()
	info := types.Info{Defs: map[*ast.Ident]types.Object{}, Uses: map[*ast.Ident]types.Object{}}
	src := map[string]string{}
	check := func(path string, names []string, imp types.Importer) (*types.Package, []*ast.File, error) {
		var files []*ast.File
		for _, name := range names {
			raw, err := os.ReadFile(filepath.Join(dir, name))
			if err != nil {
				return nil, nil, err
			}
			src[name] = strings.ReplaceAll(string(raw), "\r\n", "\n")
			f, err := parser.ParseFile(fset, name, src[name], parser.SkipObjectResolution)
			if err != nil {
				return nil, nil, err
			}
			files = append(files, f)
		}
		conf := types.Config{Importer: imp}
		pkg, err := conf.Check(path, fset, files, &info)
		return pkg, files, err
	}
	local, files, err := check(p.ImportPath, slices.Concat(p.GoFiles, p.TestGoFiles), deps)
	if err != nil {
		return nil, err
	}
	if len(p.XTestGoFiles) != 0 {
		_, ext, err := check(p.ImportPath+"_test", p.XTestGoFiles, testImporter{deps, local})
		if err != nil {
			return nil, err
		}
		files = append(files, ext...)
	}

	out := &snapshot{Defs: []fragment{}, Tests: []test{}}
	ids := map[*types.Func]string{}
	tests := map[string]bool{}
	// Production files precede both kinds of tests, so all IDs are known
	// before examining any test declaration.
	for _, f := range files {
		source := fset.File(f.Pos())
		name := source.Name()
		for _, d := range f.Decls {
			decl, ok := d.(*ast.FuncDecl)
			if !ok || decl.Body == nil || decl.Name.Name == "_" {
				continue
			}
			fn := info.Defs[decl.Name].(*types.Func)
			body := src[name][source.Offset(decl.Pos()):source.Offset(decl.End())]
			item := fragment{symbol(fn), name, body}
			if !strings.HasSuffix(name, "_test.go") {
				if item.ID != "init" {
					ids[fn] = item.ID
					out.Defs = append(out.Defs, item)
				}
				continue
			}
			if !isTest(fn) {
				continue
			}
			if tests[item.ID] {
				item.ID = f.Name.Name + "." + item.ID
			}
			tests[item.ID] = true
			edges := calls(decl.Body, info.Uses, ids)
			out.Tests = append(out.Tests, test{item, append([]string{}, edges...)})
		}
	}
	slices.SortFunc(out.Defs, func(a, b fragment) int { return strings.Compare(a.ID, b.ID) })
	slices.SortFunc(out.Tests, func(a, b test) int { return strings.Compare(a.ID, b.ID) })
	return out, nil
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: extract package-directory ...")
		os.Exit(2)
	}
	deps := importer.Default()
	enc := json.NewEncoder(os.Stdout)
	for _, dir := range os.Args[1:] {
		out, err := extract(dir, deps)
		if err == nil {
			err = enc.Encode(out)
		}
		if err != nil {
			fmt.Fprintf(os.Stderr, "%s: %v\n", dir, err)
			os.Exit(1)
		}
	}
}
