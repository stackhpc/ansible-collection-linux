# Copyright (c) 2026 StackHPC Ltd.
# Apache License, Version 2.0 (see LICENSE or https://www.apache.org/licenses/LICENSE-2.0)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import os

import pytest

from ansible.errors import AnsibleFilterError
from ansible_collections.stackhpc.linux.plugins.filter.mlxconfig import (
    mlxconfig_params,
    mlxconfig_parse_query,
    mlxconfig_plan,
    mlxconfig_value_matches,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "mlxconfig")


def fixture(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return f.read()


# Synthetic output, for states that could not be captured from real hardware
# without changing its configuration: values differing from default ('*'
# markers and the trailing note) and changes pending a reboot.
QUERY_OUTPUT = """
Device #1:
----------

Device type:        ConnectX6
Name:               MCX653106A-ECA_Ax
Description:        ConnectX-6 VPI adapter card; H100Gb/s (HDR100; EDR IB and 100GbE); dual-port QSFP56
Device:             0000:81:00.0

Configurations:                                          Default             Current             Next Boot
*        NUM_OF_VFS                                  0                   8                   16
*        SRIOV_EN                                    False(0)            True(1)             True(1)
         VF_LOG_BAR_SIZE                             1                   1                   1
*        PF_LOG_BAR_SIZE                             5                   5                   7
         LINK_TYPE_P1                                IB(1)               ETH(2)              ETH(2)
         ROCE_CC_PRIO_MASK_P1                        255                 255                 255
         MODULE_SPLIT_M0[0]                          1                   1                   1
         MODULE_SPLIT_M0                             Array[0..15]        Array[0..15]        Array[0..15]
*        ADVANCED_PCI_SETTINGS                       False(0)            False(0)            True(1)
The '*' shows parameters with next value different from default/current value.
"""


@pytest.mark.parametrize("current,desired,expected", [
    ("True(1)", 1, True),
    ("True(1)", "1", True),
    ("True(1)", True, True),
    ("True(1)", "true", True),
    ("True(1)", 0, False),
    ("False(0)", False, True),
    ("ETH(2)", "ETH", True),
    ("ETH(2)", "eth", True),
    ("ETH(2)", 2, True),
    ("ETH(2)", 1, False),
    ("_256KB(1)", "_256KB", True),
    ("255", "0xff", True),
    ("255", "0xFF", True),
    ("0x10", 16, True),
    ("8", 8, True),
    ("8", 18, False),
    ("8", "08", True),
])
def test_value_matches(current, desired, expected):
    assert mlxconfig_value_matches(current, desired) is expected


def test_parse_query():
    params = mlxconfig_parse_query(QUERY_OUTPUT)
    assert params["NUM_OF_VFS"] == {"default": "0", "current": "8", "next_boot": "16"}
    assert params["LINK_TYPE_P1"]["next_boot"] == "ETH(2)"
    assert params["MODULE_SPLIT_M0[0]"]["current"] == "1"
    # Header lines must not be parsed as parameters.
    assert "Device" not in params
    assert "Configurations:" not in params


def test_plan_up_to_date():
    plan = mlxconfig_plan(QUERY_OUTPUT, {
        "SRIOV_EN": 1, "VF_LOG_BAR_SIZE": 1, "LINK_TYPE_P1": "ETH",
        "ROCE_CC_PRIO_MASK_P1": "0xff", "MODULE_SPLIT_M0[0]": 1,
    })
    assert plan == {"set": {}, "set_args": [], "pending": [], "reboot": [],
                    "pending_detectable": True, "reboot_required": False}


def test_plan_set():
    plan = mlxconfig_plan(QUERY_OUTPUT, {"VF_LOG_BAR_SIZE": 3, "SRIOV_EN": True})
    assert plan["set"] == {"VF_LOG_BAR_SIZE": "3"}
    assert plan["set_args"] == ["VF_LOG_BAR_SIZE=3"]
    assert plan["pending"] == []
    assert plan["reboot_required"] is True


def test_plan_revert_staged_change():
    # PF_LOG_BAR_SIZE is staged as 7 but not yet active (Current is 5).
    # Reverting it to 5 must set it, but no reboot is needed.
    plan = mlxconfig_plan(QUERY_OUTPUT, {"PF_LOG_BAR_SIZE": 5})
    assert plan["set_args"] == ["PF_LOG_BAR_SIZE=5"]
    assert plan["pending"] == []
    assert plan["reboot"] == []
    assert plan["reboot_required"] is False


def test_plan_revert_staged_change_named_value():
    # ADVANCED_PCI_SETTINGS is staged as True(1), Current is False(0).
    plan = mlxconfig_plan(QUERY_OUTPUT, {"ADVANCED_PCI_SETTINGS": "False"})
    assert plan["set_args"] == ["ADVANCED_PCI_SETTINGS=False"]
    assert plan["reboot_required"] is False


def test_plan_reboot_list():
    plan = mlxconfig_plan(QUERY_OUTPUT, {
        "VF_LOG_BAR_SIZE": 3,       # set, Current differs: reboot
        "PF_LOG_BAR_SIZE": 5,       # set, reverting staged change: no reboot
        "NUM_OF_VFS": 16,           # pending: reboot
        "SRIOV_EN": 1,              # up to date
    })
    assert plan["set"] == {"VF_LOG_BAR_SIZE": "3", "PF_LOG_BAR_SIZE": "5"}
    assert plan["pending"] == ["NUM_OF_VFS"]
    assert plan["reboot"] == ["VF_LOG_BAR_SIZE", "NUM_OF_VFS"]
    assert plan["reboot_required"] is True


def test_plan_pending():
    # Next Boot already matches, but Current differs: waiting for a reboot.
    plan = mlxconfig_plan(QUERY_OUTPUT, {"NUM_OF_VFS": 16, "PF_LOG_BAR_SIZE": 7})
    assert plan["set"] == {}
    assert plan["pending"] == ["NUM_OF_VFS", "PF_LOG_BAR_SIZE"]
    assert plan["reboot_required"] is True


def test_plan_set_overrides_pending():
    plan = mlxconfig_plan(QUERY_OUTPUT, {"NUM_OF_VFS": 8})
    assert plan["set"] == {"NUM_OF_VFS": "8"}
    assert plan["pending"] == []


def test_plan_missing_parameter():
    with pytest.raises(AnsibleFilterError, match="NOT_A_PARAM"):
        mlxconfig_plan(QUERY_OUTPUT, {"NOT_A_PARAM": 1})


# Output of 'mlxconfig -d <pci> q' (without -e), as used on devices or firmware
# that do not support showing default and current values. Taken from a
# ConnectX-6 Lx, including trailing whitespace.
NEXT_BOOT_ONLY_OUTPUT = "\n".join([
    "",
    "Device #1:",
    "----------",
    "",
    "Device type:    ConnectX6LX     ",
    "Name:           MCX631102AN-ADA_Ax",
    "Description:    ConnectX-6 Lx EN adapter card; 25GbE ; Dual-port SFP28; PCIe 4.0 x8; No Crypto",
    "Device:         0000:37:00.0    ",
    "",
    "Configurations:                                      Next Boot",
    "         SRIOV_EN                                    True(1)         ",
    "         NUM_OF_VFS                                  8               ",
    "         VF_LOG_BAR_SIZE                             0               ",
    "",
])


def test_parse_next_boot_only():
    params = mlxconfig_parse_query(NEXT_BOOT_ONLY_OUTPUT)
    assert params == {
        "SRIOV_EN": {"next_boot": "True(1)"},
        "NUM_OF_VFS": {"next_boot": "8"},
        "VF_LOG_BAR_SIZE": {"next_boot": "0"},
    }


def test_plan_next_boot_only():
    plan = mlxconfig_plan(NEXT_BOOT_ONLY_OUTPUT, {
        "SRIOV_EN": 1, "NUM_OF_VFS": 8, "VF_LOG_BAR_SIZE": 3})
    assert plan["set_args"] == ["VF_LOG_BAR_SIZE=3"]
    # No Current column, so nothing can be pending.
    assert plan["pending"] == []
    assert plan["pending_detectable"] is False
    assert plan["reboot_required"] is True
    plan = mlxconfig_plan(NEXT_BOOT_ONLY_OUTPUT, {"SRIOV_EN": 1, "NUM_OF_VFS": 8})
    assert plan["reboot_required"] is False


def test_plan_pending_named_value():
    plan = mlxconfig_plan(QUERY_OUTPUT, {"ADVANCED_PCI_SETTINGS": True})
    assert plan["set"] == {}
    assert plan["pending"] == ["ADVANCED_PCI_SETTINGS"]


def test_plan_array_without_index():
    with pytest.raises(AnsibleFilterError, match=r"MODULE_SPLIT_M0\[0\]"):
        mlxconfig_plan(QUERY_OUTPUT, {"MODULE_SPLIT_M0": 1})


def test_parse_next_boot_only_with_marker():
    output = """
Configurations:                                      Next Boot
         SRIOV_EN                                    True(1)
*        NUM_OF_VFS                                  16
"""
    params = mlxconfig_parse_query(output)
    assert params == {"SRIOV_EN": {"next_boot": "True(1)"},
                      "NUM_OF_VFS": {"next_boot": "16"}}
    # No Current column, so nothing can be pending.
    plan = mlxconfig_plan(output, {"NUM_OF_VFS": 16, "SRIOV_EN": 1})
    assert plan["reboot_required"] is False
    # Without a Current column, assume anything set needs a reboot.
    plan = mlxconfig_plan(output, {"NUM_OF_VFS": 8})
    assert plan["set_args"] == ["NUM_OF_VFS=8"]
    assert plan["reboot"] == ["NUM_OF_VFS"]


def test_parse_ignores_unindented_notes():
    params = mlxconfig_parse_query(QUERY_OUTPUT + "Please reboot to apply now\n")
    assert "Please" not in params
    assert "The" not in params


@pytest.mark.parametrize("output,match", [
    ("", "no 'Configurations:' header"),
    ("-E- Failed to open device\n", "no 'Configurations:' header"),
    ("Configurations:     Default     Bogus\n", "unexpected columns"),
    ("Configurations:     Current     Next Boot\n         FOO    a b    c\n",
     "expected 2 values"),
])
def test_parse_errors(output, match):
    with pytest.raises(AnsibleFilterError, match=match):
        mlxconfig_parse_query(output)


@pytest.mark.parametrize("value", [None, 1.0, [1], {"a": 1}, "", "  "])
def test_params_invalid_values(value):
    with pytest.raises(AnsibleFilterError, match="FOO"):
        mlxconfig_params({"FOO": value})


def test_params_preserves_case():
    # mlxconfig parameter names are case sensitive.
    assert mlxconfig_params({"EXP_ROM_UEFI_x86_ENABLE": 1, "SRIOV_EN": True}) == {
        "EXP_ROM_UEFI_x86_ENABLE": 1, "SRIOV_EN": True}
    assert mlxconfig_params(None) == {}


# Tests against real output captured from a ConnectX-6 Lx. See
# fixtures/mlxconfig/README.md.


def test_real_parse_all():
    params = mlxconfig_parse_query(fixture("cx6lx_e_q_all.txt"))
    assert len(params) == 193
    assert params["SRIOV_EN"] == {
        "default": "True(1)", "current": "True(1)", "next_boot": "True(1)"}
    assert params["NUM_OF_VFS"]["next_boot"] == "8"
    assert params["HOST_CHAINING_DESCRIPTORS"]["next_boot"] == "Array[0..7]"
    assert params["EXP_ROM_UEFI_x86_ENABLE"]["current"] == "True(1)"
    assert params["PCI_ATOMIC_MODE"]["next_boot"] == (
        "PCI_ATOMIC_DISABLED_EXT_ATOMIC_ENABLED(0)")
    assert params["LAG_RESOURCE_ALLOCATION"]["default"] == "DEVICE_DEFAULT(0)"
    assert "Device" not in params


def test_real_parse_next_boot_only():
    params = mlxconfig_parse_query(fixture("cx6lx_q_all.txt"))
    assert len(params) == 193
    assert params["SRIOV_EN"] == {"next_boot": "True(1)"}
    assert params["PCI_ATOMIC_MODE"] == {
        "next_boot": "PCI_ATOMIC_DISABLED_EXT_ATOMIC_ENABLED(0)"}


def test_real_plan_up_to_date():
    plan = mlxconfig_plan(fixture("cx6lx_e_q_keys.txt"), {
        "SRIOV_EN": True, "NUM_OF_VFS": "8", "VF_LOG_BAR_SIZE": 0,
        "ROCE_CC_PRIO_MASK_P1": "0xff",
        "PCI_ATOMIC_MODE": "PCI_ATOMIC_DISABLED_EXT_ATOMIC_ENABLED",
    })
    assert plan == {"set": {}, "set_args": [], "pending": [], "reboot": [],
                    "pending_detectable": True, "reboot_required": False}


def test_real_plan_next_boot_only():
    plan = mlxconfig_plan(fixture("cx6lx_q_all.txt"), {
        "SRIOV_EN": 1, "NUM_OF_VFS": 8, "VF_LOG_BAR_SIZE": 3})
    assert plan["set_args"] == ["VF_LOG_BAR_SIZE=3"]
    assert plan["pending_detectable"] is False
    assert plan["reboot"] == ["VF_LOG_BAR_SIZE"]


def test_real_plan_set():
    plan = mlxconfig_plan(fixture("cx6lx_e_q_keys.txt"), {
        "SRIOV_EN": 1, "NUM_OF_VFS": 16, "VF_LOG_BAR_SIZE": 3,
    })
    assert plan["set_args"] == ["NUM_OF_VFS=16", "VF_LOG_BAR_SIZE=3"]
    assert plan["pending"] == []
    assert plan["reboot"] == ["NUM_OF_VFS", "VF_LOG_BAR_SIZE"]
    assert plan["reboot_required"] is True


def test_real_plan_array_index():
    plan = mlxconfig_plan(fixture("cx6lx_e_q_array_index.txt"), {
        "HOST_CHAINING_DESCRIPTORS[0]": 13,
        "PCI_DOWNSTREAM_PORT_OWNER[3]": "DEVICE_DEFAULT",
    })
    assert plan["reboot_required"] is False


def test_real_plan_array_no_index():
    with pytest.raises(AnsibleFilterError, match=r"HOST_CHAINING_DESCRIPTORS\[0\]"):
        mlxconfig_plan(fixture("cx6lx_e_q_array_no_index.txt"),
                       {"HOST_CHAINING_DESCRIPTORS": 13})


def test_real_plan_mixed_case_key():
    output = fixture("cx6lx_e_q_mixed_case.txt")
    plan = mlxconfig_plan(output, {"EXP_ROM_UEFI_x86_ENABLE": False})
    assert plan["set_args"] == ["EXP_ROM_UEFI_x86_ENABLE=0"]
    with pytest.raises(AnsibleFilterError, match="not found"):
        mlxconfig_plan(output, {"EXP_ROM_UEFI_X86_ENABLE": False})


def test_real_unknown_parameter_output():
    # mlxconfig exits non-zero here, so the role fails before the filter is
    # used, but the filter should still give a sensible error.
    with pytest.raises(AnsibleFilterError, match="BOGUS_PARAM not found"):
        mlxconfig_plan(fixture("cx6lx_e_q_unknown_param.txt"),
                       {"SRIOV_EN": 1, "BOGUS_PARAM": 1})
