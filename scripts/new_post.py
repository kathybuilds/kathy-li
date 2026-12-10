#!/usr/bin/env python3
import argparse,json,re
from datetime import datetime,timezone
from pathlib import Path
from build import get_entries,ROOT,SLUG,YEAR_SLUG
p=argparse.ArgumentParser();p.add_argument('slug');p.add_argument('title');p.add_argument('--date',default=datetime.now(timezone.utc).date().isoformat());a=p.parse_args()
if not SLUG.fullmatch(a.slug) or a.slug in {'test','index.html'} or YEAR_SLUG.fullmatch(a.slug):p.error('Use a URL-safe slug other than test, index.html or in-YYYY (reserved for year archives).')
path=ROOT/'content/posts'/f'{a.slug}.md'
if path.exists():p.error('Post already exists.')
entries=get_entries(ROOT,'posts')
# Mongo orders strings lexicographically. Try the next numeric order at the existing
# width; if it would sort before the maximum, append a suffix that sorts after it.
orders=[str(x['order']) for x in entries];maximum=max(orders,default='00000000');candidate=''
if maximum.isdigit() and all(o.isdigit() for o in orders):
    candidate=str(int(maximum)+1).zfill(len(maximum))
    if candidate<=maximum:candidate=''
order=candidate or maximum+'~'
meta={'title':a.title,'slug':a.slug,'order':order,'created_date':a.date}
path.write_text('---\n'+json.dumps(meta,ensure_ascii=False,indent=2)+'\n---\n\nWrite your post here.\n',encoding='utf-8');print(path.relative_to(ROOT))
