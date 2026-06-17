# AMD Radeon 680M iGPU Passthrough

```
Proxmox:  9.1.9
Kernel:   7.0.0-3-pve
QEMU:     10.1.2 (pve-qemu-kvm 10.1.2-7)
swtpm:    0.8.0+pve3
```

> **Esto solo aplica a Proxmox 9.x con QEMU 10.x.**
> Si estas en Proxmox 7 u 8 con QEMU 8.x, busca las guias clasicas
> ([isc30/ryzen-gpu-passthrough-proxmox](https://github.com/isc30/ryzen-gpu-passthrough-proxmox)).
> Los flags `hidden=1` y `vendor_id=AuthenticAMD` solo funcionan en QEMU <=8.x.

## Hardware

- CPU: AMD Ryzen 7 PRO 6850H con Radeon Graphics
- iGPU: Radeon 680M [1002:1681]
- Audio: Radeon HDMI Audio [1002:1640]
- PCI Address: e5:00.0 (GPU) / e5:00.1 (Audio)

---

## Por que falla (y por que las guias viejas ya no sirven)

El 99% de los tutoriales de GPU passthrough en Proxmox fueron escritos para
QEMU 7.x/8.x (Proxmox 7/8). Proxmox 9.1 viene con **QEMU 10.1.2**, que cambio
cosas importantes:

### 1. `hidden=1` ya no existe en QEMU 10.x

El tipico `args: -cpu host,hidden=1` que recomiendan todas las guias produce:

```
kvm: can't apply global host-x86_64-cpu.hidden=1:
Property 'host-x86_64-cpu.hidden' not found
```

QEMU 10.x reorganizo los tipos de CPU como objetos QOM (`host-x86_64-cpu`)
y la propiedad `hidden` fue eliminada. **El reemplazo es `kvm=off`** que hace
exactamente lo mismo: ocultar la firma del hypervisor KVM para que Windows
no detecte que corre en una VM.

### 2. `vendor_id` ya no existe en QEMU 10.x

El spoof del vendor string (`vendor_id=AuthenticAMD`) tambien fue removido.
El flag `-hypervisor` lo reemplaza: desactiva el CPUID bit que identifica
al hypervisor.

### 3. La iGPU AMD 680M necesita ROM custom para OVMF/UEFI

A diferencia de GPUs dedicadas NVIDIA/AMD, las iGPU de laptop no tienen
un VBIOS independiente accesible. El VBIOS esta incrustado en la tabla
ACPI `VFCT` del firmware del host. Hay que **extraerlo manualmente** con
el script `dump_vbios.py` y pasarlo como `romfile=` en hostpci0.

### 4. El dispositivo de audio HDMI necesita AMDGopDriver.rom

En modo UEFI (OVMF), si solo se pasa la GPU sin ROM para el audio, Windows
lanza **Code 43** y el GPU no funciona. El archivo `AMDGopDriver_*.rom` es
el GOP driver para el controlador de audio HDMI, extraido del firmware AMD.
**Sin esto, el passthrough falla aunque todo lo demas este bien.**

### 5. `viommu=virtio` rompe el DMA de la GPU

Proxmox 9 por defecto anade `viommu=virtio` al machine type en VMs Windows 11.
Esto implementa un IOMMU virtual que interfiere con el DMA directo que necesita
la GPU fisica. Hay que forzar `machine: pc-q35-10.1` (sin viommu).

### 6. AMD Reset Bug

Las iGPU AMD RDNA2/RDNA3 no se reinician correctamente al apagar la VM.
Al intentar iniciar otra VM que use el mismo GPU, puede fallar. La unica
solucion real es **reiniciar el host fisico**. El modulo `vendor-reset`
ayuda pero no es 100% fiable.

### Resumen: la formula que funciona

```
args:   -cpu host,-hypervisor,kvm=off,+invtsc   (NO hidden=1, NO vendor_id)
machine: pc-q35-10.1                            (NO viommu)
hostpci0: romfile=vbios_XXXX.bin,x-vga=1        (VBIOS custom extraido del host)
hostpci1: romfile=AMDGopDriver_XXXX.rom         (GOP driver de audio, CRITICO)
vga: none                                       (sin GPU virtual)
```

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
