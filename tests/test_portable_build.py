"""Synthetic tests for standalone and portable build configuration."""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build_from_iso as backend
from portable_build import PGS_REVISIONS, RUNTIME_FETCH_SOURCES, TOOLCHAIN_TOOLS, TOOL_FETCH_SOURCES
from portable_pe import dll_closure, pe_imports


class BuildOptionsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "spaces and café"
        self.bin = self.root / "WinLibs" / "bin"
        self.bin.mkdir(parents=True)
        for name in (*TOOLCHAIN_TOOLS, "ninja", "git", "cmake"):
            (self.bin / f"{name}.exe").write_bytes(name.encode())
        self.cmake = self.root / "Other CMake.exe"
        self.cmake.write_bytes(b"cmake")
        self.deps = self.root / "deps"
        for name, marker in (TOOL_FETCH_SOURCES | RUNTIME_FETCH_SOURCES).items():
            self.touch(self.deps / name / marker)
        self.ffmpeg = self.root / "FFmpeg prefix"
        self.touch(self.ffmpeg / "include/libavcodec/avcodec.h")
        self.source = self.root / "PS2Recomp source"
        self.touch(self.source / "CMakeLists.txt")
        self.pgs = self.root / "PGS source"
        self.touch(self.pgs / "gs/shaders/slangmosh.hpp")
        self.windows = self.root / "Windows"
        parent = patch.dict(os.environ, {
            "SYSTEMROOT": str(self.windows), "PATH": "/ambient/MSYS/bin",
            "CC": "wrong", "CMAKE_GENERATOR": "wrong", "PKG_CONFIG_PATH": "wrong", "GIT_DIR": "wrong",
            "VK_DRIVER_FILES": "wrong", "MSYS2_ROOT": str(self.root / "MSYS two"),
        }, clear=True)
        parent.start()
        self.addCleanup(parent.stop)

    @staticmethod
    def touch(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def portable_args(self, *extra):
        return backend.parse_args([
            "--toolchain", "portable", "--toolchain-bin", str(self.bin), "--cmake", str(self.cmake),
            "--ffmpeg-prefix", str(self.ffmpeg), "--dependency-sources", str(self.deps),
            "--ps2recomp-source", str(self.source), "--work", str(self.root / "work"), "--jobs", "3",
            *extra,
        ])

    def test_explicit_tools_and_child_path(self):
        build = backend.Build(self.portable_args())
        self.assertEqual(build.cmake, self.cmake)
        self.assertEqual(build.git, self.bin / "git.exe")
        self.assertEqual(build.objdump, self.bin / "objdump.exe")
        self.assertEqual(build.env["PATH"].split(os.pathsep),
                         list(map(str, (self.bin, self.root, self.windows / "System32", self.windows))))
        for variable in ("CC", "CMAKE_GENERATOR", "PKG_CONFIG_PATH", "GIT_DIR", "VK_DRIVER_FILES", "MSYS2_ROOT"):
            self.assertNotIn(variable, build.env)
        self.assertEqual(os.environ["CC"], "wrong")

    def test_missing_tools_and_source_diagnostics(self):
        (self.bin / "ninja.exe").unlink()
        with self.assertRaisesRegex(ValueError, r"missing native ninja.exe.*--ninja"):
            backend.Build(self.portable_args())
        self.touch(self.bin / "ninja.exe")
        (self.deps / "imgui" / "imgui.cpp").unlink()
        with self.assertRaisesRegex(ValueError, "needs imgui/imgui.cpp"):
            backend.Build(self.portable_args())

    def test_invalid_prefix_and_combination(self):
        args = self.portable_args("--ffmpeg-prefix", str(self.root / "missing"))
        with self.assertRaisesRegex(ValueError, "ffmpeg-prefix.*include/libavcodec/avcodec.h"):
            backend.Build(args)
        with self.assertRaisesRegex(ValueError, "requires --enable-vulkan"):
            backend.Build(self.portable_args("--pgs-source", str(self.pgs)))
        with self.assertRaisesRegex(ValueError, "pgs-source needs"):
            backend.Build(self.portable_args("--enable-vulkan"))
        with self.assertRaisesRegex(ValueError, "semicolon"):
            backend.cmake_path(self.root / "invalid;leaf")

    def test_native_windows_preflight_errors(self):
        build = backend.Build(self.portable_args())
        other_target = subprocess.CompletedProcess([], 0, "i686-w64-mingw32\n", "")
        with patch.object(build, "check_revision"), patch.object(backend.subprocess, "run", return_value=other_target):
            with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit):
                build.check_tools()
            self.assertIn("x86-64 MinGW-w64 gcc", output.getvalue())
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ValueError, "SystemRoot"):
            backend.Build(self.portable_args())

    def test_vulkan_checks_all_pins_and_patch(self):
        build = backend.Build(self.portable_args("--enable-vulkan", "--pgs-source", str(self.pgs)))
        cross_target = subprocess.CompletedProcess([], 0, "x86_64-w64-mingw32\n", "")
        with patch.object(build, "check_revision") as pins, patch.object(backend, "run") as run, \
             patch.object(backend.subprocess, "run", return_value=cross_target):
            build.check_tools()
        self.assertEqual([call.args for call in pins.call_args_list[1:]],
                         [(self.pgs / name, pin) for name, pin in PGS_REVISIONS.items()])
        self.assertIn("--reverse", run.call_args.args[0])

    def test_commands_treat_spaces_and_unicode_as_one_argument(self):
        build = backend.Build(self.portable_args("--enable-vulkan", "--pgs-source", str(self.pgs)))
        with patch.object(backend, "run") as run:
            build.compile_game()
        configure, compile_ = [call.args[0] for call in run.call_args_list]
        self.assertEqual(configure[:7], [self.cmake, "-S", build.ps2recomp, "-B", build.runtime_build, "-G", "Ninja"])
        self.assertIn(f"-DPS2X_FFMPEG_PREFIX:PATH={self.ffmpeg.as_posix()}", configure)
        self.assertIn(f"-DCMAKE_MAKE_PROGRAM:FILEPATH={(self.bin / 'ninja.exe').as_posix()}", configure)
        self.assertIn(f"-DPS2X_PGS_SOURCE_DIR:PATH={self.pgs.as_posix()}", configure)
        self.assertIn("-DPS2X_ENABLE_PGS=ON", configure)
        self.assertIn("-DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF", configure)
        self.assertNotIn("-DPS2X_FFMPEG_USE_PKGCONFIG=ON", configure)
        self.assertEqual(compile_, [self.cmake, "--build", build.runtime_build, "--target", "ps2EntryRunner",
                                    "--parallel", "3"])

    def test_cache_roots_invalidate_by_options_and_tool_replacement(self):
        args = self.portable_args()
        first = backend.Build(args)
        self.assertEqual(first.runtime_build, backend.Build(args).runtime_build)
        with_vulkan = backend.Build(self.portable_args("--enable-vulkan", "--pgs-source", str(self.pgs)))
        self.assertNotEqual(first.runtime_build, with_vulkan.runtime_build)
        self.assertEqual(first.tools_build, with_vulkan.tools_build)
        another_ffmpeg = self.ffmpeg.with_name("FFmpeg moved")
        self.touch(another_ffmpeg / "include/libavcodec/avcodec.h")
        self.assertNotEqual(first.runtime_build,
                            backend.Build(self.portable_args("--ffmpeg-prefix", str(another_ffmpeg))).runtime_build)
        self.cmake.write_bytes(b"replacement cmake")
        self.assertNotEqual(first.tools_build, backend.Build(args).tools_build)

    def test_default_msys2_configuration(self):
        args = backend.parse_args(["--work", str(self.root / "work"), "--jobs", "0"])
        build = backend.Build(args)
        self.assertIsNone(build.portable)
        self.assertEqual(build.runtime_build, build.work / "PS2Recomp/build-runtime")
        msys = Path(os.environ["MSYS2_ROOT"])
        self.assertEqual(build.env["PATH"].split(os.pathsep)[:2],
                         [str(msys / "mingw64/bin"), str(msys / "usr/bin")])
        self.assertIn("-DPS2X_FFMPEG_USE_PKGCONFIG=ON", build.runtime_options)
        self.assertIn("-DPS2X_ENABLE_PGS=OFF", build.runtime_options)
        self.assertEqual(build.jobs, [])
        self.assertNotIn("-DPS2X_DISABLE_IPO=ON", build.tools_options)
        self.assertIn("-DPS2X_DISABLE_IPO=ON", build.runtime_options)
        with patch.object(backend.shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit):
                build.check_tools()
        self.assertIn("launcher's Install button", out.getvalue())

    def test_failure_stops_before_build_and_reports_original_code(self):
        build = backend.Build(self.portable_args())
        with patch.object(backend.subprocess, "run", return_value=subprocess.CompletedProcess([], 23)) as run, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as failure:
                build.compile_game()
        self.assertEqual(failure.exception.code, 1)
        self.assertEqual(run.call_count, 1)
        self.assertIn("@@ERROR command failed (23)", output.getvalue())
        with patch.object(backend.subprocess, "run", side_effect=FileNotFoundError), \
             contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit):
            backend.run([self.cmake, "--version"])
        self.assertIn("@@ERROR could not start", output.getvalue())

    def test_parser_rejects_jobs_above_cap_and_portable_flags_in_legacy(self):
        for argv in (
            ["--toolchain", "portable", "--jobs", "9"],
            ["--jobs", "-1"],
            ["--cmake", str(self.cmake)],
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                backend.parse_args(argv)
            self.assertEqual(result.exception.code, 2)


    def test_legacy_explicit_jobs_preserved(self):
        args = backend.parse_args([
            "--work", str(self.root / "work"),
            "--jobs", "16",
        ])
        self.assertEqual(backend.Build(args).jobs, ["-j", "16"])

    def test_portable_default_jobs_capped(self):
        with patch.object(backend.os, "cpu_count", return_value=32):
            build = backend.Build(self.portable_args("--jobs", "0"))
        self.assertEqual(build.jobs, ["--parallel", "8"])

    def test_rabbitizer_without_cmake(self):
        rabbitizer = self.deps / "rabbitizer"
        self.assertTrue((rabbitizer / "include/rabbitizer.h").is_file())
        self.assertFalse((rabbitizer / "CMakeLists.txt").exists())
        backend.Build(self.portable_args())

    def test_existing_patch_stamp_migration(self):
        build = backend.Build(backend.parse_args([
            "--work", str(self.root / "work"),
        ]))
        stamp = build.ps2recomp / ".xs_patched"
        self.touch(stamp)
        stamp.write_text("ok\n")
        expected = (
            backend.PS2RECOMP_COMMIT + " " +
            backend.hashlib.sha256(build.patch.read_bytes()).hexdigest()
        )
        with (
            patch.object(build, "check_revision"),
            patch.object(
                backend.subprocess, "run",
                return_value=subprocess.CompletedProcess([], 0)
            ),
        ):
            build.recompiler()
        self.assertEqual(stamp.read_text().strip(), expected)

    def test_stale_patch_stamp_preserves_checkout(self):
        build = backend.Build(backend.parse_args([
            "--work", str(self.root / "work"),
        ]))
        stamp = build.ps2recomp / ".xs_patched"
        self.touch(stamp)
        stamp.write_text("stale")
        sentinel = build.ps2recomp / "preserve.txt"
        sentinel.write_text("preserve")
        with (
            patch.object(build, "check_revision"),
            self.assertRaises(SystemExit),
        ):
            build.recompiler()
        self.assertEqual(sentinel.read_text(), "preserve")
        self.assertEqual(stamp.read_text(), "stale")

    def test_reverse_patch_failure_preserves_checkout(self):
        build = backend.Build(self.portable_args())
        stamp = build.ps2recomp / ".xs_patched"
        self.touch(stamp)
        stamp.write_text("ok")
        with (
            patch.object(build, "check_revision"),
            patch.object(
                backend.subprocess, "run",
                return_value=subprocess.CompletedProcess([], 1)
            ),
            self.assertRaises(SystemExit),
        ):
            build.recompiler()
        self.assertEqual(stamp.read_text(), "ok")

    def test_optimize_requires_existing_game(self):
        build = backend.Build(self.portable_args())
        with (
            patch.object(build, "recompiler") as prepare,
            self.assertRaises(SystemExit),
        ):
            build.optimize()
        prepare.assert_not_called()

    def test_optimize_prepares_runtime_first(self):
        build = backend.Build(self.portable_args())
        self.touch(build.gamefiles / "SLUS_204.69")
        self.touch(build.work / "recomp/output/register_functions.cpp")
        events = []
        previous = backend.total_steps
        try:
            with (
                patch.object(build, "recompiler",
                             side_effect=lambda **kwargs: events.append("prepare")),
                patch.object(build, "collect_blocks",
                             side_effect=lambda: events.append("collect") or True),
                patch.object(build, "assemble",
                             side_effect=lambda: events.append("assemble")),
                patch.object(build, "compile_game",
                             side_effect=lambda *args: events.append("compile")),
                patch.object(build, "install",
                             side_effect=lambda *args: events.append("install")),
            ):
                build.optimize()
        finally:
            backend.total_steps = previous
        self.assertEqual(events, [
            "prepare", "collect", "assemble", "compile", "install"
        ])


class ImportInspectionTests(unittest.TestCase):
    def test_pe_shape_and_imports(self):
        listing = """file format pei-x86-64
Magic  020b  (PE32+)
Entry d 00000000 00000000 Delay Import Directory
    DLL Name: KERNEL32.dll
    DLL Name: libwinpthread-1.dll
"""
        for output, expected in ((listing, {"kernel32.dll", "libwinpthread-1.dll"}),
                                 (listing.replace("Entry d 0", "Entry d 1"), None),
                                 (listing.replace("pei-x86-64", "pei-i386"), None)):
            completed = subprocess.CompletedProcess([], 0, output)
            with patch("portable_pe.subprocess.run", return_value=completed):
                if expected:
                    self.assertEqual(pe_imports(Path("probe.exe"), "objdump", {})[1], expected)
                else:
                    with self.assertRaises(ValueError):
                        pe_imports(Path("probe.exe"), "objdump", {})

    def test_dependency_closure_and_missing_or_unexpected_imports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            exe = root / "probe.exe"
            ffmpeg, winlibs, system = [root / directory for directory in ("ffmpeg", "winlibs", "system")]
            for path in (ffmpeg, winlibs, system):
                path.mkdir()
            avutil = ffmpeg / "avutil-59.dll"
            avutil.touch()
            pthread = winlibs / "libwinpthread-1.dll"
            pthread.touch()
            (system / "kernel32.dll").touch()
            dependencies = {
                exe: {"avutil-59.dll", "kernel32.dll"}, avutil: {"libwinpthread-1.dll"},
                pthread: {"kernel32.dll", "api-ms-win-core-heap-l1-1-0.dll"},
            }
            with patch("portable_pe.pe_imports", side_effect=lambda path, *unused: ("", dependencies[path])):
                self.assertEqual(dll_closure(exe, [ffmpeg, winlibs], system, "", {}),
                                 {"avutil-59.dll": avutil, "libwinpthread-1.dll": pthread})
                (ffmpeg / pthread.name).write_bytes(b"conflicting")
                with self.assertRaisesRegex(ValueError, "conflicting copies"):
                    dll_closure(exe, [ffmpeg, winlibs], system, "", {})
                (ffmpeg / pthread.name).unlink()
                pthread.unlink()
                with self.assertRaisesRegex(ValueError, "unresolved DLL libwinpthread"):
                    dll_closure(exe, [ffmpeg, winlibs], system, "", {})
                dependencies[avutil] = {"msys-2.0.dll"}
                with self.assertRaisesRegex(ValueError, "POSIX emulation DLL"):
                    dll_closure(exe, [ffmpeg, winlibs], system, "", {})


if __name__ == "__main__":
    unittest.main()
