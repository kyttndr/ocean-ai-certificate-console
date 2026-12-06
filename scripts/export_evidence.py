"""Snapshot original local Codex JSONL; never reconstruct or summarize interactions."""
import argparse
import csv
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--final',action='store_true',help='Use only after the source session has ended.')
    args=parser.parse_args()
    raw=args.source.read_bytes()
    # A live log may end with an incomplete line; retain all complete original records.
    if not raw.endswith(b'\n'):
        raw=raw[:raw.rfind(b'\n')+1]
    records=[json.loads(line) for line in raw.splitlines() if line.strip()]
    metadata=next((r['payload'] for r in records if r.get('type')=='session_meta'),{})
    session_id=metadata.get('id',args.source.stem)
    models=sorted({r.get('payload',{}).get('model') for r in records if r.get('type')=='turn_context' and r.get('payload',{}).get('model')})
    destination=ROOT/'ai'/'sessions'/(session_id+'.jsonl')
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_bytes(raw)
    commits=subprocess.check_output(['git','log','--format=%h'],cwd=ROOT,text=True).splitlines()
    with (ROOT/'ai'/'session-index.csv').open('w',encoding='utf-8',newline='') as file:
        writer=csv.writer(file)
        writer.writerow(['session_id','tool','model','started_at','ended_at','export_file','purpose','related_commits'])
        writer.writerow([session_id,'Codex',';'.join(models) or 'not recorded',records[0].get('timestamp',''),
            records[-1].get('timestamp','') if args.final else '','ai/sessions/'+destination.name,'Assessment planning, implementation, verification and documentation',';'.join(reversed(commits))])
    capture={'captured_at':datetime.now(timezone.utc).isoformat(),'last_record_at':records[-1].get('timestamp'),
             'records':len(records),'bytes':len(raw),'session_id':session_id,
             'final_export_requested':args.final,
             'limitation':'Final source snapshot requested after the session ended.' if args.final else 'Live snapshot. The export tool result, subsequent final commit and final chat reply are necessarily after this snapshot. Rerun with --final after the chat ends for a complete final export.'}
    (ROOT/'ai'/'capture.json').write_text(json.dumps(capture,indent=2),encoding='utf-8')
    print(json.dumps(capture))


if __name__=='__main__':main()
