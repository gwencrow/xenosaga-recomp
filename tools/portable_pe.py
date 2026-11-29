"""Inspect the explicit FFmpeg and MinGW DLL closure using GNU objdump."""

import hashlib
import re
import subprocess


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pe_imports(path, objdump, env):
    listing = subprocess.run([objdump, "-f", "-p", path], check=True, capture_output=True,
                             text=True, errors="replace", env=env).stdout
    if "file format pei-x86-64" not in listing or not re.search(r"^Magic\s+020b\b", listing, re.M):
        raise ValueError(f"expected Windows x64 PE32+ binary: {path}")
    delay = re.search(r"^Entry d\s+([0-9a-f]+)\s+([0-9a-f]+)\s", listing, re.M | re.I)
    if not delay or any(int(field, 16) for field in delay.groups()):
        raise ValueError(f"unsupported or unreadable PE delay imports: {path}")
    imports = set()
    for match in re.finditer(r"^\s*DLL Name:\s*(\S[^\r\n]*)", listing, re.M):
        name = match[1].strip().lower()
        if not re.fullmatch(r"[a-z0-9_.+-]+\.dll", name):
            raise ValueError(f"invalid PE import {name!r} in {path}")
        imports.add(name)
    return listing, imports


def dll_closure(exe, search_dirs, system_dir, objdump, env, record=None):
    """Resolve non-system imports and reject ambiguous or POSIX-emulation DLLs."""
    queue, copied = [exe], {}
    while queue:
        path = queue.pop()
        listing, imports = pe_imports(path, objdump, env)
        if record:
            record(path.name, listing)
        for name in sorted(imports):
            if name in copied:
                continue
            if name.startswith(("msys-", "cygwin")):
                raise ValueError(f"unexpected POSIX emulation DLL {name} imported by {path.name}")
            candidates = [directory / name for directory in search_dirs if (directory / name).is_file()]
            system = (system_dir / name).is_file() or name.startswith(("api-ms-win-", "ext-ms-win-"))
            if system:
                if candidates:
                    raise ValueError(f"private library shadows system DLL {name}: {candidates}")
                continue
            if not candidates:
                raise ValueError(f"unresolved DLL {name} imported by {path.name}; searched {search_dirs}")
            if len(candidates) > 1 and len({sha256(dll) for dll in candidates}) > 1:
                raise ValueError(f"conflicting copies of {name}: {candidates}; review the FFmpeg and WinLibs prefixes")
            copied[name] = candidates[0]
            queue.append(candidates[0])
    return copied
