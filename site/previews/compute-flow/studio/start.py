import sys,os
from pathlib import Path
base=Path(__file__).parent
exec((base/'render.py').read_text())
exec((base/'devices.py').read_text())
exec((base/'collection.py').read_text())
exec((base/'mix.py').read_text())
exec((base/'interiors.py').read_text())
exec((base/'workrooms.py').read_text())
for name in sys.argv[sys.argv.index('--')+1:]:
    reset()
    globals()[name](name)
