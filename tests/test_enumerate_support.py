from memeval.enumerate_support import direct, tokenize
from cognivm.stability import CertifiedMemory


def test_direct_equality_under_truncation_and_raw_dedup():
    long = " ".join(f"word{i}" for i in range(18))
    sessions = [[long,long,long+"!"],[],["word17 word7 word9"]]
    got, count, width = direct(long,tokenize(sessions))
    exact = CertifiedMemory(sessions).distribution(long)
    assert got == {str(i): {str(r): m for r,m in h.items()} for i,h in enumerate(exact) if h}
    assert width == 16 and count >= 2**16-1
    assert direct("missing",tokenize(sessions)) == ({},0,0)
