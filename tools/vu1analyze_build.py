#!/usr/bin/env python3
"""Build a developer tool (default: port/tools/vu1analyze.cpp) against an existing vu1_replay build tree, reusing
ninja's exact compile and link commands for vu1_replay (same flags, same libps2_runtime.a and generated-block object).
Usage: vu1analyze_build.py <build-dir> [tool.cpp] [out-name]   -> <build-dir>/a07/<out-name> (default vu1analyze)"""
import shlex, subprocess, sys
from pathlib import Path

build = Path(sys.argv[1]).resolve()
src = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parent / 'vu1analyze.cpp').resolve()
cmds = subprocess.run(['ninja', '-C', str(build), '-t', 'commands', 'ps2xRuntime/vu1_replay'],
                      check=True, capture_output=True, text=True).stdout.splitlines()
compile_cmd = [c for c in cmds if 'tools/vu1_replay.cpp' in c and ' -c ' in c]
link_cmd = [c for c in cmds if '-o ps2xRuntime/vu1_replay ' in c]
assert len(compile_cmd) == 1 and len(link_cmd) == 1, (len(compile_cmd), len(link_cmd))
name = sys.argv[3] if len(sys.argv) > 3 else 'vu1analyze'
(build / 'a07').mkdir(exist_ok=True)
obj_old = 'ps2xRuntime/CMakeFiles/vu1_replay.dir/tools/vu1_replay.cpp.o'
obj_new = f'a07/{name}.o'
cc = shlex.split(compile_cmd[0])
cc = [obj_new if a == obj_old else a for a in cc]
cc = [a for a in cc if a != '-MD']
# replace the source argument
cc = [str(src) if a.endswith('tools/vu1_replay.cpp') else a for a in cc]
# drop dependency file args that follow -MT/-MF
clean = []
skip = False
for a in cc:
    if skip:
        skip = False
        continue
    if a in ('-MT', '-MF'):
        skip = True
        continue
    clean.append(a)
print('compile:', ' '.join(clean)[:300], '...')
subprocess.run(clean, check=True, cwd=build)
lk = link_cmd[0].replace(obj_old, obj_new).replace('-o ps2xRuntime/vu1_replay ', f'-o a07/{name} ')
if len(sys.argv) > 4:
    # Extra generated native-block TU (e.g. synthetic fuzz blocks): compiled with the exact command of the
    # production generated TU, then linked next to it (anonymous-namespace symbols, keyed registration).
    extra = Path(sys.argv[4]).resolve()
    gen_cmd = [c for c in cmds if 'src/runner/xenosaga_vu1_blocks.cpp' in c and ' -c ' in c]
    assert len(gen_cmd) == 1
    gobj_old = 'ps2xRuntime/CMakeFiles/vu1_replay.dir/src/runner/xenosaga_vu1_blocks.cpp.o'
    gobj_new = f'a07/{name}.extra.o'
    gc = shlex.split(gen_cmd[0])
    gc = [gobj_new if a == gobj_old else a for a in gc if a != '-MD']
    gc = [str(extra) if a.endswith('src/runner/xenosaga_vu1_blocks.cpp') else a for a in gc]
    gclean, skip = [], False
    for a in gc:
        if skip:
            skip = False
            continue
        if a in ('-MT', '-MF'):
            skip = True
            continue
        gclean.append(a)
    subprocess.run(gclean, check=True, cwd=build)
    lk = lk.replace(f' {obj_new} ', f' {obj_new} {gobj_new} ')
subprocess.run(['bash', '-c', lk], check=True, cwd=build)
print('built', build / f'a07/{name}')
