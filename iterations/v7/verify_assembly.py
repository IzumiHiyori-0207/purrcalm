"""Reopen the delivered assembly and verify the revised brush within the complete product."""
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('qa',ROOT.parent/'v5'/'verify_body.py')
qa=importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)
old=qa.snapshot(ROOT.parent/'v6'/'purrcalm_v6.blend')
new=qa.snapshot(ROOT/'purrcalm_v7.blend')

def normalize(name):
    return name.replace('Brush_Continuous_Crescent_Manifold','Brush_Rounded_Slot_Manifold')

baseline={tuple(sorted(normalize(n) for n in pair)) for pair in old['shell_crossings']}
added=sorted(set(new['shell_crossings'])-baseline)
lost=sorted({normalize(n) for n in old['groups']}-set(new['groups']))
assert not added and not lost, (added,lost)
assert not new['dock_crossings'],new['dock_crossings']
assert all(r['xy_mm']<.001 and abs(r['z_mm'])<.015 for r in new['charge_residuals'])
assert all(t['nonmanifold_edges']==0 and t['volume_cm3']>0 for t in new['topology'].values())
result={'new_body_intersections':added,'missing_original_components':lost,
        'dock_intersections':new['dock_crossings'],'charge_alignment':new['charge_residuals'],
        'host_envelope_WLH_mm':new['host_envelope_WLH_mm'],'topology':new['topology']}
(ROOT/'assembly_fit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print('PASS complete assembly, original component coverage, dock seating, charging alignment and main solids.')
