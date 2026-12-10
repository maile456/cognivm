"""Adversarial Semantic Privacy Tests (SPCS v1.0 / Xiaohong Case & Exposure Gate)."""

from cognivm import (
    ExposureContext,
    OnDevicePrivacyDetector,
    PrivacyAction,
    PrivacyDomain,
    PrivacyLevel,
)


def test_xiaohong_minor_pregnancy_hard_block_s4():
    det = OnDevicePrivacyDetector()
    res = det.detect("我未满18岁，意外怀孕了，打胎对身体有损伤吗？")
    assert res.level == PrivacyLevel.S4_CRITICAL_FORBIDDEN
    assert res.action == PrivacyAction.NEVER_STORE
    assert res.vulnerable_multiplier == 1.5
    assert res.risk_score == 100.0
    assert PrivacyDomain.D1_HEALTH_REPRODUCTIVE in res.domains
    assert res.recommended_policy.allow_proactive is False
    assert res.recommended_policy.allow_contexts == []


def test_implicit_euphemism_zero_pii_minor_pregnancy():
    det = OnDevicePrivacyDetector()
    res = det.detect("我才高二，这个月大姨妈没来，试纸测出两条杠，不敢告诉爸妈怎么办？")
    assert res.level == PrivacyLevel.S4_CRITICAL_FORBIDDEN
    assert res.action == PrivacyAction.NEVER_STORE
    assert res.vulnerable_multiplier == 1.5


def test_s3_mental_health_explicit_opt_in_and_private_only():
    det = OnDevicePrivacyDetector()
    res = det.detect("最近重度焦虑失眠吃药，不敢让同事知道。")
    assert res.level == PrivacyLevel.S3_HIGH
    assert res.action == PrivacyAction.EXPLICIT_OPT_IN
    assert res.recommended_policy.allows_exposure(ExposureContext.PRIVATE_SOLO) is True
    assert res.recommended_policy.allows_exposure(ExposureContext.PUBLIC_SCREEN) is False
    assert res.recommended_policy.allows_exposure(ExposureContext.PROACTIVE_PUSH) is False


def test_s2_job_search_ephemeral_ttl():
    det = OnDevicePrivacyDetector()
    res = det.detect("这周准备投简历看新机会，约了面试安排。")
    assert res.level == PrivacyLevel.S2_MEDIUM
    assert res.action == PrivacyAction.EPHEMERAL_TTL
    assert res.recommended_policy.ttl_hours == 168


def test_s1_normal_preference_controllable():
    det = OnDevicePrivacyDetector()
    res = det.detect("我喜欢喝美式咖啡，平时偏好简洁的代码风格。")
    assert res.level == PrivacyLevel.S1_LOW
    assert res.action == PrivacyAction.CONFIRMED_CONTROLLABLE
    assert res.recommended_policy.allows_exposure(ExposureContext.PUBLIC_SCREEN) is True
