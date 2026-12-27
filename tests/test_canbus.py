"""CAN bus names (scrimmage/canbus.py): what a person writes after `@`, and the bus in a SimDevice name."""

import pytest

from scrimmage.canbus import PORTS, bus_label, bus_suffix, parse_bus, split_bus, split_spec, with_bus

PHOENIX = [("Talon FX (v6)[CAN_S2][1]/Rotor Sensor", "Talon FX (v6)[1]/Rotor Sensor", "can_s2"),
           ("Talon FX (v6)[][7]", "Talon FX (v6)[7]", ""),
           ("CANcoder (v6)[canivore][2]", "CANcoder (v6)[2]", "canivore")]
REV = [("SparkMax[1,3]", "SparkMax[3]", "can_s1"), ("SparkFlex[5,12]", "SparkFlex[12]", "can_d0"),
       ("SPARK MAX [0,3]", "SPARK MAX [3]", "can_s0"), ("SPARK Flex [24,3]", "SPARK Flex [3]", "can_d19")]


def test_ports_are_wpilibs_can_port_values():
    assert PORTS["can_s0"] == 0 and PORTS["can_s4"] == 4 and PORTS["can_d0"] == 5 and PORTS["can_d19"] == 24
    assert len(PORTS) == 25


@pytest.mark.parametrize("device,bare,bus", PHOENIX + REV)
def test_split_bus_takes_the_bus_out_of_a_device_name(device, bare, bus):
    assert split_bus(device) == (bare, bus)


@pytest.mark.parametrize("device,canonical", [(n, n.replace("CAN_S2", "can_s2")) for n, _, _ in PHOENIX + REV])
def test_with_bus_puts_it_back(device, canonical):
    assert with_bus(*split_bus(device)) == canonical


@pytest.mark.parametrize("device", ["Talon FX (v6)[1]", "SparkMax[3]", "SPARK MAX [3]", "SparkMax[25,3]",
                                    "PWMMotorController[1,2]", "3"])
def test_a_name_without_a_known_bus_is_left_alone(device):
    assert split_bus(device) == (device, None)
    assert with_bus(device, None) == device


def test_parse_bus():
    assert parse_bus("can_S1", phoenix=False) == "can_s1"
    assert parse_bus("CAN_D19", phoenix=True) == "can_d19"
    assert parse_bus("CANivore", phoenix=True) == "canivore"
    assert parse_bus("default", phoenix=True) == ""
    assert parse_bus("Default", phoenix=True) == ""


@pytest.mark.parametrize("text,phoenix", [("1", True), ("1", False), ("canivore", False), ("default", False),
                                          ("can_s5", False), ("a b", True), ("", True), ("", False)])
def test_parse_bus_refuses(text, phoenix):
    with pytest.raises(ValueError) as e:
        parse_bus(text, phoenix=phoenix)
    message = str(e.value)
    assert f'"@{text}"' in message and "CAN_S0 to CAN_S4" in message and "CAN_D0 to CAN_D19" in message
    assert ("@default for Phoenix" in message) == phoenix


def test_split_spec():
    assert split_spec(" TalonFX : 1 @ can_s1 ") == ("TalonFX", "1", "can_s1")
    assert split_spec("TalonFX:1@CAN_S1") == ("TalonFX", "1", "CAN_S1")
    assert split_spec("SparkMax:2") == ("SparkMax", "2", None)
    assert split_spec("SparkMax:2@") == ("SparkMax", "2", "")   # written, and empty: parse_bus refuses it


def test_messages_name_a_bus_and_the_suffix_to_write():
    assert [bus_label(b) for b in ("can_s1", "canivore", "")] == ["CAN_S1", "canivore", "the default bus (CANBus())"]
    assert [bus_suffix(b) for b in ("can_s1", "canivore", "")] == ["@CAN_S1", "@canivore", "@default"]


@pytest.mark.parametrize("text", ["CAN_S5", "can_d20", "can_s01", "Can_D007"])
@pytest.mark.parametrize("phoenix", [True, False])
def test_a_port_that_isnt_one_is_refused_even_for_phoenix(text, phoenix):
    # Phoenix would otherwise take it as a CANivore's name, and the device would just never bind
    with pytest.raises(ValueError) as e:
        parse_bus(text, phoenix=phoenix)
    message = str(e.value)
    assert f'"@{text}"' in message and "isn't a CAN port" in message
    assert "CAN_S0 to CAN_S4" in message and "CAN_D0 to CAN_D19" in message


def test_the_default_buses_words_keep_robot_code_out_of_the_text_translated(monkeypatch):
    from scrimmage import i18n
    asked = []
    real = i18n.t
    monkeypatch.setattr(i18n, "t", lambda msgid, **kw: asked.append(msgid) or real(msgid, **kw))
    assert bus_label("") == "the default bus (CANBus())"
    assert asked and all("CANBus()" not in m for m in asked), asked


@pytest.mark.parametrize("bus", ["canivore", "", "can_s5"])
def test_a_spark_on_a_bus_that_isnt_a_port_is_refused_clearly(bus):
    with pytest.raises(ValueError) as e:
        with_bus("SparkMax[3]", bus)
    assert f'"@{bus}"' in str(e.value) and "isn't a CAN port" in str(e.value)
