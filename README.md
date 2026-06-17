# AMD Radeon 680M iGPU Passthrough

```
Proxmox:  9.1.9
Kernel:   7.0.0-3-pve
QEMU:     10.1.2 (pve-qemu-kvm 10.1.2-7)
swtpm:    0.8.0+pve3
```

> **This only applies to Proxmox 9.x with QEMU 10.x.**
> If you're on Proxmox 7 or 8 with QEMU 8.x, use the classic guides
> ([isc30/ryzen-gpu-passthrough-proxmox](https://github.com/isc30/ryzen-gpu-passthrough-proxmox)).
> The `hidden=1` and `vendor_id=AuthenticAMD` flags only work on QEMU <=8.x.

## Hardware

- CPU: AMD Ryzen 7 PRO 6850H with Radeon Graphics
- iGPU: Radeon 680M [1002:1681]
- Audio: Radeon HDMI Audio [1002:1640]
- PCI Address: e5:00.0 (GPU) / e5:00.1 (Audio)

---

## Why it fails (and why old guides no longer work)

99% of GPU passthrough tutorials for Proxmox were written for QEMU 7.x/8.x
(Proxmox 7/8). Proxmox 9.1 ships with **QEMU 10.1.2**, which made breaking changes:

### 1. `hidden=1` no longer exists in QEMU 10.x

The classic `args: -cpu host,hidden=1` recommended by every guide now produces:

```
kvm: can't apply global host-x86_64-cpu.hidden=1:
Property 'host-x86_64-cpu.hidden' not found
```

QEMU 10.x reorganized CPU types as QOM objects (`host-x86_64-cpu`)
and the `hidden` property was removed. **The replacement is `kvm=off`** which
does the exact same thing: hides the KVM hypervisor signature so Windows
doesn't detect it's running in a VM.

### 2. `vendor_id` no longer exists in QEMU 10.x

CPU vendor string spoofing (`vendor_id=AuthenticAMD`) was also removed.
The `-hypervisor` flag replaces it: it disables the CPUID bit that identifies
the hypervisor.

### 3. The AMD 680M iGPU requires a custom ROM for OVMF/UEFI

Unlike dedicated NVIDIA/AMD GPUs, laptop iGPUs don't have an independent,
accessible VBIOS. The VBIOS is embedded in the host firmware's ACPI `VFCT`
table. You must **manually extract it** using the `dump_vbios.py` script
and pass it as `romfile=` on hostpci0.

### 4. The HDMI audio device needs AMDGopDriver.rom

In UEFI mode (OVMF), if you only pass the GPU without a ROM for the audio
device, Windows throws **Code 43** and the GPU won't work. The `AMDGopDriver_*.rom`
file is the GOP driver for the HDMI audio controller, extracted from the AMD
firmware. **Without this, passthrough fails even if everything else is correct.**

### 5. `viommu=virtio` breaks GPU DMA

Proxmox 9 defaults to adding `viommu=virtio` to the machine type for
Windows 11 VMs. This implements a virtual IOMMU that interferes with the
direct DMA the physical GPU needs. You must force `machine: pc-q35-10.1`
(without viommu).

### 6. AMD Reset Bug

AMD RDNA2/RDNA3 iGPUs don't properly reset when the VM shuts down.
Attempting to start another VM using the same GPU may fail. The only
real fix is to **reboot the physical host**. The `vendor-reset` module
helps but is not 100% reliable.

### Summary: the formula that works

```
args:   -cpu host,-hypervisor,kvm=off,+invtsc   (NO hidden=1, NO vendor_id)
machine: pc-q35-10.1                            (NO viommu)
hostpci0: romfile=vbios_XXXX.bin,x-vga=1        (custom VBIOS extracted from host)
hostpci1: romfile=AMDGopDriver_XXXX.rom         (audio GOP driver, CRITICAL)
vga: none                                       (no virtual GPU)
```

---

## 1. Host Configuration (Proxmox)

### GRUB / Kernel cmdline
```bash
# /etc/default/grub
GRUB_CMDLINE_LINUX="quiet amd_iommu=on iommu=pt initcall_blacklist=sysfb_init video=efifb:off video=simplefb:off"
update-grub
```

### Kernel Modules
```bash
# /etc/modules-load.d/vfio.conf
vendor-reset
vfio
vfio_iommu_type1
vfio_pci
```

### VFIO (bind GPU to vfio-pci driver)
```bash
# /etc/modprobe.d/vfio.conf
options vfio-pci ids=1002:1681,1002:1640
```

### AMD driver blacklist
```bash
# /etc/modprobe.d/pve-blacklist.conf
blacklist amdgpu
blacklist radeon
```

### ROM files in /usr/share/kvm/
```
vbios_6900HX.bin        # VBIOS extracted from host VFCT table
AMDGopDriver_6900HX.rom # GOP driver for audio device
```

> To extract the VBIOS from the host, use the `dump_vbios.py` script from this repo.

---

## 2. VM Configuration

### Required parameters (qm set)

```bash
qm set <VMID> --bios ovmf
qm set <VMID> --machine pc-q35-10.1                      # NO viommu
qm set <VMID> --cpu host
qm set <VMID> --vga none                                   # No virtual GPU
qm set <VMID> --args '-cpu host,-hypervisor,kvm=off,+invtsc'
qm set <VMID> --hostpci0 e5:00.0,pcie=1,romfile=vbios_6900HX.bin,x-vga=1
qm set <VMID> --hostpci1 e5:00.1,pcie=1,romfile=AMDGopDriver_6900HX.rom
```

### What each parameter does

| Parameter | Purpose |
|-----------|---------|
| `bios: ovmf` | UEFI, required for Windows 11 + TPM |
| `machine: pc-q35-10.1` | Q35 chipset, NO viommu (viommu breaks GPU DMA) |
| `vga: none` | Disables virtual GPU, passthrough only |
| `args: -cpu host,-hypervisor,kvm=off,+invtsc` | Hides KVM from Windows (`-hypervisor` disables CPUID hypervisor bit, `kvm=off` hides KVM signature, `+invtsc` invariant TSC) |
| `hostpci0: ...,x-vga=1` | Primary GPU with custom VBIOS |
| `hostpci1: ...,romfile=AMDGopDriver` | HDMI audio with GOP driver (CRITICAL to prevent Code 43 on OVMF) |

### Common errors and fixes

| Error | Cause | Fix |
|-------|-------|-----|
| `Property 'host-x86_64-cpu.hidden' not found` | QEMU 10.x dropped `hidden=1` | Use `kvm=off` instead |
| `Property 'host-x86_64-cpu.vendor-id' not found` | QEMU 10.x dropped `vendor_id` | Omit it, `-hypervisor` is enough |
| Windows Code 43 | iGPU didn't initialize properly | Reboot the physical HOST (AMD reset bug) |
| `viommu=virtio` | Breaks GPU DMA | Remove viommu from machine type |

---

## 3. Inside Windows

1. Install **VirtIO drivers** (virtio-win-guest-tools.exe)
2. Install **AMD GPU drivers** - use the **OFFLINE installer** (the online one detects VM and fails)
3. Install **[RadeonResetBugFix](https://github.com/inga-lovinde/RadeonResetBugFix/releases)** service

---

## 4. Cloning from the template (VM 108)

The template already has:
- `args: -cpu host,-hypervisor,kvm=off,+invtsc`
- `machine: pc-q35-10.1` (no viommu)
- `bios: ovmf`

When cloning, you only need to add:
```bash
qm set <NEW_VMID> --vga none
qm set <NEW_VMID> --hostpci0 e5:00.0,pcie=1,romfile=vbios_6900HX.bin,x-vga=1
qm set <NEW_VMID> --hostpci1 e5:00.1,pcie=1,romfile=AMDGopDriver_6900HX.rom
```

> Only one VM can use the GPU at a time. Make sure the other VM is stopped.

---

## 5. Quick verification

```bash
# Check GPU is bound to vfio-pci
lspci -ks e5:00.0
# Should show: Kernel driver in use: vfio-pci

# Check VM config
qm config <VMID>

# Check generated QEMU command line
qm showcmd <VMID> --pretty | grep -E 'cpu|vga|vfio'

# Start VM
qm start <VMID>
```
