#!/usr/bin/env python3
"""Build Xenosaga Episode I: Recompiled from the player's own disc image.

This package ships no game code. This script takes your Xenosaga Episode I
(USA, SLUS-20469) disc image and builds the PC version on your machine:

  1. check the disc and copy the game program and overlays out of it
  2. download PS2Recomp (the open-source recompiler) and apply the port's patch
  3. build the recompiler tools
  4. recompile the game program into C++
  5. build the game (the long step: 15-30 minutes)
  6. copy the finished game into the output folder
  7. tune for speed: the game plays its opening by itself for a few minutes
     while it notes the graphics (VU1) routines it runs, then fast versions of
     them are built in. Roughly doubles the frame rate of a fresh build.

Each step is skipped when it is already done, so an interrupted build picks up
where it stopped. The standalone launcher uses MSYS2's MINGW64 environment.
For a native WinLibs build, see --toolchain portable and --help.

Usage:
  python tools/build_from_iso.py --iso <disc.iso> [--work DIR] [--out DIR] [--no-tune]
  python tools/build_from_iso.py --optimize
        rebuild with the graphics routines the game noted while you played
        (<out>/vu1_blocks.vbl; kept in <work>/vu1blocks so none are lost)

Progress lines start with "@@" for the launcher: "@@STEP n/m text",
"@@DONE", "@@ERROR text".
"""
import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from portable_build import (PGS_REVISIONS, PS2RECOMP_COMMIT, RUNTIME_FETCH_SOURCES,
                            TOOL_FETCH_SOURCES, PortableBuild, cmake_cache_key, cmake_path)
from portable_pe import dll_closure
from registrar import verify_pe

PORT = Path(__file__).resolve().parents[1]
PS2RECOMP_URL = "https://github.com/ran-j/PS2Recomp.git"
# SHA-1 of SLUS_204.69 on the retail USA disc (Redump "Xenosaga Episode I -
# Der Wille zur Macht (USA)"). Only a fingerprint; no game data.
SLUS_SHA1 = "fd206d5715a322830f7fa9285fb4a09276ac2a63"
GAME_FILES = ["SYSTEM.CNF", "SLUS_204.69", "OV01.OVL", "OV02.OVL", "OV10.OVL", "OV11.OVL", "OV12.OVL"]
TUNE_SCRIPT = PORT / "inputs" / "newgame-to-tutorial.txt"  # controller script: new game to the tutorial
TUNE_SECONDS = 210
SECTOR = 2048
total_steps = 7


def step(n, text):
    print(f"@@STEP {n}/{total_steps} {text}", flush=True)


def fail(text):
    print(f"@@ERROR {text}", flush=True)
    sys.exit(1)


def run(cmd, cwd=None, env=None):
    print("$ " + " ".join(str(c) for c in cmd), flush=True)
    try:
        result = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env)
    except OSError as error:
        fail(f"could not start {cmd[0]}: {error}")
    if result.returncode != 0:
        fail(f"command failed ({result.returncode}): {Path(str(cmd[0])).name}")


# --- ISO 9660 ------------------------------------------------------------------

def iso_root_files(f):
    """Root directory of an ISO 9660 image: {NAME: (sector, size)}."""
    f.seek(16 * SECTOR)
    pvd = f.read(SECTOR)
    if pvd[1:6] != b"CD001":
        fail("this file is not a disc image (no ISO 9660 header)")
    root = pvd[156:190]
    extent, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
    f.seek(extent * SECTOR)
    data = f.read(size)
    files = {}
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:  # records don't cross sectors; skip to the next one
            pos = (pos // SECTOR + 1) * SECTOR
            continue
        rec = data[pos:pos + length]
        name = rec[33:33 + rec[32]].decode("ascii", "replace").split(";")[0]
        files[name.upper()] = (struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0])
        pos += length
    return files


