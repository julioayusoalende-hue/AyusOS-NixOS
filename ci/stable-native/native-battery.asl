/* QEMU synthetic AC-off battery only. No product or physical hardware claim. */
DefinitionBlock ("", "SSDT", 2, "AYUSOS", "LABBATRY", 0x00000001)
{
    Scope (\_SB)
    {
        Device (LABA)
        {
            Name (_HID, "ACPI0003")
            Name (_UID, 0x90)
            Method (_STA, 0, NotSerialized) { Return (0x0F) }
            Method (_PSR, 0, NotSerialized) { Return (Zero) }
        }
        Device (LABB)
        {
            Name (_HID, EisaId ("PNP0C0A"))
            Name (_UID, 0x91)
            Method (_STA, 0, NotSerialized) { Return (0x1F) }
            Method (_BIF, 0, NotSerialized)
            {
                Return (Package (0x0D)
                {
                    Zero, 50000, 50000, One, 11000, 5000, 1000, One, One,
                    "SyntheticBattery", "LAB", "LION", "AyusOS"
                })
            }
            Method (_BST, 0, NotSerialized)
            {
                Return (Package (0x04) { One, 1000, 25000, 11000 })
            }
        }
    }
}
