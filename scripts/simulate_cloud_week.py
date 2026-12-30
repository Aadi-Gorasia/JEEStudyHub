"""Exercise the deployed cloud code locally. No network beyond loopback or real AI."""
import argparse,hashlib,json,os,re,subprocess,sys,tempfile,time,urllib.error,urllib.request
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
import pymupdf as pdf

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import cloud_review

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    parent=Path.home()/'Documents/ChatGPT/jee/simulations'
    parent.mkdir(parents=True,exist_ok=True)
    out=args.output or Path(tempfile.mkdtemp(prefix='cloud-week-',dir=parent))
    if args.output:out.mkdir(parents=True,exist_ok=False)
    log=(out/'server.log').open('w')
    server=subprocess.Popen(['node',str(ROOT/'deploy/edge/simulate-server.mjs'),str(out/'sandbox.sqlite3')],
                            stdout=subprocess.PIPE,stderr=log,text=True)
    try:
        port=server.stdout.readline().strip()
        if not port.isdigit():raise RuntimeError('Sandbox server failed to start')
        base='http://127.0.0.1:'+port
        os.environ['JEEHUB_EDGE_URL']=base
        os.environ['JEEHUB_EDGE_TOKEN']='local-test-only-'*4
        def call(path,data=None,method=None,raw=False):
            headers={'Authorization':'Bearer '+os.environ['JEEHUB_EDGE_TOKEN']}
            if data is not None and not isinstance(data,bytes):
                data=json.dumps(data).encode();headers['Content-Type']='application/json'
            req=urllib.request.Request(base+path,data=data,headers=headers,method=method)
            with urllib.request.urlopen(req,timeout=120) as r:
                b=r.read()
            return b if raw else json.loads(b)
        def tick(day,hour,minute=0):
            # IST to UTC, with a stable virtual clock in the Worker.
            t=datetime.combine(day,datetime.min.time(),tzinfo=timezone(timedelta(hours=5,minutes=30)))+timedelta(hours=hour,minutes=minute)
            call('/__tick',{'time':t.astimezone(timezone.utc).isoformat()},raw=True)
        start=date(2030,1,7)
        subjects=['Physics','Chemistry','Mathematics']
        answers_a=set()
        for si,subject in enumerate(subjects):
            qs=[]
            for i in range(160):
                kind='dpp' if i<80 else 'module'
                n=si*1000+i+1
                stem=[f'Find the speed after {n} seconds at 2 m/s per second.',
                      f'Calculate the moles in {n} grams at 2 grams per mole.',
                      f'Solve for x when x squared equals {n}.'][si]
                qs.append(dict(id=f'q{si}-{i}',fingerprint=f'fp{si}-{i}',subject=subject,
                    chapter='Fixture topic',kind=kind,text=stem+' (A) 1 (B) 2 (C) 3 (D) 4',
                    source=f'Synthetic {kind} {i}',seconds=120+i%5*60,ready=1,answer='A' if i%2==0 else 'B'))
                if i%2==0:answers_a.add(qs[-1]['id'])
            for i in range(0,len(qs),40):call('/v1/questions',qs[i:i+40])
        events=[]
        for d in range(7):
            for s in subjects:
                events.append(dict(id=f'e{d}-{s}',day=str(start+timedelta(days=d)),kind='homework',
                                   subject=s,topic='Fixture topic'))
        call('/v1/events',events)
        seen=set();results=[]
        for offset in range(7):
            day=start+timedelta(days=offset);ds=str(day)
            tick(day,2);packet=call('/v1/packet/'+ds)
            qs=packet['questions']
            assert len(qs)==60 and all(sum(q['subject']==s for q in qs)==20 for s in subjects)
            assert all(sum(q['subject']==s and q['kind']=='dpp' for q in qs)==10 for s in subjects)
            assert not seen.intersection(q['fingerprint'] for q in qs)
            seen.update(q['fingerprint'] for q in qs)
            original=call('/v1/pdf/'+ds,raw=True)
            answers=call('/v1/pdf/'+ds+'?type=answers',raw=True)
            assert original!=answers and b'No verified answer available' not in original
            (out/(ds+'-packet.pdf')).write_bytes(original)
            (out/(ds+'-answers.pdf')).write_bytes(answers)
            with pdf.open(stream=original,filetype='pdf') as doc:
                areas=cloud_review.infer_layout(doc,qs)
                assert len(areas)==60,('Missing question locations',len(areas))
                marked_count=60 if offset==0 else (30 if offset==2 else 6)
                for n in range(marked_count):
                    place=areas[n][0];page=doc[place['page']]
                    page.insert_text((490,place['y']+18),'A',fontsize=12,color=(0,0,0.8))
                marked=doc.tobytes(garbage=3,deflate=True)
            (out/(ds+'-marked.pdf')).write_bytes(marked)
            review_time=datetime.combine(day,datetime.min.time(),tzinfo=timezone(timedelta(hours=5,minutes=30)))+timedelta(hours=22)
            def clock(t):
                call('/__clock',{'time':t.astimezone(timezone.utc).isoformat()},raw=True)
            clock(review_time)
            digest=hashlib.sha256(marked).hexdigest()
            sub=call('/v1/submission',dict(day=ds,digest=digest,size=len(marked)))
            sid=sub['id']
            for i in range(0,len(marked),700000):
                call('/v1/submission/'+sid+'/'+str(i//700000),marked[i:i+700000],'PUT')
            call('/v1/submission/'+sid+'/finish',{})
            # Run the real hosted reviewer repeatedly, with a deterministic AI stand-in.
            for attempt in range(40):
                pending=next(s for s in call('/v1/review/pending') if s['id']==sid)
                cloud_review.run(pending)
                status=call('/v1/review/status/'+ds)
                if status['submissions'][0]['state']=='reviewed':break
                count=len(status['items'])
                if attempt and count==previous_count:
                    # Advance past the free daily request guard to test recovery.
                    review_time=(review_time.astimezone(timezone.utc)+timedelta(days=1)).replace(
                        hour=0,minute=1,second=0,microsecond=0)
                    clock(review_time)
                previous_count=count
            else:raise AssertionError('Review did not finish')
            assert len(status['items'])==60
            tick(day,23);tick(day,23,2)
            report=call('/v1/report/'+ds)
            expected=sum(q['id'] in answers_a for q in qs[:marked_count])
            assert report['counts']['correct']==expected,report['counts']
            assert report['counts']['incorrect']==marked_count-expected,report['counts']
            results.append(dict(day=ds,questions=len(qs),marked=marked_count,
                reviewed=len(status['items']),correct=report['counts']['correct']))
        weekly=call('/v1/report/'+str(start)+'?week=1')
        assert len(weekly['packets'])==7,weekly
        # A requested single-subject packet must respect focus. Exhausted
        # sources must remain pending rather than recycling issued questions.
        extra=start+timedelta(days=7)
        call('/v1/focus/'+str(extra),{'subject':'Physics'})
        tick(extra,2)
        focused=call('/v1/packet/'+str(extra))['questions']
        assert len(focused)==20 and all(q['subject']=='Physics' for q in focused)
        missing=start+timedelta(days=8)
        tick(missing,2)
        try:call('/v1/packet/'+str(missing))
        except urllib.error.HTTPError as exc:assert exc.code==404
        else:raise AssertionError('Exhausted questions were published')
        jobs=call('/v1/status')['jobs']
        assert any(j['key']=='plan:'+str(missing) and j['state']=='pending' and j['detail'] for j in jobs)
        summary=dict(scope='Local cloud Worker, SQLite D1 adapter, real PDF renderer and reviewer; synthetic questions and mocked AI. No live services tested.',
                     days=results,unique_questions=len(seen),weekly=weekly['counts'],checks='passed')
        (out/'Results.json').write_text(json.dumps(summary,indent=2))
        print(json.dumps(dict(output=str(out),**summary),indent=2))
    finally:
        server.terminate();server.wait(timeout=10);log.close()
if __name__=='__main__':main()
