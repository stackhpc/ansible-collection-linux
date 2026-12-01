# Copyright (c) 2026 StackHPC Ltd.
# Apache License, Version 2.0 (see LICENSE or https://www.apache.org/licenses/LICENSE-2.0)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible.errors import AnsibleFilterError
from ansible_collections.stackhpc.linux.plugins.filter.mlxconfig import (
    mlxconfig_parse_query,
    mlxconfig_plan,
    mlxconfig_value_matches,
)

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
    assert plan == {"set": {}, "set_args": [], "pending": [], "reboot_required": False}


def test_plan_set():
    plan = mlxconfig_plan(QUERY_OUTPUT, {"VF_LOG_BAR_SIZE": 3, "SRIOV_EN": True})
    assert plan["set"] == {"VF_LOG_BAR_SIZE": "3"}
    assert plan["set_args"] == ["VF_LOG_BAR_SIZE=3"]
    assert plan["pending"] == []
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
