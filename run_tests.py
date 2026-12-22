"""Run every software test (no hardware needed). python run_tests.py
C++ firmware tests need g++ (Linux/macOS, or MSYS2/MinGW on Windows); they are skipped if g++ is missing."""
import shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ok=True
def run(name,cmd,**k):
    global ok
    r=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,**k)
    last=(r.stdout.strip().splitlines() or [""])[-1]
    print(("PASS " if r.returncode==0 else "FAIL ")+name+" :: "+last[:150])
    if r.returncode:ok=False;print(r.stdout[-1500:],r.stderr[-1500:])
tmp=Path(tempfile.mkdtemp())
if shutil.which("g++"):
    cpp=[("motion_test","firmware/climbtrack_duo",[]),("duo_sim","firmware/climbtrack_duo",["-Itests/stub"]),
         ("tracker_test","firmware/climbtrack",["-Itests/stub"]),("feedback_test","firmware/climbtrack",["-Itests/stub"]),
         ("joystick_test","firmware/climbtrack",["-Itests/stub"]),("firmware_sim","firmware/climbtrack",["-Itests/stub"])]
    for name,inc,extra in cpp:
        exe=tmp/name
        b=subprocess.run(["g++","-std=c++17",*extra,"-I"+inc,f"tests/{name}.cpp","-o",str(exe)],cwd=ROOT,capture_output=True,text=True)
        if b.returncode:ok=False;print("FAIL build",name,b.stderr[-1500:]);continue
        run(name,[str(exe)],timeout=120)
else:print("SKIP C++ firmware tests (g++ not found)")
for t in ("test_app","test_rest","test_rfid","test_duo","test_ui_api","test_roles","test_planner","test_plan_link"):run(t,[sys.executable,f"tests/{t}.py"],timeout=600)
print("ALL PASSED" if ok else "SOME TESTS FAILED");sys.exit(0 if ok else 1)
