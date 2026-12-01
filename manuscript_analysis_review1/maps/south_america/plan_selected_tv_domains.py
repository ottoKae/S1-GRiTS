"""Estimate bounded TV work only around pixels actually selected by the frozen Q1 mosaic."""
from collections import defaultdict
import json
import math
from pathlib import Path
import time

ROOT=Path('/srv/s1grits/analysis_runs/south_america_monthly_20261118')
STATE=ROOT/'continental_tv_planning_20261123'


def main():
    source=STATE/'selected_sources'
    while not (source/'acceptance.json').exists():
        time.sleep(30)
    accepted=json.loads((source/'acceptance.json').read_text());assert accepted['complete']
    groups=json.loads((source/'manifest.json').read_text())['groups']
    baseline=json.loads((STATE/'resource_estimate.json').read_text())
    benchmark=STATE/'worker_benchmark/acceptance.json'
    measured=json.loads(benchmark.read_text()) if benchmark.exists() else None
    scenarios=[]
    for halo in [512,2048]:
        jobs=[]
        for group in groups:
            cells=defaultdict(list)
            for member in group['members']:
                left,bottom,right,top=member['bounds']
                for iy in range(math.floor(bottom/360000),math.ceil(top/360000)):
                    for ix in range(math.floor(left/360000),math.ceil(right/360000)):
                        rect=[max(left,ix*360000),max(bottom,iy*360000),min(right,(ix+1)*360000),min(top,(iy+1)*360000)]
                        cells[(ix,iy)].append((member,rect))
            for (ix,iy),members in sorted(cells.items()):
                boxes=[v[1] for v in members];buffer=halo*30
                left=math.floor((min(b[0] for b in boxes)-buffer)/30)*30
                bottom=math.floor((min(b[1] for b in boxes)-buffer)/30)*30
                right=math.ceil((max(b[2] for b in boxes)+buffer)/30)*30
                top=math.ceil((max(b[3] for b in boxes)+buffer)/30)*30
                pixels=round((right-left)/30)*round((top-bottom)/30)
                assert 0<pixels<=(12002+2*halo)**2
                assert all(left<=b[0]<b[2]<=right and bottom<=b[1]<b[3]<=top for b in boxes)
                jobs.append(dict(identity=group['identity'],core=[ix*360000,iy*360000,(ix+1)*360000,(iy+1)*360000],
                    bounds=[left,bottom,right,top],pixels=pixels,
                    members=[dict(tile=m['tile'],source_id=m['source_id'],path=m['path'],selected_bounds=rect) for m,rect in members]))
        total=sum(j['pixels'] for j in jobs);rate=baseline['pilot_seconds_per_Mpixel']
        scenario=dict(halo_pixels=halo,core_pixels=12000,domains=len(jobs),canvas_pixels=total,
            reduction_fraction_vs_previous=1-total/baseline['planned_canvas_pixels'],
            max_canvas_pixels=max(j['pixels'] for j in jobs),
            compute_hours_at_workers={str(w):total/1e6*rate/w/3600 for w in [2,4,8]},
            caveat='Selected-source bounding rectangles, not a guarantee of contiguous valid support. Includes halo but no duplicate full tile processing. Worker and boundary acceptance still required.')
        if measured and measured['passed']:
            wave=next(w for w in measured['waves'] if w['workers']==measured['recommended_workers'])
            scenario['matched_benchmark_compute_hours']=total/wave['pixels_per_second']/3600
            scenario['matched_benchmark_workers']=wave['workers']
            scenario['benchmark_eta_scope']='Matched sample throughput, excludes preparation, assembly, continental overview and final visual review; not an observed production ETA.'
        scenarios.append(scenario)
        (STATE/f'selected_domain_candidates_halo{halo}.json').write_text(json.dumps(jobs,indent=2)+'\n')
    result=dict(source_inventory=accepted,scenarios=scenarios,
        production_started=False,selection_rule='No selected source discarded; footprint bounds and context sources require validation in the runner.')
    (STATE/'selected_resource_estimate.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
