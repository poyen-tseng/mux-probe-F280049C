import ctypes, time
from ctypes import wintypes

CLSID_UsbInstrOp = "{A8CAEF5A-DE8A-4E51-80AA-F30CF2C4F7F6}"
IID_IInstrOp     = "{CC4EFFC2-A3C1-11D1-8982-00805FB2402E}"
DEFAULT_RSRC     = "USB0::0x1AB1::0x0515::<SERIAL>::0::INSTR"

class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

ole32 = ctypes.windll.ole32
ole32.CLSIDFromString.argtypes = [wintypes.LPCOLESTR, ctypes.POINTER(GUID)]
ole32.CoCreateInstance.argtypes = [
    ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
    ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
]

def _guid(s):
    g = GUID()
    hr = ole32.CLSIDFromString(s, ctypes.byref(g))
    if hr != 0:
        raise OSError(f"CLSIDFromString failed: {hr:#x}")
    return g

class MSO5104:
    def __init__(self, rsrc=DEFAULT_RSRC):
        ole32.CoInitialize(None)
        clsid = _guid(CLSID_UsbInstrOp)
        iid = _guid(IID_IInstrOp)
        self.ptr = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(self.ptr))
        if hr != 0:
            raise OSError(f"CoCreateInstance failed: {hr:#x}")
        vtbl = ctypes.cast(ctypes.cast(self.ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                           ctypes.POINTER(ctypes.c_void_p))
        self._release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        self._open    = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_long))(vtbl[3])
        self._close   = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[4])
        self._read    = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_long))(vtbl[7])
        self._write   = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_long))(vtbl[8])

        self._shmem = (ctypes.c_ubyte * 4096)()
        st = ctypes.c_long(0)
        hr = self._open(self.ptr, rsrc.encode("ascii"), ctypes.byref(self._shmem), b"USB0", ctypes.byref(st))
        if hr != 0 or st.value < 0:
            raise OSError(f"vioOpen failed: hr={hr:#x}, st={st.value:#x}")

    def write(self, cmd: str):
        data = (cmd.strip() + "\n").encode("ascii")
        ret = ctypes.c_ulong(0)
        st = ctypes.c_long(0)
        hr = self._write(self.ptr, data, len(data), ctypes.byref(ret), ctypes.byref(st))
        if hr != 0 or st.value < 0:
            raise OSError(f"vioWrite({cmd}) failed: hr={hr:#x}, st={st.value:#x}")
        time.sleep(0.03)

    def read(self, max_len=4096) -> str:
        buf = ctypes.create_string_buffer(max_len)
        ret = ctypes.c_ulong(0)
        st = ctypes.c_long(0)
        hr = self._read(self.ptr, buf, max_len, ctypes.byref(ret), ctypes.byref(st))
        if hr != 0 or st.value < 0:
            raise OSError(f"vioRead failed: hr={hr:#x}, st={st.value:#x}")
        return buf.raw[:ret.value].decode("ascii", errors="ignore").strip()

    def query(self, cmd: str) -> str:
        self.write(cmd)
        return self.read()

    def close(self):
        if self.ptr:
            try:
                self._close(self.ptr)
            finally:
                self._release(self.ptr)
                self.ptr = None

if __name__ == "__main__":
    sc = MSO5104()
    try:
        print("IDN:", sc.query("*IDN?"))
        for ch in range(1, 5):
            print(f"CH{ch} disp={sc.query(f':CHAN{ch}:DISP?')} scale={sc.query(f':CHAN{ch}:SCAL?')} probe={sc.query(f':CHAN{ch}:PROB?')}")
    finally:
        sc.close()