def extract_game_files(iso: Path, dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    with iso.open("rb") as f:
        files = iso_root_files(f)
        missing = [n for n in GAME_FILES if n not in files]
        if missing:
            fail("this disc is missing " + ", ".join(missing) + " - is it Xenosaga Episode I (USA)?")
        for name in GAME_FILES:
            sector, size = files[name]
            f.seek(sector * SECTOR)
            (dest / name).write_bytes(f.read(size))
    digest = hashlib.sha1((dest / "SLUS_204.69").read_bytes()).hexdigest()
    if digest != SLUS_SHA1:
        fail("this is not the USA release of Xenosaga Episode I (SLUS-20469), or the image is damaged "
             f"(fingerprint {digest})")
    print("disc checked: Xenosaga Episode I (USA)", flush=True)


# --- build ---------------------------------------------------------------------

class Build:
    def __init__(self, args):
        self.args = args
        self.work = Path(args.work).resolve()
        self.out = Path(args.out).resolve()
        self.patch = PORT / "patches" / "ps2recomp-runtime.patch"
        self.portable = PortableBuild(args, os.environ) if args.toolchain == "portable" else None
        self.pgs = PortableBuild.directory(args.pgs_source, "--pgs-source", "gs/shaders/slangmosh.hpp") \
            if args.enable_vulkan else None
        if args.pgs_source and self.pgs is None:
            raise ValueError("--pgs-source requires --enable-vulkan")
        if self.portable:
            env = self.portable.env
            self.cmake = self.portable.tools["cmake"]
            self.git = self.portable.tools["git"]
            self.objdump = self.portable.tools["objdump"]
            patch_key = hashlib.sha256(self.patch.read_bytes()).hexdigest()[:24]
            self.ps2recomp = self.work / "portable" / f"PS2Recomp-{patch_key}"
            self.runtime_dirs = self.portable.runtime_dirs
        else:
            msys = Path(os.environ.get("MSYS2_ROOT", r"C:\msys64"))
            env = dict(os.environ)
            self.runtime_dirs = [msys / "mingw64" / "bin"]
            env["PATH"] = os.pathsep.join([str(self.runtime_dirs[0]), str(msys / "usr" / "bin"), env.get("PATH", "")])
            self.cmake, self.git, self.objdump = "cmake", "git", "objdump"
            self.ps2recomp = self.work / "PS2Recomp"
        env["XS_ROOT"] = str(self.work)
        env["XS_PORT"] = str(PORT)
        env["PS2RECOMP"] = str(self.ps2recomp)
        self.env = env
        if self.portable:
            self.jobs = ["--parallel", str(args.jobs or min(os.cpu_count() or 1, 8))]
        else:
            self.jobs = ["-j", str(args.jobs)] if args.jobs else []
        self.py = sys.executable
        self.gamefiles = self.work / "gamefiles"
        self.tools_options = self.cmake_options(runtime=False)
        self.runtime_options = self.cmake_options(runtime=True)
        self.tools_build = self.build_dir("build-tools", self.tools_options)
        self.runtime_build = self.build_dir("build-runtime", self.runtime_options)
        self.blocks_dir = self.work / "vu1blocks"

    def build_dir(self, name, options):
        if not self.portable and (name == "build-tools" or not self.pgs):
            return self.ps2recomp / name
        key = cmake_cache_key([str(self.cmake), *options], self.cmake if self.portable else None)
        return self.ps2recomp / f"{name}-{key}"

    def cmake_options(self, *, runtime):
        options = [
            "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF",
            "-DPS2X_DISABLE_IPO=ON", "-DPS2X_BUILD_STUDIO=OFF", "-DPS2X_BUILD_TEST=OFF",
            f"-DPS2X_BUILD_RUNTIME={'ON' if runtime else 'OFF'}",
            f"-DPS2X_BUILD_RECOMP={'OFF' if runtime else 'ON'}",
            f"-DPS2X_BUILD_ANALYZER={'OFF' if runtime else 'ON'}",
        ]
        if not self.portable and not runtime:
            options.remove("-DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF")
            options.remove("-DPS2X_DISABLE_IPO=ON")
        if self.portable:
            deps = RUNTIME_FETCH_SOURCES if runtime else TOOL_FETCH_SOURCES
            options.extend(self.portable.cmake_options(deps))
        if runtime:
            options.extend([
                "-DPS2X_ENABLE_AGRESSIVE_LOGS=OFF", "-DPS2X_SHOW_WINDOWS_CONSOLE=OFF",
                "-DCMAKE_CXX_FLAGS=-msse4.2 -mavx2 -Wa,-mbig-obj",
                f"-DPS2X_ENABLE_PGS={'ON' if self.pgs else 'OFF'}",
                f"-DPS2X_PGS_SOURCE_DIR:PATH={cmake_path(self.pgs) if self.pgs else ''}",
                "-DPS2X_FFMPEG_USE_PKGCONFIG=" + ("OFF" if self.portable else "ON"),
            ])
            if self.portable:
                options.extend([
                    f"-DPS2X_FFMPEG_PREFIX:PATH={cmake_path(self.portable.ffmpeg)}",
                    "-DPS2X_ENABLE_SCCACHE=OFF",
                ])
        return options

    def check_revision(self, source, expected):
        result = subprocess.run([self.git, "-C", source, "rev-parse", "HEAD"],
                                env=self.env, capture_output=True, text=True, errors="replace")
        if result.returncode:
            fail(f"could not verify the Git checkout at {source} ({result.returncode}): {result.stderr.strip()}")
        if result.stdout.strip() != expected:
            fail(f"{source} must be at {expected}; found {result.stdout.strip()}")

    def check_tools(self):
        if self.portable:
            self.check_revision(self.portable.ps2_source, PS2RECOMP_COMMIT)
            for compiler in ("gcc", "g++"):
                result = subprocess.run([self.portable.tools[compiler], "-dumpmachine"], env=self.env,
                                        check=True, capture_output=True, text=True)
                if result.stdout.strip() != "x86_64-w64-mingw32":
                    fail(f"--toolchain-bin must contain x86-64 MinGW-w64 {compiler}")
        else:
            for tool in ("gcc", "cmake", "ninja", "git", "objdump"):
                path = shutil.which(tool, path=self.env["PATH"])
                if not path:
                    fail(f"the build tools are not installed ({tool} missing); use the launcher's Install button")
                if tool in ("cmake", "git", "objdump"):
                    setattr(self, tool, path)
        if self.pgs:
            for path, revision in PGS_REVISIONS.items():
                self.check_revision(self.pgs / path, revision)
            run([self.git, "-C", self.pgs, "apply", "--reverse", "--check",
                 PORT / "patches" / "parallel-gs.patch"], env=self.env)

    def cmake_configure(self, build_dir, options):
        run([self.cmake, "-S", self.ps2recomp, "-B", build_dir, "-G", "Ninja", *options], env=self.env)

    def cmake_build(self, build_dir, *targets):
        run([self.cmake, "--build", build_dir, "--target", *targets, *self.jobs], env=self.env)

    def disc(self):
        step(1, "Checking your disc and copying the game files")
        if not self.args.iso:
            if (self.gamefiles / "SLUS_204.69").exists():
                print("already done", flush=True)
                return
            fail("no disc image given")
        extract_game_files(Path(self.args.iso), self.gamefiles)

    def recompiler(self, *, report_progress=True):
        if report_progress:
            step(2, "Preparing the recompiler (PS2Recomp)")
        stamp = self.ps2recomp / ".xs_patched"
        patch_digest = hashlib.sha256(self.patch.read_bytes()).hexdigest()
        expected_stamp = f"{PS2RECOMP_COMMIT} {patch_digest}"
        if stamp.exists():
            self.check_revision(self.ps2recomp, PS2RECOMP_COMMIT)
            recorded = stamp.read_text().strip()
            if recorded not in ("ok", expected_stamp):
                fail(f"runtime patch changed at {self.ps2recomp}; "
                     "preserve the old checkout outside the build path before rebuilding")
            result = subprocess.run(
                [self.git, "apply", "--reverse", "--check", self.patch],
                cwd=self.ps2recomp, env=self.env,
                capture_output=True, text=True, errors="replace")
            if result.returncode:
                fail(f"runtime patch verification failed at {self.ps2recomp}; "
                     "preserve the old checkout outside the build path before rebuilding")
            stamp.write_text(expected_stamp + "\n")
            print("already done", flush=True)
            return
        if self.ps2recomp.exists():
            shutil.rmtree(self.ps2recomp)  # a half-finished download of ours; fetched again
        self.ps2recomp.parent.mkdir(parents=True, exist_ok=True)
        source = self.portable.ps2_source if self.portable else PS2RECOMP_URL
        run([self.git, "clone", "--quiet", source, self.ps2recomp], env=self.env)
        run([self.git, "-c", "advice.detachedHead=false", "checkout", "--quiet", PS2RECOMP_COMMIT],
            cwd=self.ps2recomp, env=self.env)
        run([self.git, "apply", "--whitespace=nowarn", self.patch],
            cwd=self.ps2recomp, env=self.env)
        stamp.write_text(expected_stamp + "\n")

    def recompiler_tools(self):
        step(3, "Building the recompiler tools")
        self.cmake_configure(self.tools_build, self.tools_options)
        self.cmake_build(self.tools_build, "ps2_recomp", "ps2_analyzer")

    def recompile(self):
        step(4, "Recompiling the game program")
        if (self.work / "recomp" / "output" / "register_functions.cpp").exists():
            print("already done", flush=True)
        else:
            run([self.py, PORT / "tools" / "setup_recomp.py", self.gamefiles, "--bin", self.tools_build], env=self.env)
        self.assemble()

    def assemble(self):
        # Fast graphics routines collected so far (see tune/optimize).
        logs = sorted(self.blocks_dir.glob("*.vbl")) if self.blocks_dir.exists() else []
        if logs:
            run([self.py, PORT / "tools" / "vu1gen.py", *logs], env=self.env)
        run([self.py, PORT / "tools" / "assemble.py", "--elf", self.gamefiles / "SLUS_204.69"], env=self.env)

    def compile_game(self, n=5, text="Building the game (15-30 minutes; it is fine to leave this running)"):
        step(n, text)
        self.cmake_configure(self.runtime_build, self.runtime_options)
        self.cmake_build(self.runtime_build, "ps2EntryRunner")

    def install(self, n=6):
        step(n, "Copying the finished game")
        exe = self.runtime_build / "ps2xRuntime" / "ps2EntryRunner.exe"
        if not exe.exists():
            fail("the build finished without producing the game program")
        try:
            verify_pe(exe, self.gamefiles / "SLUS_204.69", self.objdump, env=self.env)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            fail(f"Registrar preflight failed: {error}")
        if self.portable:
            dlls = dll_closure(exe, self.runtime_dirs, self.portable.system_dir, self.objdump, self.env)
        else:
            dlls = imported_dlls(exe, self.runtime_dirs, self.objdump, self.env)
        self.out.mkdir(parents=True, exist_ok=True)
        target = self.out / "XenosagaRecomp.exe"
        if target.exists():
            target.replace(self.out / "XenosagaRecomp.exe.previous")
        shutil.copy2(exe, target)
        shutil.copy2(self.gamefiles / "SLUS_204.69", self.out / "SLUS_204.69")
        for source in dlls.values():
            shutil.copy2(source, self.out / source.name)
        print(f"copied {len(dlls)} libraries", flush=True)

    def collect_blocks(self):
        """Keep the routines the game noted (it only notes ones not built in yet)."""
        vbl = self.out / "vu1_blocks.vbl"
        if not vbl.exists() or vbl.stat().st_size == 0:
            return False
        self.blocks_dir.mkdir(parents=True, exist_ok=True)
        vbl.replace(self.blocks_dir / time.strftime("blocks_%Y%m%d_%H%M%S.vbl"))
        return True

    def tune(self):
        if not TUNE_SCRIPT.is_file():
            step(7, "Automatic tuning skipped: training script unavailable")
            print("Play the game, then use Optimize in the launcher.", flush=True)
            return

        step(7, "Tuning for speed: the game plays its opening by itself for about 4 minutes "
                "(you can watch; please don't press anything)")
        if not self.args.iso:
            fail("tuning needs the disc image")
        env = dict(self.env)
        env["XS_DISC_IMAGE"] = str(Path(self.args.iso).resolve())
        env["XS_NO_SOUND"] = "0"
        env["PS2X_VU1_BLOCKLOG"] = str(self.out / "vu1_blocks.vbl")
        env["PS2X_INPUT_SCRIPT"] = str(TUNE_SCRIPT)
        with open(self.out / "tuning.log", "w") as log:
            game = subprocess.Popen([str(self.out / "XenosagaRecomp.exe"), str(self.out / "SLUS_204.69")],
                                    cwd=self.out, env=env, stdout=log, stderr=subprocess.STDOUT)
            deadline = time.time() + TUNE_SECONDS
            while time.time() < deadline and game.poll() is None:
                time.sleep(1)
            if game.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(game.pid)], capture_output=True)
                game.wait()
        if not self.collect_blocks():
            print("the game noted no graphics routines; skipping", flush=True)
            return
        self.assemble()
        global total_steps
        self.compile_game(7, "Tuning for speed: building the fast routines in (a few minutes)")
        self.install(7)

    def optimize(self):
        if not (self.gamefiles / "SLUS_204.69").is_file():
            fail("optimization requires an existing local game build")
        if not (self.work / "recomp" / "output" / "register_functions.cpp").is_file():
            fail("optimization requires existing recompiled game code")
        self.recompiler(report_progress=False)
        global total_steps
        total_steps = 3
        step(1, "Collecting the graphics routines the game noted while you played")
        if not self.collect_blocks() and not (self.blocks_dir.exists() and any(self.blocks_dir.glob("*.vbl"))):
            fail("nothing to optimize yet: play the game for a while first")
        self.assemble()
        self.compile_game(2, "Building the fast routines in (a few minutes)")
        self.install(3)


