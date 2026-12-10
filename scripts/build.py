#!/usr/bin/env python3
"""Generate real HTML pages for kathy.li, with no runtime backend."""
import argparse, html, json, re, shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit, parse_qs
import mistune
import yaml
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
STORY = '/storied/building-web-3.14'
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9._~\[\]-]*\Z')
YEAR_SLUG = re.compile(r'in-[0-9]{4}\Z')
E = lambda s: html.escape(str(s), quote=True)
MD = mistune.create_markdown(escape=False, hard_wrap=True, plugins=['strikethrough','table','task_lists','url'])

def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))

def valid_url(url):
    u = urlsplit(url)
    return u.scheme == 'https' and bool(u.netloc) and not u.username and not u.password

def form_url(url):
    return valid_url(url) and (urlsplit(url).netloc == 'forms.gle' or (urlsplit(url).netloc == 'docs.google.com' and urlsplit(url).path.startswith('/forms/')))

def asset_url(src, origin):
    if not src: return ''
    p = urlsplit(src)
    if p.path == '/.netlify/images' and (not p.netloc or p.netloc == urlsplit(origin).netloc or p.netloc.endswith('.netlify.app')):
        src = parse_qs(p.query).get('url',[''])[0]
        if not src: return ''
        p = urlsplit(src)
    if p.scheme and p.scheme not in ('http','https'): return ''
    return urljoin(origin+'/',src.lstrip('/') if not p.netloc else src)

def get_entries(root, kind):
    out=[]; seen=set()
    for path in sorted((root/'content'/kind).glob('*.md')):
        raw=path.read_text(encoding='utf-8')
        m=re.match(r'\A---\r?\n(.*?)\r?\n---\r?\n', raw, re.S)
        if not m: raise ValueError(f'Missing front matter: {path}')
        data=yaml.safe_load(m.group(1))
        if not isinstance(data,dict): raise ValueError(f'Invalid front matter: {path}')
        slug=data.get('slug',path.stem)
        if not isinstance(slug,str) or not SLUG.fullmatch(slug) or slug in {'.','..','index.html'} or slug in seen or (kind=='posts' and (slug=='test' or YEAR_SLUG.fullmatch(slug))):
            raise ValueError(f'Invalid, reserved or duplicate slug: {slug}')
        if path.stem != slug: raise ValueError(f'Filename must match slug: {path}')
        for k in ['title','order','created_date']:
            if k not in data or not str(data[k]).strip(): raise ValueError(f'Missing {k}: {path}')
        if not isinstance(data['title'],str): raise ValueError(f'Title must be text: {path}')
        seen.add(slug); data['slug']=slug; data['content']=raw[m.end():]
        out.append(data)
    # Legacy Mongo schemas order using strings; padded strings retain the same ordering.
    out.sort(key=lambda x:(str(x['order']),x['slug']))
    return out

def publication_year(entry):
    try:
        return f"{datetime.fromisoformat(str(entry['created_date']).replace('Z','+00:00')).year:04d}"
    except ValueError as exc:
        raise ValueError(f"Invalid publication date for {entry['slug']}: {entry['created_date']}") from exc

def year_picker(years, selected=None):
    choices=[('/penned/','All years',selected is None)]
    choices.extend((f'/penned/in-{year}/',year,year==selected) for year in years)
    options=''.join(f'<option value="{url}"'+(' selected' if active else '')+f'>{label}</option>' for url,label,active in choices)
    links=' · '.join(f'<a href="{url}"'+(' aria-current="page"' if active else '')+f'>{label}</a>' for url,label,active in choices)
    return ('<div class="blog-year-filter" data-blog-year-filter hidden>'
            '<label for="blog-year">Year</label>'
            f'<select id="blog-year">{options}</select></div>'
            f'<nav class="blog-year-links" aria-label="Blog archive by year" data-blog-year-links>{links}</nav>')

def date_label(value):
    try:
        x=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return f'{x.strftime("%B")} {x.day}, {x.year}'
    except ValueError: return str(value)

def narrow(body,width=400):
    return f'<div class="flex justify-center"><div class="w-full text-left mt-8 mb-6 page-narrow" style="max-width:{width}px">{body}</div></div>'

