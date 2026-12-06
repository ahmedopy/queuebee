from pathlib import Path
import shutil
from datetime import datetime

path = Path(
    "../frontend/src/app/q/[businessSlug]/[branchSlug]/page.jsx"
)

source = path.read_text(encoding="utf-8-sig")

old = "crypto.randomUUID()"

if source.count(old) != 1:
    raise RuntimeError("Source mismatch. No changes made.")

helper = """
function generateRequestId() {
  if (typeof globalThis.crypto.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }

  const bytes = globalThis.crypto.getRandomValues(
    new Uint8Array(16)
  );

  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  const hex = Array.from(
    bytes,
    byte => byte.toString(16).padStart(2, '0')
  ).join('');

  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20, 32),
  ].join('-');
}

"""

fixed = source.replace(old, "generateRequestId()")

marker = "export default function PublicJoin()"

if fixed.count(marker) != 1:
    raise RuntimeError("Component source mismatch.")

fixed = fixed.replace(marker, helper + marker, 1)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

shutil.copy2(
    path,
    path.with_name(f"page.jsx.pre_lan_{stamp}.bak")
)

path.write_text(fixed, encoding="utf-8")

print("LAN_QR_COMPATIBILITY: SUCCESS")
print("Secure UUID generation preserved.")
print("Database unchanged.")
