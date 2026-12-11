Output captured from `mlxconfig` (MFT 4.23.0-104) on a ConnectX-6 Lx
(MCX631102AN-ADA_Ax), using read-only queries:

* `cx6lx_e_q_all.txt`: `mlxconfig -d <pci> -e q`
* `cx6lx_q_all.txt`: `mlxconfig -d <pci> q`
* `cx6lx_e_q_keys.txt`: `mlxconfig -d <pci> -e q SRIOV_EN NUM_OF_VFS VF_LOG_BAR_SIZE ROCE_CC_PRIO_MASK_P1 PCI_ATOMIC_MODE`
* `cx6lx_e_q_array_index.txt`: `mlxconfig -d <pci> -e q HOST_CHAINING_DESCRIPTORS[0] PCI_DOWNSTREAM_PORT_OWNER[3]`
* `cx6lx_e_q_array_no_index.txt`: `mlxconfig -d <pci> -e q HOST_CHAINING_DESCRIPTORS`
* `cx6lx_e_q_mixed_case.txt`: `mlxconfig -d <pci> -e q EXP_ROM_UEFI_x86_ENABLE`
* `cx6lx_e_q_unknown_param.txt`: `mlxconfig -d <pci> -e q SRIOV_EN BOGUS_PARAM`
  (exits with code 3)

Trailing whitespace is part of the real output and must be preserved.
