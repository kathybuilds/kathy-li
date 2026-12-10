#!/usr/bin/env python3
"""Offline tests using synthetic article bodies; never modifies the real content directory."""
import json, shutil, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from bs4 import BeautifulSoup
import build, import_archive

class MigrationTests(unittest.TestCase):
    def test_preview_and_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'site';shutil.copytree(build.ROOT,root,ignore=shutil.ignore_patterns('dist','__pycache__','.git','.venv'))
            # Isolate fixtures from real imported content.
            for kind in ('posts','chapters'):
                for existing in (root/'content'/kind).glob('*.md'): existing.unlink()
            cfg=json.loads((root/'site.json').read_text());cfg.update(archive_reviewed=False,contact_form_url='',contact_embed_url='');(root/'site.json').write_text(json.dumps(cfg))
            build.build(root)
            with self.assertRaisesRegex(ValueError,'Archive not reviewed'):build.build(root,release=True)
            expected=json.loads((root/'content/archive-expected.json').read_text())
            blogs=[]
            for i,title in enumerate(reversed(expected),1):
                slug='honest-ai-day-8' if title==expected[0] else '4-4x4-[4x5][5x5]' if title=='Foursquare Day' else 'fixture-'+str(i)
                blogs.append({'slug':slug,'title':title,'post_number':f'{i:04}','content':'# Test body\n\nA **bold** word.\n\n![Comic](comics/1.png)\n\n<img src="/.netlify/images?url=cover.png&w=800">\n\n<script>alert(1)</script>','created_date':{'$date':'2026-01-01T00:00:00Z'},'social_image':'cover.png'})
            stories=[{'slug':'fixture-chapter','title':'Fixture chapter','chapter_number':'001','content':'First line\nSecond line','created_date':'2026-01-01'}]
            bp=Path(tmp)/'blogs.json';sp=Path(tmp)/'stories.json';bp.write_text(json.dumps(blogs));sp.write_text(json.dumps(stories))
            old=import_archive.ROOT;import_archive.ROOT=root
            try:
                args=SimpleNamespace(blog_json=bp,story_json=sp,api_base=None,legacy_site='https://kathy.li/')
                args.story_json=None;import_archive.run(args)
                self.assertIsNone(json.loads((root/'content/import-report.json').read_text())['chapters'])
                args.story_json=sp;import_archive.run(args);import_archive.run(args)
                # Prevent accidental overwrite of a manually edited article.
                changed=root/'content/posts/honest-ai-day-8.md';before=changed.read_text();changed.write_text(before+'\nEdit')
                with self.assertRaisesRegex(ValueError,'refusing to overwrite'):import_archive.run(args)
                changed.write_text(before)
            finally:import_archive.ROOT=old
            cfg=json.loads((root/'site.json').read_text());cfg.update(archive_reviewed=True,contact_form_url='https://docs.google.com/forms/d/e/TEST/viewform');(root/'site.json').write_text(json.dumps(cfg))
            build.build(root,release=True)
            dest=root/'dist';article=BeautifulSoup((dest/'penned/honest-ai-day-8/index.html').read_text(),'html.parser')
            self.assertIn(expected[0],article.title.string);self.assertTrue(article.select_one('.article-copy strong'));self.assertEqual(article.select_one('.article-copy img')['src'],'/comics/1.png');self.assertEqual(article.select('.article-copy img')[1]['src'],'/cover.png');self.assertFalse(article.select_one('.article-copy script'));self.assertEqual(article.select_one('meta[property="og:image"]')['content'],'https://kathy.li/cover.png');self.assertIn('G-TT64ZZ0JBT',str(article.head));self.assertEqual(len(article.select('[data-nav]')),2)
            chapter=BeautifulSoup((dest/'storied/building-web-3.14/fixture-chapter/index.html').read_text(),'html.parser');self.assertTrue(chapter.select_one('.article-copy br'))
            self.assertEqual(len(BeautifulSoup((dest/'penned/index.html').read_text(),'html.parser').select('main li a')),18)
            for page in dest.rglob('*.html'):
                doc=BeautifulSoup(page.read_text(),'html.parser')
                for node in doc.select('a[href],img[src],script[src],link[href]'):
                    u=node.get('href') or node.get('src')
                    if not u or not u.startswith('/') or u.startswith('//'):continue
                    target=dest/u.split('?')[0].split('#')[0].lstrip('/')
                    self.assertTrue(target.exists(),(page,u))
            self.assertTrue((dest/'sitemap.xml').exists());self.assertIn('forms/d/e/TEST', (dest/'contact/index.html').read_text())
            contact=BeautifulSoup((dest/'contact/index.html').read_text(),'html.parser')
            self.assertIsNone(contact.select_one('[data-contact-form]'))
            self.assertEqual(contact.select_one('.contact-button').get_text(),'Open contact form')
            cfg['contact_embed_url']='https://docs.google.com/forms/d/e/TEST/viewform?embedded=true';(root/'site.json').write_text(json.dumps(cfg))
            build.build(root,release=True)
            contact=BeautifulSoup((dest/'contact/index.html').read_text(),'html.parser')
            self.assertEqual(contact.select_one('main h1').get_text(),'Drop me a line')
            self.assertTrue(contact.select_one('.contact-status[role="status"][hidden]'))
            self.assertTrue(contact.select_one('template iframe[hidden][loading="eager"]'))
            self.assertEqual(contact.select_one('.contact-button').get_text(),'Open contact form in a new page')

    def test_year_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'site';shutil.copytree(build.ROOT,root,ignore=shutil.ignore_patterns('dist','__pycache__','.git','.venv'))
            for existing in (root/'content/posts').glob('*.md'): existing.unlink()
            (root/'content/archive-expected.json').write_text('[]')
            cfg=json.loads((root/'site.json').read_text());cfg.update(archive_reviewed=True,contact_form_url='https://docs.google.com/forms/d/e/TEST/viewform',contact_embed_url='');(root/'site.json').write_text(json.dumps(cfg))
            def post(slug,date,order,updated=None):
                meta=dict(title=slug,slug=slug,order=order,created_date=date)
                if updated: meta['updated_date']=updated
                (root/'content/posts'/f'{slug}.md').write_text('---\n'+json.dumps(meta)+'\n---\n\nTest content.\n')
            post('old','2025-12-31','1','2027-01-01')
            post('recent','2026-01-01','2')
            post('latest','2026-12-31','3')
            build.build(root,release=True)
            dest=root/'dist'
            def page(path): return BeautifulSoup((dest/path/'index.html').read_text(),'html.parser')
            def choices(doc): return [x['value'] for x in doc.select('#blog-year option')]
            def posts(doc): return [x['href'] for x in doc.select('main ul li a')]
            all_posts=page('penned')
            self.assertEqual(choices(all_posts),['/penned/','/penned/in-2026/','/penned/in-2025/'])
            self.assertEqual(posts(all_posts),['/penned/latest/','/penned/recent/','/penned/old/'])
            self.assertEqual(all_posts.select_one('#blog-year option[selected]')['value'],'/penned/')
            archive=page('penned/in-2025')
            self.assertEqual(posts(archive),['/penned/old/'])
            self.assertEqual(archive.select_one('#blog-year option[selected]')['value'],'/penned/in-2025/')
            self.assertEqual(archive.select_one('link[rel="canonical"]')['href'],'https://kathy.li/penned/in-2025/')
            self.assertEqual(posts(page('penned/in-2026')),['/penned/latest/','/penned/recent/'])
            self.assertFalse((dest/'penned/in-2027').exists())
            self.assertTrue(archive.select_one('[data-blog-year-links] a[aria-current="page"]'))
            self.assertIsNone(page('penned/old').select_one('#blog-year'))
            self.assertTrue(page('penned/old').select_one('[data-nav][href="/penned/recent/"]'))
            post('future','2027-01-01','4')
            build.build(root,release=True)
            self.assertEqual(choices(page('penned')),['/penned/','/penned/in-2027/','/penned/in-2026/','/penned/in-2025/'])
            self.assertEqual(posts(page('penned/in-2027')),['/penned/future/'])
            self.assertIn('https://kathy.li/penned/in-2027/',(dest/'sitemap.xml').read_text())
            post('in-2028','2027-01-02','5')
            with self.assertRaisesRegex(ValueError,'reserved'): build.build(root,release=True)

if __name__=='__main__':unittest.main()