def article_html(content,origin,story=False):
    raw='<p>'+E(content).replace('\n','<br>')+'</p>' if story else MD(content)
    soup=BeautifulSoup(raw,'html.parser')
    # Imported content is authored by the site owner. Preserve the original source in Markdown;
    # avoid executing scripts, handlers and javascript: links in rendered articles.
    for t in soup.find_all(['script','object','embed','base','form','meta','link']): t.decompose()
    for t in soup.find_all(True):
        for a in list(t.attrs):
            if a.lower().startswith('on') or a.lower() in ('srcdoc','srcset'): del t[a]
        for a in ('href','src','poster','xlink:href'):
            v=t.get(a)
            if isinstance(v,str) and re.sub(r'\s+','',v).lower().startswith(('javascript:','vbscript:','data:text/html')): del t[a]
        if t.name=='img':
            src=asset_url(t.get('src',''),origin)
            if src.startswith(origin+'/'): src=src[len(origin):]
            if src: t['src']=src
            else: t.attrs.pop('src',None)
            t['alt']=t.get('alt',''); t['loading']='lazy'
        if t.name=='a' and '/.netlify/images?' in t.get('href',''):
            src=asset_url(t['href'],origin); t['href']=src or '#'
        if t.name=='iframe':
            src=t.get('src',''); u=urlsplit(src)
            if u.scheme!='https' or u.netloc not in {'www.youtube.com','www.youtube-nocookie.com','player.vimeo.com','docs.google.com'}: t.decompose(); continue
            t['loading']='lazy'; t['referrerpolicy']='strict-origin-when-cross-origin'
    return str(soup)

def layout(config,path,title,body,description='',image='',article=False,noindex=False,preview=False):
    origin=config['site_origin'].rstrip('/'); canonical=origin+path; ga=config['ga_measurement_id']
    full_title=title+' – '+config['title'] if title!=config['title'] else title
    img=asset_url(image,origin) or origin+'/cover.png'
    links=[('Home','/'),('About','/about/'),('Blog','/penned/'),('Contact','/contact/')]
    nav=[]
    for name,url in links:
        active=path==url or (url!='/' and path.startswith(url)); cls='visible' if active else 'invisible'
        current=' aria-current="page"' if path==url else ''
        nav.append(f'<a{current} class="group flex items-center justify-center text-gray-500 font-press-start text-[16px] font-bold" href="{url}"><span aria-hidden="true" class="mr-2 {cls} group-hover:visible">&lt;</span>{name}<span aria-hidden="true" class="ml-2 {cls} group-hover:visible">&gt;</span></a>')
    nav='\n'.join(nav)
    analytics='' if preview or not ga else f'<script async src="https://www.googletagmanager.com/gtag/js?id={E(ga)}"></script>\n<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag("js",new Date());gtag("config",{json.dumps(ga)},{{send_page_view:false}});</script>\n'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#e8e8e8"><title>{E(full_title)}</title>
