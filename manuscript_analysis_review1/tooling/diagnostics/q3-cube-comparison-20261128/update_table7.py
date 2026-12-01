"""Populate the six-route manuscript table from accepted formal CSV records."""
import csv
import argparse
import json
from pathlib import Path
from statistics import median

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--data-only', action='store_true', help='Recompute table values without editing manuscript files.')
args = parser.parse_args()
root = Path(__file__).resolve().parents[3]
evidence = root/'experiments/q3-cube-comparison-20261128/evidence'
manuscript = root/'Latex_GSRS_S1_GRiTS_202611_ottoKae_R1'
rows = list(csv.DictReader((evidence/'construction_update.csv').open()))
queries = list(csv.DictReader((evidence/'queries.csv').open()))
assert json.loads((evidence/'final_audit.json').read_text())['passed']
assert len(queries) == 648
arms = ['S1_scenes','ODC_scenes','STACKSTAC_scenes','XCUBE_scenes','ODCCORE_scenes','GDALCUBES_scenes']
names = ['S1-GRiTS','odc-stac','stackstac','xcube','ODC Core','gdalcubes']
data = {}
for arm in arms:
    build = [r for r in rows if r['arm']==arm and r['phase']=='build']
    update = [r for r in rows if r['arm']==arm and r['phase']=='update']
    assert len(build)==len(update)==3
    d = {}
    for name, selected in [('build',build),('update',update)]:
        values = [float(r['wall_s']) for r in selected]
        d[name] = f'{median(values):.2f}'
        d[name+'_range'] = f'{min(values):.2f}--{max(values):.2f}'
    d['memory'] = f"{max(int(r['peak_rss_bytes']) for r in build)/1024**3:.2f}"
    for field, key, divisor in [('array_bytes','storage',1e9),('zarr_metadata_bytes','metadata',1e3),('source_index_bytes','sources',1e3)]:
        d[key] = f'{median(int(r[field]) for r in build)/divisor:.2f}'
    d['saving'] = f"{median(float(r['time_saved_percent']) for r in update):.2f}"
    for kind in ('point','window','full_tile'):
        totals = []
        for repeat in ('1','2','3'):
            selected = [q for q in queries if (q['arm'],q['repeat'],q['read'],q['query_kind'])==(arm,repeat,'first',kind)]
            assert len(selected)==6 and len({q['group_id'] for q in selected})==6
            totals.append(sum(float(q['wall_s']) for q in selected))
        d[kind] = f'{median(totals):.3f}'
    data[arm] = d

table = [r'\begin{table*}[t]',r'\centering',
    r'\caption{\revised{Construction, retrieval, and updating of the January--June 2026 RTC archive over 17MPU using six implementations. Times are medians of three repetitions, with construction and update ranges shown separately. Bold indicates the best values at the displayed precision.}}',
    r'\label{tab:q3_cube_performance}',r'\fontsize{8.5}{10}\selectfont',
    r'\setlength{\tabcolsep}{2.5pt}',r'\renewcommand{\arraystretch}{0.84}',
    r'\setlength{\extrarowheight}{0pt}',r'\setlength{\aboverulesep}{1.5pt}',r'\setlength{\belowrulesep}{1.5pt}',
    r'\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}l*{6}{r}@{}}',r'\toprule',
    r'\textbf{Metric} & '+ ' & '.join(r'\textbf{'+n+'}' for n in names)+r' \\',r'\midrule']
sections = [
    ('Construction and storage',[('Construction time (s)','build'),('Range (s)','build_range'),
     ('Maximum sampled memory (GiB)','memory'),('Array storage (GB)','storage'),
     ('Zarr structural metadata (kB)','metadata'),('Event-level source indices (kB)','sources')]),
    ('Retrieval from completed cubes',[('Point time series (s)','point'),
     (r'$256\times256$ window time series (s)','window'),('Full-tile layers, one per group (s)','full_tile')]),
    ('Incremental updating from 46 to 55 acquisitions',[('Update time (s)','update'),('Range (s)','update_range'),
     (r'Time saved relative to full rebuild (\%)','saving')])]
for section, metrics in sections:
    table.append(r'\multicolumn{7}{@{}l@{}}{\textbf{'+section+r'}} \\')
    for label,key in metrics:
        cells = [data[arm][key] for arm in arms]
        if not key.endswith('_range'):
            best = (max if key=='saving' else min)(float(value) for value in cells)
            cells = [r'\textbf{'+value+'}' if float(value)==best else value for value in cells]
        table.append(label+' & '+' & '.join(cells)+r' \\')
    if section!=sections[-1][0]:
        table.append(r'\midrule')
table.extend(['Agreement with rebuilt products & '+' & '.join(['Exact']*6)+r' \\',
              r'\bottomrule',r'\end{tabular*}',r'\end{table*}'])
if not args.data_only:
    path = manuscript/'4-results.tex'
    text = path.read_text(encoding='utf-8')
    comment = '% Generated from accepted CSVs by tooling/diagnostics/q3-cube-comparison-20261128/update_table7.py.\n'
    text = text.replace(comment, '')
    label = text.index(r'\label{tab:q3_cube_performance}')
    start = text.rfind(r'\begin{table*}',0,label)
    end = text.index(r'\end{table*}',label)+len(r'\end{table*}')
    text = text[:start]+comment+'\n'.join(table)+text[end:]
    path.write_text(text,encoding='utf-8')
(evidence/'table7_values.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
print(json.dumps(data,indent=2))
