# AMD Radeon 680M iGPU Passthrough - Proxmox 9.1

Guia para pasar la iGPU AMD Radeon 680M (Rembrandt) a una VM Windows 11 en Proxmox 9.1 / QEMU 10.1.2.

## Hardware

- CPU: AMD Ryzen 7 PRO 6850H con Radeon Graphics
- iGPU: Radeon 680M [1002:1681]
- Audio: Radeon HDMI Audio [1002:1640]
- PCI Address: e5:00.0 (GPU) / e5:00.1 (Audio)

---

## 1. Configuracion del Host (Proxmox)

### GRUB / Kernel cmdline
```bash
# /etc/default/grub
GRUB_CMDLINE_LINUX="quiet amd_iommu=on iommu=pt initcall_blacklist=sysfb_init video=efifb:off video=simplefb:off"
update-grub
```

### Modulos
```bash
# /etc/modules-load.d/vfio.conf
vendor-reset
vfio
vfio_iommu_type1
vfio_pci
```

### VFIO (bind GPU al driver vfio-pci)
```bash
# /etc/modprobe.d/vfio.conf
options vfio-pci ids=1002:1681,1002:1640
```

### Blacklist de drivers AMD
```bash
# /etc/modprobe.d/pve-blacklist.conf
blacklist amdgpu
blacklist radeon
```

### ROM files en /usr/share/kvm/
```
vbios_6900HX.bin        # VBIOS extraido de la tabla VFCT del host
AMDGopDriver_6900HX.rom # GOP driver para el device de audio
```

> Para extraer el vbios del host, usar el script `dump_vbios.py` de este repo.

---

## 2. Configuracion de la VM

### Parametros esenciales (qm set)

```bash
qm set <VMID> --bios ovmf
qm set <VMID> --machine pc-q35-10.1                      # SIN viommu
qm set <VMID> --cpu host
qm set <VMID> --vga none                                   # Sin GPU virtual
qm set <VMID> --args '-cpu host,-hypervisor,kvm=off,+invtsc'
qm set <VMID> --hostpci0 e5:00.0,pcie=1,romfile=vbios_6900HX.bin,x-vga=1
qm set <VMID> --hostpci1 e5:00.1,pcie=1,romfile=AMDGopDriver_6900HX.rom
```

### Explicacion de cada parametro

| Parametro | Proposito |
|-----------|-----------|
| `bios: ovmf` | UEFI, necesario para Windows 11 + TPM |
| `machine: pc-q35-10.1` | Q35 chipset, SIN viommu (rompe DMA del GPU) |
| `vga: none` | Desactiva GPU virtual, solo usa passthrough |
| `args: -cpu host,-hypervisor,kvm=off,+invtsc` | Oculta KVM de Windows (-hypervisor desactiva CPUID hypervisor, kvm=off oculta firma KVM, +invtsc TSC invariante) |
| `hostpci0: ...,x-vga=1` | GPU principal con vbios custom |
| `hostpci1: ...,romfile=AMDGopDriver` | Audio HDMI con GOP driver (CRITICO para evitar Code 43 en OVMF) |

### Errores comunes y fixes

| Error | Causa | Solucion |
|-------|-------|----------|
| `Property 'host-x86_64-cpu.hidden' not found` | QEMU 10.1.2 no soporta `hidden=1` | Usar `kvm=off` en su lugar |
| `Property 'host-x86_64-cpu.vendor-id' not found` | QEMU 10.1.2 no soporta `vendor_id` | Omitir, `-hypervisor` es suficiente |
| Windows Code 43 | iGPU no inicializa bien | Reiniciar el HOST fisico (bug de reset AMD) |
| `viommu=virtio` | Rompe DMA del GPU | Quitar viommu del machine type |

---

## 3. Dentro de Windows

1. Instalar **VirtIO drivers** (virtio-win-guest-tools.exe)
2. Instalar **AMD GPU drivers** - usar el **instalador OFFLINE** (el online detecta VM y falla)
3. Instalar **[RadeonResetBugFix](https://github.com/inga-lovinde/RadeonResetBugFix/releases)** service

---

## 4. Para clonar desde el template (VM 108)

El template ya tiene aplicado:
- `args: -cpu host,-hypervisor,kvm=off,+invtsc`
- `machine: pc-q35-10.1` (sin viommu)
- `bios: ovmf`

Al clonar, solo falta anadir:
```bash
qm set <NEW_VMID> --vga none
qm set <NEW_VMID> --hostpci0 e5:00.0,pcie=1,romfile=vbios_6900HX.bin,x-vga=1
qm set <NEW_VMID> --hostpci1 e5:00.1,pcie=1,romfile=AMDGopDriver_6900HX.rom
```

> Solo una VM puede usar el GPU a la vez. Asegurate que la otra VM este apagada.

---

## 5. Verificacion rapida

```bash
# Ver que el GPU esta en vfio-pci
lspci -ks e5:00.0
# Debe mostrar: Kernel driver in use: vfio-pci

# Ver config de la VM
qm config <VMID>

# Ver linea de comandos QEMU generada
qm showcmd <VMID> --pretty | grep -E 'cpu|vga|vfio'

# Iniciar VM
qm start <VMID>
```