<meta name="description" content="{E(description or '∞')}"><link rel="canonical" href="{E(canonical)}"><link rel="icon" href="/favicon.ico"><link rel="apple-touch-icon" href="/logo192.png"><link rel="manifest" href="/manifest.json">
<meta property="og:site_name" content="{E(config['title'])}"><meta property="og:type" content="{'article' if article else 'website'}"><meta property="og:title" content="{E(full_title)}"><meta property="og:url" content="{E(canonical)}"><meta property="og:description" content="{E(description or '∞')}"><meta property="og:image" content="{E(img)}"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:site" content="@kathybuilds"><meta name="twitter:title" content="{E(full_title)}"><meta name="twitter:description" content="{E(description or '∞')}"><meta name="twitter:image" content="{E(img)}">
{'<meta name="robots" content="noindex,nofollow">' if noindex or preview else ''}
<link href="https://fonts.googleapis.com/css2?family=Roboto+Mono:wght@400;500;700&family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600;6..72,700&display=swap" rel="stylesheet"><link rel="stylesheet" href="/assets/site.css"><link rel="stylesheet" href="/assets/static.css">{analytics}<script defer src="/assets/site.js"></script></head>
<body><header class="flex justify-center"><nav aria-label="Main navigation" class="w-full max-w-[480px] mt-8 mb-6"><div class="space-y-4">{nav}<button type="button" id="refresh" class="cursor-pointer group flex items-center justify-center text-gray-400 font-press-start text-[14px] font-medium underline mx-auto">Refresh</button></div></nav></header><main>{body}</main></body></html>'''

def build(root=ROOT,release=False):
    config=read_json(root/'site.json'); origin=config['site_origin'].rstrip('/')
    if not valid_url(origin) or urlsplit(origin).path: raise ValueError('site_origin must be HTTPS origin without a path')
    if not re.fullmatch(r'G-[A-Z0-9]+',config['ga_measurement_id']): raise ValueError('Invalid GA ID')
    posts=get_entries(root,'posts'); chapters=get_entries(root,'chapters'); expected=read_json(root/'content/archive-expected.json')
    years={}
    for post in posts: years.setdefault(publication_year(post),[]).append(post)
    years=dict(sorted(years.items(),reverse=True))
    contact=config.get('contact_form_url','').strip(); embed=config.get('contact_embed_url','').strip()
    if contact and not form_url(contact): raise ValueError('Use a published Google Forms responder URL')
    if embed and (not form_url(embed) or urlsplit(embed).netloc!='docs.google.com' or 'embedded=true' not in urlsplit(embed).query): raise ValueError('Use a Google Forms embed URL with embedded=true')
    missing=[t for t in expected if t not in {x['title'] for x in posts}]
    if release:
        errors=[]
        if not config.get('archive_reviewed'): errors.append('Archive not reviewed: import and verify all writing, then set archive_reviewed to true.')
        if missing: errors.append(f'{len(missing)} titles from the existing public blog index are missing. See content/archive-expected.json.')
        if not contact: errors.append('Google Forms responder link not configured.')
        if errors: raise ValueError('\n'.join(errors))
    dest=root/'dist'; shutil.rmtree(dest,ignore_errors=True); dest.mkdir()
    shutil.copytree(root/'assets',dest/'assets')
    for p in list((dest/'assets').iterdir()):
        if p.name not in {'site.css','static.css','site.js'}: shutil.move(str(p),str(dest/p.name))
    (dest/'.nojekyll').touch()
    (dest/'CNAME').write_text(urlsplit(origin).netloc+'\n')
    paths=[]
    def write(path,title,body,description='',image='',article=False,noindex=False):
        out=dest/path.strip('/')/'index.html' if path!='/' else dest/'index.html'; out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(layout(config,path,title,body,description,image,article,noindex,not release),encoding='utf-8')
        if not noindex: paths.append(path)
    projects=read_json(root/'content/home-projects.json'); sections=[]
    for p in projects:
        if p['url'] and not valid_url(p['url']): raise ValueError('Invalid project URL')
        name=E(p['name'])
        if p['url']: name=f'<a class="home-project" href="{E(p["url"])}">{name}</a>'
        sections.append(f'<p class="text-main-mint font-extrabold text-4xl">{name}</p><p class="text-gray-500 text-md mt-8 mb-8">{E(p["description"])}</p>')
    write('/',config['title'],'<div class="container mx-auto px-4 py-6"><div class="mt-6 mb-6 py-4"><p class="text-gray-500 mb-4">Kathy Li</p><h1 class="text-gray-800 text-lg mb-8">is currently building:</h1>'+''.join(sections)+'</div></div>','Kathy Li — currently building.')
    for name,title in [('about','About'),('order','Order Books By')]: write('/'+name+'/',title,(root/f'content/pages/{name}.html').read_text())
    body='<h1>Drop me a line</h1>'
    if contact:
        if embed:
            body+=f'<div class="contact-form" data-contact-form><p class="contact-status" role="status" hidden></p><template><iframe title="Contact Kathy Li" src="{E(embed)}" class="contact-embed" loading="eager" referrerpolicy="strict-origin-when-cross-origin" hidden></iframe></template></div>'
        body+=f'<p><a class="contact-button" href="{E(contact)}" data-event="contact_form_open">{"Open contact form in a new page" if embed else "Open contact form"}</a></p>'
    else: body+='<p>The contact form is not configured in this migration preview.</p><p>Facebook | Instagram | X | YouTube: @kathybuilds</p>'
    write('/contact/','Contact',narrow(body,640 if embed else 400))
    def collection(entries,base,title,story=False):
        head='<h1>'+('Chapter List' if story else 'Post List')+'</h1>'
        if story: head+="<p class=\"mb-4\">Pilot's editing is underway. First chapters will be added here soon. Stay tuned!</p>"
        if not story: head+=year_picker(years)
        ordered=entries if story else list(reversed(entries))
        if not story and missing and not release: head+=f'<p class="migration-note">Migration preview: {len(missing)} existing posts still need to be imported from the old backend.</p>'
        if story and not entries and not release: head+='<p class="migration-note">No chapters imported yet. Verify the legacy story collection before launch.</p>'
        head+='<ul class="list-disc list-inside">'+''.join(f'<li><a href="{base}/{E(x["slug"])}/">{E(x["title"])}</a></li>' for x in ordered)+'</ul>'
        if not story and missing and not release: head+='<h2 class="mt-8">Existing titles awaiting import</h2><ul class="list-disc list-inside">'+''.join('<li>'+E(t)+'</li>' for t in missing)+'</ul>'
        write(base+'/',title,narrow(head))
        if not story:
            for year,group in years.items():
                archive='<h1>Post List</h1>'+year_picker(years,year)
                archive+='<ul class="list-disc list-inside">'+''.join(f'<li><a href="{base}/{E(x["slug"])}/">{E(x["title"])}</a></li>' for x in reversed(group))+'</ul>'
                write(f'{base}/in-{year}/',f'Blog in {year}',narrow(archive),f'Posts published in {year} by Kathy Li.')
        for i,x in enumerate(entries):
            prev=entries[i-1] if i else None; nxt=entries[i+1] if i+1<len(entries) else None
            nav=[]
            for label,item in [('|< First',entries[0]),('<< Previous',prev),('Next >>',nxt),('Latest >|',entries[-1])]:
                if not item or item==x: nav.append(f'<span class="post-nav disabled" aria-disabled="true">{E(label)}</span>')
                else: nav.append(f'<a class="post-nav" href="{base}/{E(item["slug"])}/" data-nav="{E(label)}" data-slug="{E(item["slug"])}">{E(label)}</a>')
            rendered=article_html(x['content'],origin,story)
            desc=x.get('description') or re.sub(r'\s+',' ',BeautifulSoup(rendered,'html.parser').get_text(' ',strip=True))[:160]
            updated=x.get('updated_date'); updated_html=f'<p class="text-lg text-gray-500 mt-6 mb-4">Last updated: {E(date_label(updated))}</p>' if updated and str(updated)!=str(x['created_date']) else ''
            body=f'<article class="article-wrap"><h1 class="article-title">{E(x["title"])}</h1><p class="text-lg text-gray-500 mb-4">{E(date_label(x["created_date"]))}</p><div class="article-copy">{rendered}</div>{updated_html}<nav aria-label="{"Chapter" if story else "Post"} navigation" class="article-nav" data-kind="{"story" if story else "blog"}">{"".join(nav)}</nav></article>'
            write(base+'/'+x['slug']+'/',x['title'],body,desc,x.get('social_image',''),True)
    collection(posts,'/penned','Blog'); collection(chapters,STORY,'Building Web 3.14 (the Story)',True)
    test=(root/'content/pages/test.md').read_text(); write('/penned/test/','Test Post with Formatting',f'<article class="article-wrap"><h1 class="article-title">Test Post with Formatting</h1><p class="text-lg text-gray-500 mb-4">October 1, 2023</p><div class="article-copy">{article_html(test,origin)}</div></article>',noindex=True)
    (dest/'404.html').write_text(layout(config,'/404.html','Page not found',narrow('<h1>Page not found</h1><p><a class="project-link" href="/penned/">Go to the blog</a> or <a class="project-link" href="/">return home</a>.</p>'),noindex=True,preview=not release))
    if release:
        (dest/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+E(origin+p)+'</loc></url>' for p in paths)+'</urlset>')
        (dest/'robots.txt').write_text(f'User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n')
    else: (dest/'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    print(f'Built {len(paths)} indexed routes + test + 404; {len(posts)} posts; {len(chapters)} chapters. {"RELEASE" if release else "PREVIEW (analytics disabled)"}.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--release',action='store_true');a=p.parse_args()
    try: build(release=a.release)
    except (ValueError, OSError, yaml.YAMLError) as e: p.exit(1,f'Build stopped: {e}\n')
