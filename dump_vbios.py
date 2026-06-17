#!/usr/bin/env python3
"""
Extrae el VBIOS de la tabla ACPI VFCT para AMD iGPU.
Ejecutar como root en el host Proxmox.

Uso:
    python3 dump_vbios.py
    cp vbios_*.bin /usr/share/kvm/
"""
import struct
import hashlib
import sys

VFCT_PATH = "/sys/firmware/acpi/tables/VFCT"

def main():
    with open(VFCT_PATH, "rb") as f:
        data = f.read()

    table_len = struct.unpack_from("<I", data, 4)[0]
    vbios_offset = struct.unpack_from("<I", data, 0x34)[0]
    print(f"TableLen: {table_len}, VBIOSOffset: {vbios_offset:#x}")

    offset = vbios_offset
    while offset < table_len:
        if len(data) - offset < 30:
            break
        pci_bus, pci_dev, pci_fn, vendor, device = struct.unpack_from(
            "<IIIHH", data, offset
        )
        img_len = struct.unpack_from("<I", data, offset + 0x14)[0]
        if img_len == 0:
            break

        name = f"vbios_{vendor:04x}_{device:04x}.bin"
        content = data[offset + 30 : offset + 30 + img_len]
        path = f"/tmp/{name}"

        with open(path, "wb") as out:
            out.write(content)

        sha = hashlib.sha256(content).hexdigest()
        print(
            f"{sha}  {path} ({img_len} bytes) "
            f"PCI {pci_bus:02x}:{pci_dev:02x}.{pci_fn}"
        )
        offset += 30 + img_len

if __name__ == "__main__":
    main()
