"""Regression test for rebuild_zip_raw.py: unmodified entries in a rebuilt archive must
be byte-identical (full metadata, not just content) to the pristine original -- this is
what distinguishes it from the earlier zipfile-module-based approach, which silently
changed version-needed and external_attr on every entry, even untouched ones."""
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import rebuild_zip_raw as r

ROOT = Path(__file__).parent.parent
PRISTINE = ROOT / "backups" / "base.scs.bak"
STAGING = ROOT / "staging"
TMP_OUT = ROOT / "dist" / "_test_rebuild_raw.scs"

overridden, added = r.rebuild(PRISTINE, STAGING, TMP_OUT)
print(f"Rebuilt: {overridden} overridden, {added} added")

orig = zipfile.ZipFile(PRISTINE)
new = zipfile.ZipFile(TMP_OUT)

bad = new.testzip()
assert bad is None, f"corrupt entry: {bad}"
# New entry count = original + whatever staging/ adds beyond overrides (real added
# missions are expected here, not just test fixtures -- don't assume staging/ is empty).
assert len(new.infolist()) == len(orig.infolist()) + added, (
    f"entry count mismatch: {len(new.infolist())} != {len(orig.infolist())} + {added}")

staged_names = {p.relative_to(STAGING).as_posix() for p in STAGING.rglob("*") if p.is_file()}
checked = 0
for info_o in orig.infolist():
    name = info_o.filename
    info_n = new.getinfo(name)
    if name in staged_names:
        continue  # intentionally different
    assert info_o.create_version == info_n.create_version, f"{name}: create_version differs"
    assert info_o.extract_version == info_n.extract_version, f"{name}: extract_version differs"
    assert info_o.external_attr == info_n.external_attr, f"{name}: external_attr differs"
    assert info_o.date_time == info_n.date_time, f"{name}: date_time differs"
    assert info_o.CRC == info_n.CRC, f"{name}: CRC differs"
    assert info_o.compress_type == info_n.compress_type == zipfile.ZIP_STORED
    assert orig.read(name) == new.read(name), f"{name}: content differs"
    checked += 1

print(f"{checked} unmodified entries confirmed byte-identical (metadata + content) to pristine original.")
orig.close()
new.close()
TMP_OUT.unlink()
print("\nPASSED")
