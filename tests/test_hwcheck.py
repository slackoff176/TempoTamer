from suno2daw import hwcheck


def test_detect_and_tiers():
    hw = hwcheck.detect()
    assert hw.cores >= 1 and hw.ram_gb > 0
    assert hwcheck.allows("basic", hw)
    weak = hwcheck.Hardware(ram_gb=8, vram_gb=0)
    strong = hwcheck.Hardware(ram_gb=32, vram_gb=8, gpu="NVIDIA GeForce RTX 4060 Ti")
    assert not hwcheck.allows("ai_restore", weak) and "N 卡" in hwcheck.why_not("ai_restore", weak)
    assert hwcheck.allows("ai_restore", strong) and hwcheck.why_not("ai_restore", strong) == ""
    assert any(k == "可用等级" for k, _ in hwcheck.summary(weak))
