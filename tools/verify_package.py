import hashlib
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
checks=[]
for line in (root/'checksums.sha256').read_text(encoding='utf-8').splitlines():
    digest,name=line.split('  ',1)
    p=root/name
    checks.append((name,p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==digest))
bad=[n for n,ok in checks if not ok]
print(f'{"FAIL" if bad else "PASS"} {len(checks)-len(bad)}/{len(checks)} files {bad}')
sys.exit(bool(bad))
