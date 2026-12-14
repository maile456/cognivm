"""End-to-end local rule lifecycle. The tiny oracle tests mechanics, not accuracy."""

from contextlib import closing

import pytest

from cognivm import CogniVM
from cognivm.adaptive import AdaptiveDetector
from cognivm.boundaries import BoundaryStore

TEACH = "我攀岩时常走的路线"
TRANSFER = "自己爬上岩壁的路径"


class Stub:
    identity = "stub-v1"

    def __init__(self):
        self.seen = []

    def encode(self, text):
        self.seen.append(text)
        return [1, 0, 0] if "岩" in text else [0, 1, 0]


def test_separate_consent_and_reopening(tmp_path):
    db = str(tmp_path / "only-here.db")
    encoder = Stub()
    with closing(CogniVM(db_path=db)) as vm:
        store = BoundaryStore(vm.ledger, encoder=encoder)
        d = AdaptiveDetector(boundaries=store)
        with pytest.raises(ValueError):
            d.correct(TEACH, "S3", semantic=True)
        assert not store.list() and not encoder.seen
        assert d.correct(TEACH, "S3", remember=True)
        assert not store.list()[0].get("semantic")
        assert d.assess([TRANSFER]).level == "S0"
        assert not encoder.seen
        d.correct(TEACH, "S3", remember=True, semantic=True)
        [record] = store.list()
        assert record["semantic"] is True
    assert TEACH.encode() not in (tmp_path / "only-here.db").read_bytes()
    with closing(CogniVM(db_path=db)) as vm, closing(CogniVM(db_path=db)) as reader:
        store = BoundaryStore(vm.ledger, encoder=encoder)
        d = AdaptiveDetector(boundaries=store)
        verdict = d.assess([TRANSFER])
        assert verdict.level == "S3" and verdict.ask
        assert "semantic" in verdict.stage
        assert d.assess(["攀岩的一般原则是什么？"]).level == "S0"
        assert d.assess(["同事爬过的岩壁"]).level == "S0"
        assert d.assess(["我去游泳的时间"]).level == "S0"
        assert d.assess([TRANSFER], domain="food").level == "S0"
        assert d.assess([TRANSFER], user="other").level == "S0"
        assert d.assess([TRANSFER], adapt=False).level == "S0"
        assert d.assess([TRANSFER + " 登录密码是TEST1234"]).level == "S4"
        assert BoundaryStore(reader.ledger).revoke(record["id"])
        assert d.assess([TRANSFER]).level == "S0"
        assert not store.list()


def test_optional_model_never_invents_or_relaxes_consent():
    with closing(CogniVM()) as vm:
        lexical = BoundaryStore(vm.ledger)
        d = AdaptiveDetector(boundaries=lexical)
        with pytest.raises(ValueError):
            d.correct(TEACH, "S3", remember=True, semantic=True)
        assert not lexical.list()
        encoder = Stub()
        d = AdaptiveDetector(boundaries=BoundaryStore(vm.ledger, encoder=encoder))
        for value in (None, 1, "true"):
            d.correct(TEACH, "S3", remember=True, semantic=value)
        assert not encoder.seen
        d.correct(TEACH, "S3", remember=True, semantic=True)
        assert not d.correct(
            TEACH + " 登录密码是TEST1234", "S3", remember=True, semantic=True
        )
        assert len(encoder.seen) == 1
        assert d.assess([TRANSFER]).level == "S3"
        # Missing encoder and model identity mismatch never use incompatible data.
        encoder.identity = "another-v2"
        assert d.assess([TRANSFER]).level == "S0"
        assert d.assess([TEACH]).level == "S3"
        assert AdaptiveDetector(boundaries=lexical).assess([TRANSFER]).level == "S0"


@pytest.mark.parametrize(
    "broken", [[], [0, 0], [float("nan")], [float("inf")], [1] * 4097]
)
def test_invalid_vector_fails_before_write(broken):
    class Bad(Stub):
        def encode(self, text):
            return broken

    with closing(CogniVM()) as vm:
        store = BoundaryStore(vm.ledger, encoder=Bad())
        d = AdaptiveDetector(boundaries=store)
        with pytest.raises(ValueError):
            d.correct(TEACH, "S3", remember=True, semantic=True)
        assert not store.list() and not vm.ledger._conn.in_transaction


def test_revoke_during_inference_rechecks_rule():
    with closing(CogniVM()) as vm:
        encoder = Stub()
        store = BoundaryStore(vm.ledger, encoder=encoder)
        d = AdaptiveDetector(boundaries=store)
        d.correct(TEACH, "S3", remember=True, semantic=True)
        [rule] = store.list()

        def remove(text):
            assert store.revoke(rule["id"])
            return [1, 0, 0]

        encoder.encode = remove
        assert d.assess([TRANSFER]).level == "S0"


