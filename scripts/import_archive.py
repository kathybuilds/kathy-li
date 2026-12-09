#!/usr/bin/env python3
"""One-time migration of public blog/story records, never contact submissions."""
import argparse, json, re, sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
SLUG=re.compile(r'[A-Za-z0-9][A-Za-z0-9._~\[\]-]*\Z')

def get(url):
    with urlopen(Request(url,headers={'User-Agent':'KathyLi-ArchiveMigration/1.0','Accept':'application/json,text/html,*/*'}),timeout=45) as r:
        return r.read().decode('utf-8-sig')

def api_json(url): return json.loads(get(url))

class Scripts(HTMLParser):
    def __init__(self): super().__init__(); self.sources=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='script' and attrs.get('src'): self.sources.append(attrs['src'])

def discover(site):
    """Find a compiled API base in the legacy site's own JS; explicit --api-base is preferred."""
    parser=Scripts();parser.feed(get(site));candidates=[]
    for script in parser.sources:
        url=urljoin(site,script)
        if urlsplit(url).netloc!=urlsplit(site).netloc: continue
        try: js=get(url)
        except OSError: continue
        js=js.replace('\\/','/')
        for m in re.finditer(r'https://[A-Za-z0-9.:-]+(?:/[A-Za-z0-9._~/-]*)?/api/blogs/?',js):
            candidates.append(m.group(0).split('/api/blogs')[0].rstrip('/'))
        for m in re.finditer(r'https://[A-Za-z0-9.:-]+(?:/[A-Za-z0-9._~/-]*)?',js):
            u=m.group(0).rstrip('/')
            if 'back4app' in urlsplit(u).netloc: candidates.append(u.split('/api/')[0])
        if candidates: break
    for base in dict.fromkeys(candidates):
        try:
            listing=api_json(base+'/api/blogs/')
            if isinstance(listing,list) and all(isinstance(x,dict) and 'slug' in x and 'title' in x for x in listing): return base
        except Exception: continue
    raise ValueError('Could not discover the old API base. Use --api-base with the old REACT_APP_MAIN_URL value from Netlify, or use MongoDB JSON exports.')

def fetch_collection(base,plural,singular):
    endpoint=base.rstrip('/')+'/api/'+plural+'/'
    listing=api_json(endpoint)
    if not isinstance(listing,list): raise ValueError(f'Unexpected list response: {plural}')
    rows=[]; slugs=set()
    for item in listing:
        slug=item['slug']
        if not isinstance(slug,str) or not SLUG.fullmatch(slug) or slug in slugs: raise ValueError(f'Invalid or duplicate API slug: {slug!r}')
        slugs.add(slug)
        record=api_json(endpoint+quote(slug,safe=''))['curr_'+singular]
        if record.get('slug')!=slug or record.get('title')!=item.get('title'): raise ValueError(f'List/detail mismatch for {slug}')
        rows.append(record);print(f'Read {plural}: {slug}',flush=True)
    return rows

def read_export(path):
    raw=path.read_text(encoding='utf-8-sig').strip()
    if not raw: return []
    try:
        val=json.loads(raw)
        return val if isinstance(val,list) else [val]
    except json.JSONDecodeError:
        return [json.loads(line) for line in raw.splitlines() if line.strip()]

def mongo_date(value):
    if isinstance(value,dict) and '$date' in value:
        value=value['$date']
        if isinstance(value,dict) and '$numberLong' in value:
            value=datetime.fromtimestamp(int(value['$numberLong'])/1000,tz=timezone.utc).isoformat()
        elif isinstance(value,(int,float)):
            value=datetime.fromtimestamp(value/1000,tz=timezone.utc).isoformat()
    if not isinstance(value,str) or not value.strip(): raise ValueError(f'Invalid or absent date: {value!r}')
    return value

def prepare(rows,kind,singular,root=ROOT):
    seen=set(); files={}
    for record in rows:
        slug=record['slug']; title=record['title']; body=record['content']
        if not isinstance(slug,str) or not SLUG.fullmatch(slug) or slug in seen or slug in {'index.html'} or (kind=='posts' and slug=='test'):
            raise ValueError(f'Invalid, reserved or duplicate slug: {slug!r}')
        if not isinstance(title,str) or not title.strip() or not isinstance(body,str) or not body.strip(): raise ValueError(f'Missing title or body for {slug}')
        seen.add(slug)
        number=record.get(singular+'_number')
        if isinstance(number,dict): number=number.get('$numberLong',number.get('$numberInt'))
        if number is None: raise ValueError(f'Missing ordering field for {slug}')
        created=mongo_date(record.get('created_date') or record.get('createdAt'))
        meta={'title':title,'slug':slug,'order':str(number),'created_date':created}
        if record.get('updated_date'): meta['updated_date']=mongo_date(record['updated_date'])
        if record.get('social_image'): meta['social_image']=record['social_image']
        # JSON object is valid YAML front matter and preserves quotes, Unicode and types.
        text='---\n'+json.dumps(meta,ensure_ascii=False,indent=2)+'\n---\n'+body
        dest=root/'content'/kind/(slug+'.md');files[dest]=text
    return files

def run(args):
    if args.blog_json or args.story_json:
        if not args.blog_json: raise ValueError('Supply --blog-json with an optional --story-json.')
        blogs=read_export(args.blog_json); stories=read_export(args.story_json) if args.story_json else None
    else:
        base=args.api_base or discover(args.legacy_site)
        if not base.startswith('https://') and not base.startswith('http://localhost:') and not base.startswith('http://127.0.0.1:'): raise ValueError('Use an HTTPS API base or local development server.')
        print('Legacy API:',base)
        blogs=fetch_collection(base,'blogs','post');stories=fetch_collection(base,'stories','chapter')
    expected=json.loads((ROOT/'content/archive-expected.json').read_text())
    titles={x['title'] for x in blogs};missing=[t for t in expected if t not in titles]
    if missing: raise ValueError('Archive appears incomplete. Missing titles:\n'+'\n'.join(missing))
    outputs={**prepare(blogs,'posts','post',ROOT),**prepare(stories or [],'chapters','chapter',ROOT)}
    conflicts=[p for p,t in outputs.items() if p.exists() and p.read_text(encoding='utf-8')!=t]
    if conflicts: raise ValueError('Existing content differs; refusing to overwrite:\n'+'\n'.join(str(p) for p in conflicts))
    # Only write after all records and all existing conflicts have been checked.
    for p,t in outputs.items(): p.parent.mkdir(parents=True,exist_ok=True);p.write_text(t,encoding='utf-8')
    report={'posts':len(blogs),'chapters':len(stories) if stories is not None else None,'post_slugs':[x['slug'] for x in blogs],'chapter_slugs':[x['slug'] for x in stories] if stories is not None else None}
    (ROOT/'content/import-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    chapter_status = f'{len(stories)} chapters' if stories is not None else 'no story export supplied (chapters remain unverified)'
    print(f'Imported {len(blogs)} posts; {chapter_status}. Review the preview and set archive_reviewed in site.json only when satisfied. No contact data was exported.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument('--api-base');g.add_argument('--blog-json',type=Path);p.add_argument('--story-json',type=Path);p.add_argument('--legacy-site',default='https://kathy.li/');a=p.parse_args()
    try: run(a)
    except (ValueError,KeyError,TypeError,OSError) as e: p.exit(1,f'Import stopped: {e}\n')
