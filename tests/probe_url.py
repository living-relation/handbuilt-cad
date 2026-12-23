import ctypes as c, subprocess, sys, tempfile, threading, time, importlib.util, http.server
from pathlib import Path
spec = importlib.util.spec_from_file_location("w", "hooks/window_cleanup.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
D = m.DESK
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.send_header('Content-Type', 'text/html'); s.end_headers(); s.wfile.write(b'<title>PROBE</title><h1>x</h1>')
    def log_message(s, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 8950), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
prof = tempfile.mkdtemp()
subprocess.Popen([EDGE, "--user-data-dir=" + prof, "--no-first-run", "--app=http://127.0.0.1:8950/a", "--new-window"])
t0 = time.time(); hw = None
while not hw and time.time() - t0 < 40:
    hw = next((h for h, w in D.windows().items() if "PROBE" in w["title"]), None); time.sleep(.2)
print("window", hw, D.windows().get(hw), flush=True)
class V(c.Structure): _fields_ = [("vt", c.c_ushort), ("a", c.c_ushort), ("b", c.c_ushort), ("d", c.c_ushort), ("val", c.c_longlong), ("pad", c.c_longlong)]
kids = []
def each(h, _): kids.append((h, D._text(D.u.GetClassNameW, h))); return True
D.u.EnumChildWindows(hw, D.PROC(each), 0); print("children", kids, flush=True)
ole, acc = c.WinDLL("ole32"), c.WinDLL("oleacc"); ole.CoInitialize(None)
def guid(s):
    import uuid; return (c.c_ubyte * 16)(*uuid.UUID(s).bytes_le)
def call(o, i, *a):
    types, vals = zip(*a) if a else ((), ())
    f = c.WINFUNCTYPE(c.c_long, c.c_void_p, *types)(c.cast(c.cast(o, c.POINTER(c.c_void_p))[0], c.POINTER(c.c_void_p))[i]); return f(o, *vals)
acc.AccessibleObjectFromWindow.argtypes = [c.c_void_p, c.c_uint, c.c_void_p, c.POINTER(c.c_void_p)]
def msaa(h):
    o = c.c_void_p(); rc = acc.AccessibleObjectFromWindow(h, 0xFFFFFFFC, guid("618736e0-3c3d-11cf-810c-00aa00389b71"), c.byref(o))
    if rc or not o: return rc, None
    out = []
    for idx in (10, 11):
        v = c.c_void_p(); r = call(o, idx, (V, V(vt=3)), (c.POINTER(c.c_void_p), c.byref(v))); out.append((hex(r & 0xffffffff), c.wstring_at(v.value) if v.value else None))
    return rc, out
for n in range(6):
    print("msaa %.1f" % (time.time() - t0), [(k, msaa(h)) for h, k in kids if "Render" in k], flush=True); time.sleep(.5)
ua = c.c_void_p(); ole.CoCreateInstance.argtypes = [c.c_void_p, c.c_void_p, c.c_uint, c.c_void_p, c.POINTER(c.c_void_p)]
print("uia", ole.CoCreateInstance(guid("ff48dba4-60ef-4201-aa87-54103eef594e"), None, 1, guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"), c.byref(ua)))
for n in range(8):
    s = time.time(); el, cond, doc = c.c_void_p(), c.c_void_p(), c.c_void_p()
    r1 = call(ua, 6, (c.c_void_p, hw), (c.POINTER(c.c_void_p), c.byref(el)))
    r2 = call(ua, 23, (c.c_int, 30003), (V, V(vt=3, val=50030)), (c.POINTER(c.c_void_p), c.byref(cond)))
    r3 = call(el, 5, (c.c_int, 4), (c.c_void_p, cond), (c.POINTER(c.c_void_p), c.byref(doc))) if el else None
    val = None
    if doc:
        v = V(); call(doc, 10, (c.c_int, 30045), (c.POINTER(V), c.byref(v))); val = (v.vt, c.wstring_at(v.val) if v.vt == 8 and v.val else None)
    print("uia try", n, r1, r2, r3, bool(doc), val, "%.2fs" % (time.time() - s), flush=True); time.sleep(.5)
for n in range(3): print("msaa again", [(k, msaa(h)) for h, k in kids if "Render" in k], flush=True); time.sleep(.5)
for pid in D.processes():
    if prof in D.cmdline(pid): D.end_process(pid)