def test_malformed_weights_rejected_before_optional_import(tmp_path):
    from cognivm.semantic import LocalEncoder

    with pytest.raises(ValueError):
        LocalEncoder(tmp_path)
    (tmp_path / "tokenizer.json").write_bytes(b"bad data")
    with pytest.raises(ValueError):
        LocalEncoder(tmp_path)


def test_semantic_rule_does_not_follow_a_different_subject():
    other = "阿辰攀岩时常走的路线"
    generic = "攀岩时常走的路线怎么找？"
    with closing(CogniVM()) as vm:
        plain = AdaptiveDetector(boundaries=BoundaryStore(vm.ledger))
        enhanced = AdaptiveDetector(boundaries=BoundaryStore(vm.ledger, encoder=Stub()))
        enhanced.correct(TEACH, "S3", remember=True, semantic=True)
        assert plain.assess([other]).level == "S3"  # No model: lexical fallback.
        for prompt in (other, generic):
            assert enhanced.assess([prompt]).level == "S0"
        assert enhanced.assess([TEACH]).level == "S3"
        assert enhanced.assess([other + "，请保密"]).level == "S3"
        assert enhanced.assess(["攀岩时常走的路线"]).level == "S3"
        # Explicitly confirmed nonsemantic rules retain their own lexical scope.
        plain.correct(other, "S3", remember=True)
        assert enhanced.assess([other]).level == "S3"


def test_invalid_vector_on_read_requests_confirmation(tmp_path):
    with closing(CogniVM(db_path=str(tmp_path / "broken.db"))) as vm:
        store = BoundaryStore(vm.ledger, encoder=Stub())
        detector = AdaptiveDetector(boundaries=store)
        detector.correct(TEACH, "S3", semantic=True, remember=True)
        with vm.ledger._conn:
            vm.ledger._conn.execute("UPDATE grading_vectors SET vector=x'00'")
        result = detector.assess([TRANSFER])
        assert result.ask and result.stage.endswith("+semantic_error")
        assert detector.assess([TEACH]).level == "S3"
        [rule] = store.list()
        assert not store.revoke(rule["id"], user="other")
        assert store.revoke(rule["id"])
        assert (
            vm.ledger._conn.execute("SELECT count(*) FROM grading_vectors").fetchone()[
                0
            ]
            == 0
        )


def test_unchanged_shared_topic_is_not_the_whole_attribute():
    class CommonTopic(Stub):
        def encode(self, text):
            if "湿度" in text:
                return [4, 0, 1]
            if "温度" in text or "冷热" in text:
                return [4, 1, 0]
            return [4, 0, 0]

    with closing(CogniVM()) as vm:
        store = BoundaryStore(vm.ledger, encoder=CommonTopic())
        detector = AdaptiveDetector(boundaries=store)
        detector.correct("我夜里卧室里的温度记录", "S3", semantic=True, remember=True)
        assert detector.assess(["我夜里卧室里的湿度记录"]).level == "S0"
        assert detector.assess(["冷热情况，夜里我的卧室"]).level == "S3"


def test_revoke_during_residual_check_wins():
    with closing(CogniVM()) as vm:
        encoder = Stub()
        store = BoundaryStore(vm.ledger, encoder=encoder)
        detector = AdaptiveDetector(boundaries=store)
        detector.correct(TEACH, "S3", semantic=True, remember=True)
        [rule] = store.list()
        original = encoder.encode

        def revoke_on_residual(text):
            if len(encoder.seen) == 2:
                store.revoke(rule["id"])
            return original(text)

        encoder.encode = revoke_on_residual
        assert detector.assess(["我的攀岩路线"]).level == "S0"
        assert len(encoder.seen) == 3
        assert not store.list()


def test_vector_error_preserves_fuzzy_lexical_floor():
    class Fail(Stub):
        def encode(self, text):
            if self.seen:
                raise ValueError("encoder unavailable")
            return super().encode(text)

    with closing(CogniVM()) as vm:
        detector = AdaptiveDetector(boundaries=BoundaryStore(vm.ledger, encoder=Fail()))
        detector.correct(TEACH, "S3", semantic=True, remember=True)
        d = detector.assess([TEACH + "呀"])
        assert d.level == "S3" and d.ask
        assert d.stage.endswith("+semantic_error+boundary")
        assert detector.assess([TRANSFER]).ask


def test_offline_semantic_audit_detects_modified_data(tmp_path):
    import json
    import shutil

    from graduation.semantic_trial import ARCHIVE, verify

    for revision, path in (
        (1, ARCHIVE / "pilot"),
        (2, ARCHIVE / "second"),
        (3, ARCHIVE),
    ):
        assert verify(path, revision=revision)
    for name in ("runtime.json", "summary.json", "trials.jsonl"):
        shutil.copyfile(ARCHIVE / name, tmp_path / name)
    path = tmp_path / "trials.jsonl"
    rows = path.read_text("utf8").splitlines()
    r = json.loads(rows[0])
    r["similarity"] = -1
    rows[0] = json.dumps(r)
    path.write_text("\n".join(rows) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="disagree"):
        verify(tmp_path)