def imported_dlls(exe, search_dirs, objdump, env):
    """Follow PE imports found in the chosen FFmpeg/MinGW bin directories."""
    seen, queue, dlls = set(), [exe], {}
    while queue:
        source = queue.pop()
        listing = subprocess.run([objdump, "-p", str(source)], check=True, capture_output=True,
                                 text=True, errors="replace", env=env).stdout
        for line in listing.splitlines():
            if "DLL Name:" not in line:
                continue
            name = line.split("DLL Name:", 1)[1].strip()
            if not name or Path(name).name != name:
                fail(f"invalid PE import name {name!r} in {source}")
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            for directory in search_dirs:
                candidate = directory / name
                if candidate.is_file():
                    dlls[key] = candidate
                    queue.append(candidate)
                    break
    return dlls


def parse_args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso", help="your Xenosaga Episode I (USA) disc image")
    ap.add_argument("--work", default=str(PORT / "work"), help="build folder (several GB)")
    ap.add_argument("--out", default=str(PORT / "game"), help="where the finished game goes")
    ap.add_argument("--jobs", type=int, default=0,
                    help="parallel compile jobs (portable: up to eight; MSYS2: existing default)")
    ap.add_argument("--no-tune", action="store_true", help="skip the speed tuning run after the first build")
    ap.add_argument("--optimize", action="store_true",
                    help="build in the graphics routines the game noted while you played")
    ap.add_argument("--toolchain", choices=("msys2", "portable"), default="msys2")
    ap.add_argument("--toolchain-bin", help="portable WinLibs bin directory")
    ap.add_argument("--cmake", help="explicit portable cmake.exe; defaults to the WinLibs bin")
    ap.add_argument("--ninja", help="explicit portable ninja.exe; defaults to the WinLibs bin")
    ap.add_argument("--git", help="explicit native git.exe; defaults to the WinLibs bin")
    ap.add_argument("--ffmpeg-prefix", help="portable FFmpeg prefix (include, lib, bin)")
    ap.add_argument("--ps2recomp-source", help="local Git checkout at the pinned PS2Recomp commit")
    ap.add_argument("--dependency-sources", help="directory containing reviewed FetchContent source trees")
    ap.add_argument("--enable-vulkan", action="store_true", help="include Vulkan alongside OpenGL and CPU")
    ap.add_argument("--pgs-source", help="local pinned and patched paraLLEl-GS checkout")
    args = ap.parse_args(argv)
    if args.jobs < 0:
        ap.error("--jobs cannot be negative")
    if args.toolchain == "portable" and args.jobs > 8:
        ap.error("portable mode supports at most eight compile jobs")
    if args.toolchain == "msys2" and any((args.toolchain_bin, args.cmake, args.ninja, args.git,
                                         args.ffmpeg_prefix, args.ps2recomp_source, args.dependency_sources)):
        ap.error("explicit portable tool and dependency paths require --toolchain portable")
    return args


def main():
    global total_steps
    args = parse_args()

    # Build at low priority (the compilers inherit it): the PC stays usable,
    # and a game played meanwhile isn't starved of CPU.
    if os.name == "nt":
        import ctypes
        BELOW_NORMAL_PRIORITY_CLASS = 0x4000
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)

    build = Build(args)
    build.check_tools()
    if args.optimize:
        build.optimize()
    else:
        first_build = not (build.out / "XenosagaRecomp.exe").exists()
        tune = first_build and not args.no_tune
        total_steps = 7 if tune else 6
        build.disc()
        build.recompiler()
        build.recompiler_tools()
        build.recompile()
        build.compile_game()
        build.install()
        if tune:
            build.tune()
    print("@@DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        fail(str(error))
