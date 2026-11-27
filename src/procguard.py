"""进程收尾：保证关闭窗口 / 退出程序时，视频渲染的 worker 和 ffmpeg 一并结束。

视频工坊用多进程跑战斗、每个 worker 再启动一个 ffmpeg 编码进程。只退出游戏主进程时，
这些子进程可能变成孤儿继续占用 CPU 与文件句柄（任务管理器里就是一堆 ffmpeg）。
这里在 Windows 上把游戏进程放进一个“句柄关闭即终止”的 Job 对象：之后它派生的所有进程
（worker、ffmpeg）自动属于该 Job，无论正常退出、崩溃还是被任务管理器结束，系统都会把
整棵进程树一起终止。其它平台、或当前进程已被更外层 Job 限制时静默跳过；
关闭窗口时的显式清理（video.BatchRunner.shutdown）仍然生效。
"""
import sys

_JOB = None


def install():
    """把当前进程放入 kill-on-close 的 Job（仅 Windows）。成功返回 True。"""
    global _JOB
    if sys.platform != "win32" or _JOB is not None:
        return _JOB is not None
    try:
        import ctypes
        from ctypes import wintypes as wt

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class _IO_COUNTERS(ctypes.Structure):
            _fields_ = [("ReadOperationCount", ctypes.c_ulonglong),
                        ("WriteOperationCount", ctypes.c_ulonglong),
                        ("OtherOperationCount", ctypes.c_ulonglong),
                        ("ReadTransferCount", ctypes.c_ulonglong),
                        ("WriteTransferCount", ctypes.c_ulonglong),
                        ("OtherTransferCount", ctypes.c_ulonglong)]

        class _BASIC_LIMIT(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wt.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wt.DWORD),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wt.DWORD),
                        ("SchedulingClass", wt.DWORD)]

        class _EXTENDED_LIMIT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", _BASIC_LIMIT),
                        ("IoInfo", _IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        kernel32.CreateJobObjectW.restype = ctypes.c_void_p
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        kernel32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                                     ctypes.c_void_p, wt.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = 0x00002000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        if not ok:
            kernel32.CloseHandle(job)
            return False
        ok = kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
        if not ok:
            # 已被外层 Job 限制（例如某些启动器 / 测试框架）时无法加入，保留显式清理路径
            kernel32.CloseHandle(job)
            return False
        _JOB = job      # 句柄故意一直持有：进程退出时由系统关闭，触发整棵进程树终止
        return True
    except Exception:
        return False
