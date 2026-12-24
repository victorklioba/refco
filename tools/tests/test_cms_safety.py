"""Texts from the admin can't bring scripts to the site; an entry can't replace an existing page."""
import os
import sys
import unittest
from html.parser import HTMLParser

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'cms'))
import blocks  # noqa: E402
import build  # noqa: E402
from sanitize import sanitize  # noqa: E402

CLEAN = [
    '<p>Hello &amp; <strong>world</strong> &lt;3</p>',
    '<table class="uk-table uk-table-divider">\n<thead><tr><th>A</th><th>B</th></tr></thead>\n'
    '<tbody><tr><td>1</td><td>2</td></tr></tbody>\n</table>',
    '<ul class="uk-list uk-list-bullet"><li>a</li><li>b</li></ul>',
    '<p><a href="https://example.com/" target="_blank" rel="noopener noreferrer">x</a> '
    '<a href="mailto:a@b.c">m</a> <a href="tel:+380501234567">t</a> <a href="../kontakty.html#form">k</a></p>',
    '<p><img alt="Схема &quot;A&quot;" src="../build/uploads/x.jpg" loading="lazy"/><br/>текст</p>',
    '<iframe src="https://www.youtube-nocookie.com/embed/abc?rel=0" width="560" height="315" allowfullscreen></iframe>',
    '<p style="text-align: center">&nbsp;&copy; 5 &gt; 3</p>',
    '<blockquote><p>цитата <em>курсив</em> <del>ні</del> <code>R32 &lt; R410A</code></p></blockquote>',
]
DIRTY = {
    '<p>x</p><script>alert(1)</script><p onclick="a()">y</p>': '<p>x</p><p>y</p>',
    '<img src=x onerror=alert(1)>': '<img src="x">',
    '<a href="java\nscript:alert(1)">x</a>': '<a>x</a>',
    '<a href="&#106;avascript:alert(1)">x</a>': '<a>x</a>',
    '<a href=" JaVaScRiPt:alert(1)">x</a>': '<a>x</a>',
    '<a href="data:text/html,<script>alert(1)</script>">y</a>': '<a>y</a>',
    '<a href="vbscript:x">y</a>': '<a>y</a>',
    '<svg onload=alert(1)><circle/></svg>ok': 'ok',
    '<math><mi xlink:href="javascript:alert(1)">x</mi></math>': '',
    '<iframe src="https://evil.example/"></iframe>after': 'after',
    '<iframe srcdoc="<script>alert(1)</script>" src="https://www.youtube.com/embed/x"></iframe>':
        '<iframe src="https://www.youtube.com/embed/x"></iframe>',
    '<div data-uk-tooltip="title: <img src onerror=alert(1)>" uk-toggle="x" id="app">t</div>': '<div>t</div>',
    '<p style="text-align: center; position: fixed; background: url(x)">s</p>': '<p style="text-align: center">s</p>',
    '<form action="/x"><input name=a><button>go</button></form>tail': 'tail',
    '<style>body{display:none}</style>z': 'z',
    '<textarea><img src=x onerror=alert(1)></textarea>': '',
    '<base href="//evil/"><meta http-equiv=refresh content="0;url=//evil"><link rel=stylesheet href=//evil>k': 'k',
    '<img src="data:image/svg+xml;base64,AAAA">': '<img>',
    '<!-- c --!><script>alert(1)</script>-->': None,  # the exact rest depends on the Python version
    '<object data="x.swf"></object><embed src="x.swf">e': 'e',
    '<a href="https://example.com" target="_top" onmouseover="x()">x</a>': '<a href="https://example.com">x</a>',
    '<video src="javascript:alert(1)" controls></video>': '<video controls></video>',
}


class Attrs(HTMLParser):
    """Names of all attributes and tags, the way a parser sees them."""
    def __init__(self, markup):
        super().__init__()
        self.tags, self.names, self.urls = [], [], []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.names += [k for k, _ in attrs]
        self.urls += [(v or '').strip().lower() for k, v in attrs if k in ('href', 'src')]


class Sanitizer(unittest.TestCase):
    def test_clean_markup_is_untouched(self):
        for markup in CLEAN:
            removed = []
            self.assertEqual(sanitize(markup, removed), markup)
            self.assertEqual(removed, [], markup)

    def test_scripts_are_removed(self):
        for markup, want in DIRTY.items():
            out = sanitize(markup)
            if want is not None:
                self.assertEqual(out, want, markup)
            self.assertEqual(sanitize(out), out, f'not stable: {markup}')
            low = out.lower()
            for bad in ('<script', 'javascript:', 'onerror', 'onload', 'onclick', 'srcdoc', '<svg', '<style', '<form'):
                self.assertNotIn(bad, low, markup)

    def test_unclosed_tags_do_not_swallow_the_page(self):
        self.assertEqual(sanitize('<div><p>a<table><tr><td>b'), '<div><p>a</p><table><tr><td>b</td></tr></table></div>')
        self.assertEqual(sanitize('a</div></section></body>b'), 'ab')

    def test_no_hooks_for_site_scripts(self):
        # the old bundle starts Vue and UIkit components by id and by uk-/data- attributes
        out = sanitize('<div id="v-customer-list" data-uk-lightbox uk-sticky v-html="x" :class="y" @click="z">t</div>')
        self.assertEqual(out, '<div>t</div>')


class Markdown(unittest.TestCase):
    def test_plain_text_formats(self):
        self.assertEqual(build.markdown('Перший **абзац**.\n\n- a\n- b'),
                         '<p>Перший <strong>абзац</strong>.</p>\n<ul class="uk-list uk-list-bullet"><li>a</li><li>b</li></ul>')

    def test_injections(self):
        cases = ['[x](javascript:alert(1))', '![a" onerror="alert(1)](x.jpg)', '<script>alert(1)</script>',
                 '<img src=x onerror=alert(1)>', '> <a href="javascript:alert(1)">x</a>',
                 '<table><tr><td onclick="x()">1</td></tr></table>']
        for text in cases:
            for prefix in ('', '../'):
                seen = Attrs(build.markdown(text, prefix))
                self.assertNotIn('script', seen.tags, text)
                self.assertFalse([n for n in seen.names if n.startswith('on')], text)
                self.assertFalse([u for u in seen.urls if u.startswith('javascript:')], text)

    def test_links_and_media(self):
        for url in ('javascript:alert(1)', ' JaVa\tScript:alert(1)', 'data:text/html,x', 'vbscript:x', 'file:///etc/passwd'):
            self.assertEqual(blocks.link(url, '../'), '', url)
            self.assertEqual(build.media(url, '../'), '', url)
        for url, want in (('https://a.example/b', 'https://a.example/b'), ('/kontakty.html', '../kontakty.html'),
                          ('tel:+380501234567', 'tel:+380501234567'), ('#top', '#top'), ('porady.html', '../porady.html')):
            self.assertEqual(blocks.link(url, '../'), want)
            self.assertEqual(build.media(url, '../'), want)


class Pages(unittest.TestCase):
    def test_entry_does_not_replace_site_pages(self):
        build.OWNED.clear()
        self.assertFalse(build.may_create('index.html'))
        self.assertFalse(build.may_create('downloads.html'))
        self.assertTrue(build.may_create('news/no-such-page-yet.html'))
        build.OWNED.add('index.html')  # a page the generator made earlier may be rebuilt
        self.assertTrue(build.may_create('index.html'))
        build.OWNED.clear()


if __name__ == '__main__':
    unittest.main()
