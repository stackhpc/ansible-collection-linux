stackhpc.linux.sriov
==============

[![Build Status](https://travis-ci.com/stackhpc/ansible-role-sriov.svg?branch=master)](https://travis-ci.com/stackhpc/ansible-role-sriov)

Ansible role to enable SR-IOV on network devices.

Requirements
------------
None

Role Variables
--------------

See `defaults/main.yml`

Rebooting
---------

Many of the changes made by this role, such as Mellanox firmware parameters
and kernel command line arguments, only take effect after a reboot. When
`sriov_do_reboot` is `true` (the default), the role notifies
`sriov_restart_handler` when a reboot is required. When it is `false`,
changes are still applied where possible, and the role fails at the end with a
list of the changes that require a reboot. Mellanox firmware changes that are
staged but not yet active, and virtual function configuration changes made
since the last boot, continue to fail the role until the host is rebooted
(where needed, this is tracked using marker files under `/run`).
Kernel command line changes are not applied when a reboot is not allowed: the
`grubcmdline` role fails immediately instead.

Mellanox firmware parameters
----------------------------

Arbitrary firmware parameters can be set on Mellanox devices with
`sriov_mlxconfig`, or per device with the `mlxconfig` key in `sriov_devices`.
Parameters are only set when they differ from the next boot configuration.
`SRIOV_EN` and `NUM_OF_VFS` are managed by the role and may not be set this
way. Changes that are staged but not yet active are detected using
`mlxconfig -e q`. On devices or firmware that do not support it, the role falls
back to `mlxconfig q`, which cannot show them; instead, changes staged by the
role are recorded in a marker file under `/run` until the next boot. Parameters
that apply to a whole adapter, such as `LINK_TYPE_P1`, must have the same value
for every port of that adapter.

Dependencies
------------

- `stackhpc.linux.grubcmdline`

Example Playbook
----------------

```
- name: configure sr-iov
  hosts: compute
  vars:
    # Use deprecated udev numvfs driver by default
    sriov_numvfs_driver: udev
    # Additional mlxconfig firmware parameters applied to all Mellanox devices
    sriov_mlxconfig:
      VF_LOG_BAR_SIZE: 5
    sriov_devices:
      - name: p4p1
        numvfs: 63
        # Per device override of sriov_numvfs_driver
        numvfs_driver: systemd
        # Do not start docker until virtual functions are loaded
        numvfs_required_by:
          - docker.service
        # Per device mlxconfig parameters, merged with sriov_mlxconfig
        mlxconfig:
          VF_LOG_BAR_SIZE: 3
      - name: p3p1
        numvfs: 8
        # Don't add a udev rule to set numvfs. This can be useful if you use an alternative method
        # to set the number of virtual functions e.g some custom scripts to enable VFLAG, but want
        # to use the role to set firmware parameters.
        on_boot_configuration_enabled: false
  tasks:
    - include_role:
        name: sriov
  handlers:
    - name: reboot
      include_tasks: tasks/reboot.yml
```

License
-------

Apache2

Author Information
------------------

Will Szumski
