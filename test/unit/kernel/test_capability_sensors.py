"""CapabilitySensorRegistry — capability별 sensor dispatch (PLAN_38 F-D-4). DB 불요 단위.

resolve(capability)가 매핑된 결정적 sensor를 내고, 미매핑은 None(호출자 fallback)을 낸다.
각 sensor의 Observation 신호가 정책 게이트 kind를 결정한다(propose=승인, read/notify(R1)=sync).
"""

from src.domain.interfaces.ports import Observation, SensorPort
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from test.builders import make_identity


def test_registry_maps_known_capabilities():
    reg = CapabilitySensorRegistry()
    for cap in ("mon03", "exe01", "peo01", "peo02"):
        sensor = reg.resolve(cap)
        assert isinstance(sensor, SensorPort)
        obs = sensor.observe(make_identity(), object())
        assert isinstance(obs, Observation)
        assert obs.capability == cap
        assert obs.signals.get("tool_name")  # 액션 의도 신호 존재


def test_unmapped_capability_resolves_none():
    reg = CapabilitySensorRegistry()
    assert reg.resolve("unknown_cap") is None
    assert reg.resolve("") is None  # capability 미지정 run → fallback


def test_write_capabilities_carry_propose_category():
    # mon03/peo01 = 승인 게이트(propose) — write-path park을 유발.
    reg = CapabilitySensorRegistry()
    for cap in ("mon03", "peo01"):
        obs = reg.resolve(cap).observe(make_identity(), object())
        assert obs.signals["category"] == "propose"
        assert obs.signals["tier"] == "R2"


def test_read_and_notify_capabilities_are_sync():
    # exe01=read, peo02=notify(R1) — 즉시 sync(EXECUTE_SYNC), 승인 게이트 아님.
    reg = CapabilitySensorRegistry()
    assert reg.resolve("exe01").observe(make_identity(), object()).signals["category"] == "read"
    peo02 = reg.resolve("peo02").observe(make_identity(), object()).signals
    assert peo02["category"] == "notify" and peo02["tier"] == "R1"


def test_custom_sensor_mapping_overrides_defaults():
    class _S:
        def observe(self, identity, scope):
            return Observation(capability="x", summary_ref="custom", signals={})

    reg = CapabilitySensorRegistry(sensors={"x": _S()})
    assert reg.resolve("x").observe(make_identity(), object()).summary_ref == "custom"
    assert reg.resolve("mon03") is None  # 커스텀 매핑이면 기본 capability 미포함
