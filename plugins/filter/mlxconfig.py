# Copyright (c) 2026 StackHPC Ltd.
# Apache License, Version 2.0 (see LICENSE or https://www.apache.org/licenses/LICENSE-2.0)

"""Filters to help configure Mellanox firmware parameters with mlxconfig."""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import re

from ansible.errors import AnsibleFilterError

# e.g. True(1), ETH(2), _256KB(1)
_NAMED_VALUE = re.compile(r"^(?P<name>.*)\((?P<number>[^()]+)\)$")
_COLUMNS = {"default": "default", "current": "current", "next boot": "next_boot"}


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


def mlxconfig_params(params):
    """Validate a dict of desired mlxconfig parameters.

    Parameter names are case sensitive (e.g. EXP_ROM_UEFI_x86_ENABLE), so are
    passed through unchanged. Values must be strings, integers or booleans.
    """
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise AnsibleFilterError(
            "mlxconfig parameters must be a dict, got %s" % type(params).__name__)
    result = {}
    for key, value in params.items():
        name = str(key).strip()
        # NOTE: bool is a subclass of int.
        if isinstance(value, float) or not isinstance(value, (str, int)):
            raise AnsibleFilterError(
                "mlxconfig parameter %s has invalid value %r: values must be "
                "strings, integers or booleans" % (name, value))
        if _desired_to_string(value) == "":
            raise AnsibleFilterError(
                "mlxconfig parameter %s must not have an empty value" % name)
        result[name] = value
    return result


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


def _layout_error(reason, output):
    return AnsibleFilterError(
        "Unable to parse mlxconfig query output: %s. Output was:\n%s"
        % (reason, output))


def mlxconfig_parse_query(output):
    """Parse 'mlxconfig q' or 'mlxconfig -e q' output.

    Returns a dict mapping each parameter to a dict of its values, keyed by
    column ('default', 'current' and 'next_boot'). Which columns are present
    depends on the options and the MFT version; 'next_boot' is always
    present.

    Example output:

    Configurations:                              Default         Current         Next Boot
    *        NUM_OF_VFS                          0               8               16
             SRIOV_EN                            True(1)         True(1)         True(1)
    The '*' shows parameters with next value different from default/current value.
    """
    params = {}
    columns = None
    for line in output.splitlines():
        if line.strip().startswith("Configurations:"):
            header = line.strip()[len("Configurations:"):].strip()
            names = [n.strip().lower() for n in re.split(r"\s{2,}", header) if n.strip()]
            if not names:
                # Assume a single column holding the next boot value.
                names = ["next boot"]
            unknown = [n for n in names if n not in _COLUMNS]
            if unknown or "next boot" not in names:
                raise _layout_error(
                    "unexpected columns in header: %s" % ", ".join(names), output)
            columns = [_COLUMNS[n] for n in names]
            continue
        if columns is None:
            continue
        # Parameter lines are indented, or start with a '*' marker. Notes
        # after the table are not.
        if not line.strip() or not re.match(r"^[\s*]", line):
            continue
        fields = line.strip().lstrip("*").split()
        if len(fields) != len(columns) + 1:
            raise _layout_error(
                "expected %d values for each parameter, but found line: %r"
                % (len(columns), line), output)
        params[fields[0]] = dict(zip(columns, fields[1:]))
    if columns is None:
        raise _layout_error("no 'Configurations:' header found", output)
    return params


def mlxconfig_plan(output, desired):
    """Work out which mlxconfig parameters need setting or a reboot.

    Compares desired parameters against the output of
    'mlxconfig -d <device> [-e] q KEY...' and returns a dict containing:

    set: parameters whose Next Boot value differs from the desired value,
         mapped to the value to pass to 'mlxconfig set'.
    set_args: the same as a list of KEY=VALUE strings.
    pending: parameters already set to the desired value for Next Boot, but
             whose Current value differs, i.e. waiting for a reboot. Always
             empty if there is no Current column.
    pending_detectable: true if the output has a Current column, so that
                        changes waiting for a reboot can be detected.
    reboot: parameters that need a reboot for the desired value to take
            effect: those in pending, and those in set unless their Current
            value already matches the desired value (e.g. when reverting a
            change that was staged but never activated). If there is no
            Current column, everything in set is assumed to need a reboot.
    reboot_required: true if reboot is non-empty.
    """
    desired = mlxconfig_params(desired)
    params = mlxconfig_parse_query(output)
    missing = [key for key in desired if key not in params]
    if missing:
        raise AnsibleFilterError(
            "mlxconfig parameter(s) %s not found in mlxconfig query output. "
            "Check the parameter names are supported by this device. "
            "Query output was:\n%s" % (", ".join(missing), output)
        )
    to_set = {}
    pending = []
    reboot = []
    for key, value in desired.items():
        values = params[key]
        if values["next_boot"].startswith("Array["):
            raise AnsibleFilterError(
                "mlxconfig parameter %s is an array: set each element "
                "individually, e.g. %s[0]" % (key, key))
        has_current = "current" in values
        if not mlxconfig_value_matches(values["next_boot"], value):
            to_set[key] = _desired_to_string(value)
            if not has_current or not mlxconfig_value_matches(values["current"], value):
                reboot.append(key)
        elif has_current and values["current"] != values["next_boot"]:
            pending.append(key)
            reboot.append(key)
    return {
        "set": to_set,
        "set_args": ["%s=%s" % (k, v) for k, v in to_set.items()],
        "pending": pending,
        "pending_detectable": all("current" in params[key] for key in desired),
        "reboot": reboot,
        "reboot_required": bool(reboot),
    }


class FilterModule(object):
    def filters(self):
        return {
            "mlxconfig_params": mlxconfig_params,
            "mlxconfig_plan": mlxconfig_plan,
            "mlxconfig_value_matches": mlxconfig_value_matches,
        }
