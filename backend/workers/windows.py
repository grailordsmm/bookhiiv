"""Launch each staged conversion in a capability-free Windows AppContainer."""

import ctypes as c
import os
import shutil
import subprocess
import sys
from ctypes import wintypes as w
from pathlib import Path

import win32job

kernel = c.WinDLL("kernel32", use_last_error=True)
user = c.WinDLL("userenv", use_last_error=True)
ptr = c.c_void_p


class Startup(c.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", ptr),
        ("desktop", ptr),
        ("title", ptr),
        ("values", w.DWORD * 8),
        ("show", w.WORD),
        ("reserved2", w.WORD),
        ("data", ptr),
        ("handles", ptr * 3),
        ("attributes", ptr),
    ]


class Process(c.Structure):
    _fields_ = [("process", ptr), ("thread", ptr), ("pid", w.DWORD), ("tid", w.DWORD)]


class Security(c.Structure):
    _fields_ = [
        ("sid", ptr),
        ("capabilities", ptr),
        ("count", w.DWORD),
        ("reserved", w.DWORD),
    ]


def require(result):
    if not result:
        raise c.WinError(c.get_last_error())


def run(work, runtime, module="backend.workers.engine"):
    work = Path(work).resolve()
    runtime = Path(runtime).resolve()
    (work / "sandbox").touch()
    sid = ptr()
    if user.CreateAppContainerProfile(
        "BookHiiv." + work.name,
        "BookHiiv",
        "Temporary converter",
        None,
        0,
        c.byref(sid),
    ):
        raise OSError("AppContainer SID unavailable")
    name = w.LPWSTR()
    require(c.windll.advapi32.ConvertSidToStringSidW(sid, c.byref(name)))
    for directory, mode in [(work.parent, "RX"), (work, "M")]:
        subprocess.run(
            ["icacls", str(directory), "/grant", f"*{name.value}:(OI)(CI){mode}"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    security = Security(sid)
    size = c.c_size_t()
    kernel.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
    attributes = c.create_string_buffer(size.value)
    require(kernel.InitializeProcThreadAttributeList(attributes, 1, 0, c.byref(size)))
    require(
        kernel.UpdateProcThreadAttribute(
            attributes, 0, 0x20009, c.byref(security), c.sizeof(security), None, None
        )
    )
    startup = Startup(cb=c.sizeof(Startup), attributes=c.addressof(attributes))
    proc = Process()
    # Attach suspended so no converter instruction runs outside the Job Object.
    job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(job, 9)
    limits["BasicLimitInformation"].update(
        LimitFlags=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
        | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | win32job.JOB_OBJECT_LIMIT_JOB_TIME,
        ActiveProcessLimit=8,
        PerJobUserTimeLimit=120 * 10000000,
    )
    limits["JobMemoryLimit"] = 1536 * 1024**2
    win32job.SetInformationJobObject(job, 9, limits)
    java = Path(shutil.which("java")).parent
    env = {
        "BOOKHIIV_APPCONTAINER": "1",
        "LOCALAPPDATA": os.environ["LOCALAPPDATA"],
        "USERPROFILE": os.environ["USERPROFILE"],
        "APPDATA": os.environ["APPDATA"],
        "PATH": str(java) + ";" + os.environ["SystemRoot"] + "\\System32",
        "SystemRoot": os.environ["SystemRoot"],
        "TEMP": str(work),
        "TMP": str(work),
        "PYTHONUTF8": "1",
        "EPUBCHECK_JAR": str(runtime / "checker/epubcheck.jar"),
        "JAVA_TOOL_OPTIONS": "-Xmx512m -XX:ActiveProcessorCount=2",
    }
    block = c.create_unicode_buffer(
        "\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0"
    )
    command = c.create_unicode_buffer(
        subprocess.list2cmdline(
            [str(runtime / "python.exe"), "-B", "-m", module, str(work)]
        )
    )
    # No console, extended startup information, Unicode environment, suspended.
    require(
        kernel.CreateProcessW(
            str(runtime / "python.exe"),
            command,
            None,
            None,
            False,
            0x08080404,
            block,
            str(runtime),
            c.byref(startup),
            c.byref(proc),
        )
    )
    process = ptr(proc.process)
    try:
        win32job.AssignProcessToJobObject(job, proc.process)
        if kernel.ResumeThread(ptr(proc.thread)) == -1:
            raise c.WinError(c.get_last_error())
        while kernel.WaitForSingleObject(process, 100) == 258:
            if (
                sum(p.stat().st_size for p in work.rglob("*") if p.is_file())
                > 512 * 1024**2
            ):
                return 12
        code = w.DWORD()
        require(kernel.GetExitCodeProcess(process, c.byref(code)))
        return code.value if code.value <= 255 else 12
    finally:
        kernel.TerminateProcess(process, 12)
        job.Close()
        kernel.CloseHandle(ptr(proc.thread))
        kernel.CloseHandle(process)


if __name__ == "__main__":
    try:
        sys.exit(run(sys.argv[1], sys.argv[2]))
    finally:
        user.DeleteAppContainerProfile("BookHiiv." + Path(sys.argv[1]).name)
