# Copyright (c) 2026 StackHPC Ltd.
# Apache License, Version 2.0 (see LICENSE or https://www.apache.org/licenses/LICENSE-2.0)

"""Filters to help configure Mellanox firmware parameters with mlxconfig."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import re

from ansible.errors import AnsibleFilterError

# Matches a parameter line of 'mlxconfig -e q' output, e.g:
#   *        NUM_OF_VFS            8            16            16
#            SRIOV_EN              True(1)      True(1)       True(1)
# Lines are optionally prefixed with '*' when the value differs from default.
_PARAM_LINE = re.compile(
    r"^[\s*]*(?P<key>[A-Za-z0-9_\[\]\.]+)\s+(?P<default>\S+)\s+"
    r"(?P<current>\S+)\s+(?P<next_boot>\S+)\s*$"
)
# e.g. True(1), ETH(2), _256KB(1)
_NAMED_VALUE = re.compile(r"^(?P<name>.*)\((?P<number>[^()]+)\)$")


def _to_int(value):
    value = value.strip().lower()
    if re.match(r"^0x[0-9a-f]+$", value):
        return int(value, 16)
    if re.match(r"^-?[0-9]+$", value):
        return int(value, 10)
    return None


def _desired_to_string(value):
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value).strip()


def mlxconfig_value_matches(current, desired):
    """Return True if an mlxconfig query value matches a desired value.

    The desired value may be given as the plain value, the symbolic name or
    the number of a named value (e.g. 'ETH' or 2 for 'ETH(2)'). Integers are
    compared numerically, so 0xff matches 255. Comparison is case insensitive.
    """
    current = str(current).strip().lower()
    desired = _desired_to_string(desired).lower()
    candidates = {current}
    match = _NAMED_VALUE.match(current)
    if match:
        candidates.update({match.group("name"), match.group("number")})
    if desired in candidates:
        return True
    desired_int = _to_int(desired)
    if desired_int is None:
        return False
    return any(_to_int(c) == desired_int for c in candidates)


def mlxconfig_parse_query(output):
    """Parse 'mlxconfig -e q' output into a dict of parameter -> values."""
    params = {}
    in_configurations = False
    for line in output.splitlines():
        if line.strip().startswith("Configurations:"):
            in_configurations = True
            continue
        if not in_configurations:
            continue
        match = _PARAM_LINE.match(line)
        if match:
            params[match.group("key")] = {
                "default": match.group("default"),
                "current": match.group("current"),
                "next_boot": match.group("next_boot"),
            }
    return params


def mlxconfig_plan(output, desired):
    """Work out which mlxconfig parameters need setting or a reboot.

    Compares desired parameters against the output of
    'mlxconfig -d <device> -e q KEY...' and returns a dict containing:

    set: parameters whose Next Boot value differs from the desired value,
         mapped to the value to pass to 'mlxconfig set'.
    set_args: the same as a list of KEY=VALUE strings.
    pending: parameters already set to the desired value for Next Boot, but
             whose Current value differs, i.e. waiting for a reboot.
    reboot_required: true if set or pending is non-empty.
    """
    if not isinstance(desired, dict):
        raise AnsibleFilterError("mlxconfig_plan: desired parameters must be a dict")
    params = mlxconfig_parse_query(output)
    missing = [key for key in desired if key not in params]
    if missing:
        raise AnsibleFilterError(
            "mlxconfig_plan: parameter(s) %s not found in mlxconfig query output. "
            "Check the parameter names are supported by this device. "
            "Query output was:\n%s" % (", ".join(missing), output)
        )
    to_set = {}
    pending = []
    for key, value in desired.items():
        values = params[key]
        if not mlxconfig_value_matches(values["next_boot"], value):
            to_set[key] = _desired_to_string(value)
        elif values["current"] != values["next_boot"]:
            pending.append(key)
    return {
        "set": to_set,
        "set_args": ["%s=%s" % (k, v) for k, v in to_set.items()],
        "pending": pending,
        "reboot_required": bool(to_set or pending),
    }


class FilterModule(object):
    def filters(self):
        return {
            "mlxconfig_plan": mlxconfig_plan,
            "mlxconfig_value_matches": mlxconfig_value_matches,
        }
