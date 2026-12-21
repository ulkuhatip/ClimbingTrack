"""Optional export of database sets to CSV for separate AI analysis."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db
db.init(); db.export_csv(Path(__file__).resolve().parent/"real.csv",["sensor","manual"])
print("Exported verified sensor/manual records to data/real.csv")
