"""Turn the externally compiled SPIR-V into an aligned C++ constant."""
import struct
import sys
from pathlib import Path
words = [f"0x{x:08x}" for x, in struct.iter_unpack("<I", Path(sys.argv[1]).read_bytes())]
if words[0] != "0x07230203":
    raise ValueError("Invalid SPIR-V")
body=",\n".join(",".join(words[i:i+8]) for i in range(0,len(words),8))
Path(sys.argv[2]).write_text("constexpr std::uint32_t code[] = {\n"+body+"\n};\n")
