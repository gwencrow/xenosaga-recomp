"""Explicit inputs and CMake arguments for the portable MinGW build."""

import hashlib
import os
from pathlib import Path

PS2RECOMP_COMMIT = "e5636981a1c9de368f6b71e819c3dc188dfedbf4"
PGS_REVISIONS = {
    ".": "cc6184af7e0c03da603045ca371ffa5dae9b0655",
    "Granite": "16e7395f6a4858c1783dbf6f521f90b9d5f82ac5",
    "Granite/third_party/volk": "47cddf7ed97b94118a08aacb548a411188e016cc",
    "Granite/third_party/khronos/vulkan-headers": "11d6898377797e07dbd543aaaa367e4465074597",
}
TOOLCHAIN_TOOLS = ("gcc", "g++", "ar", "ranlib", "objcopy", "objdump")
TOOL_FETCH_SOURCES = {
    "elfio": "CMakeLists.txt",
    "toml11": "CMakeLists.txt",
    "fmt": "CMakeLists.txt",
    "libdwarf": "CMakeLists.txt",
    "rabbitizer": "include/rabbitizer.h",
    "nlohmann_json": "CMakeLists.txt",
}
RUNTIME_FETCH_SOURCES = {
    "raylib": "CMakeLists.txt",
    "imgui": "imgui.cpp",
    "rlimgui": "rlImGui.cpp",
}


def cmake_path(path):
    if ";" in str(path):
        raise ValueError(f"CMake paths cannot contain a semicolon: {path}")
    return path.as_posix()


def cmake_cache_key(args, cmake=None):
    """Hash each distinct argument and any explicit tool binary used by CMake."""
    fingerprint = hashlib.sha256()
    for arg in map(str, args):
        fingerprint.update(arg.encode("utf-8") + b"\0")
        variable, separator, value = arg.partition("=")
        if not separator or not variable.endswith(":FILEPATH"):
            continue
        with Path(value).open("rb") as binary:
            fingerprint.update(hashlib.file_digest(binary, "sha256").digest())
    if cmake is not None:
        with cmake.open("rb") as binary:
            fingerprint.update(hashlib.file_digest(binary, "sha256").digest())
    return fingerprint.hexdigest()[:24]


def isolated_environment(parent, tool_dirs):
    # Native children retain OS/user/temp locations. Compiler, pkg-config,
    # CMake, Git and Vulkan overrides are deliberately absent.
    allowed = {"systemroot", "windir", "systemdrive", "comspec", "pathext",
               "temp", "tmp", "userprofile", "localappdata", "appdata", "programdata",
               "processor_architecture", "processor_architew6432", "number_of_processors",
               "commonprogramfiles", "programfiles", "programfiles(x86)", "programw6432"}
    env = {key: value for key, value in parent.items() if key.lower() in allowed}
    windows = next((value for key, value in env.items() if key.lower() == "systemroot"), None)
    path_dirs = list(tool_dirs)
    if windows:
        path_dirs.extend((Path(windows) / "System32", Path(windows)))
    env["PATH"] = os.pathsep.join(str(p) for p in dict.fromkeys(path_dirs))
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["PYTHONUTF8"] = "1"
    return env


class PortableBuild:
    def __init__(self, args, parent):
        if not args.toolchain_bin:
            raise ValueError("portable mode needs --toolchain-bin pointing to the WinLibs bin directory")
        self.bin = Path(args.toolchain_bin).resolve()
        self.tools = {}
        for name in (*TOOLCHAIN_TOOLS, "cmake", "ninja", "git"):
            override = getattr(args, name, None)
            candidate = Path(override) if override else self.bin / f"{name}.exe"
            if candidate.suffix.lower() != ".exe" or not candidate.is_file():
                option = f"--{name}" if name in ("cmake", "ninja", "git") else "--toolchain-bin"
                raise ValueError(f"missing native {name}.exe at {candidate}; check {option}")
            self.tools[name] = candidate.resolve()

        self.env = isolated_environment(parent, [self.bin, *(self.tools[name].parent for name in
                                                              ("cmake", "ninja", "git"))])
        self.ps2_source = self.directory(args.ps2recomp_source, "--ps2recomp-source", "CMakeLists.txt")
        self.ffmpeg = self.directory(args.ffmpeg_prefix, "--ffmpeg-prefix", "include/libavcodec/avcodec.h")
        self.dependencies = self.directory(args.dependency_sources, "--dependency-sources")
        for name, required in (TOOL_FETCH_SOURCES | RUNTIME_FETCH_SOURCES).items():
            if not (self.dependencies / name / required).is_file():
                raise ValueError(f"--dependency-sources needs {name}/{required} under {self.dependencies}")
        self.runtime_dirs = [self.ffmpeg / "bin", self.bin]
        windows = next((value for key, value in self.env.items() if key.lower() == "systemroot"), None)
        if not windows:
            raise ValueError("portable mode needs the native Windows SystemRoot environment variable")
        self.system_dir = Path(windows) / "System32"

    @staticmethod
    def directory(value, option, marker=None):
        path = Path(value).resolve() if value else None
        if path is None or not path.is_dir() or (marker and not (path / marker).is_file()):
            detail = f" containing {marker}" if marker else ""
            raise ValueError(f"{option} needs a directory{detail} (received {value!r})")
        cmake_path(path)
        return path

    def cmake_options(self, deps):
        bindings = {
            "CMAKE_C_COMPILER": "gcc", "CMAKE_CXX_COMPILER": "g++",
            "CMAKE_AR": "ar", "CMAKE_RANLIB": "ranlib",
            "CMAKE_OBJCOPY": "objcopy", "CMAKE_OBJDUMP": "objdump",
            "CMAKE_MAKE_PROGRAM": "ninja", "GIT_EXECUTABLE": "git",
        }
        return [
            *(f"-D{var}:FILEPATH={cmake_path(self.tools[name])}" for var, name in bindings.items()),
            "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
            "-DCMAKE_POLICY_DEFAULT_CMP0170=NEW",
            *(f"-DFETCHCONTENT_SOURCE_DIR_{name.upper()}:PATH={cmake_path(self.dependencies / name)}"
              for name in deps),
        ]
