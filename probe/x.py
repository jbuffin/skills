import ctypes, ctypes.wintypes as w, sys
k32, adv = ctypes.windll.kernel32, ctypes.windll.advapi32
injob = w.BOOL()
k32.IsProcessInJob(k32.GetCurrentProcess(), None, ctypes.byref(injob))
tok = w.HANDLE()
adv.OpenProcessToken(k32.GetCurrentProcess(), 8, ctypes.byref(tok))
ac, n = w.DWORD(), w.DWORD()
adv.GetTokenInformation(tok, 29, ctypes.byref(ac), 4, ctypes.byref(n))
print(f"XPY exe={sys.executable} ver={sys.version.split()[0]} in_job={bool(injob.value)} appcontainer={bool(ac.value)} argv={sys.argv[1:]}")
