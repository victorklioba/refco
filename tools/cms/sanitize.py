"""Keeps HTML typed in the admin harmless: tools/cms/build.py passes every rendered text through it.

An editor may use raw HTML in a text (tables, for example). Without this filter a stolen or
careless admin account could put a script on every page of the site. The filter rebuilds the
HTML from the parsed tags, so what the browser sees is exactly what was checked:

  kept     structure and text tags (table, p, a, img, lists, headings, figure, video ...) with
           harmless attributes, links and pictures with http(s), mailto, tel or relative addresses,
           YouTube and Google Maps iframes
  removed  script, style, forms, SVG, other iframes, event handlers (onclick ...), javascript:
           links, data-* and uk-* attributes (they start UIkit components), comments

Python 3.8+, no third-party libraries. Clean input comes out unchanged.
"""
import html
import re
from html.entities import html5
from html.parser import HTMLParser

VOID = {'br', 'hr', 'img', 'col', 'source', 'wbr'}
ALLOWED = VOID | {
    'a', 'abbr', 'audio', 'b', 'blockquote', 'caption', 'cite', 'code', 'colgroup', 'dd', 'del', 'details',
    'div', 'dl', 'dt', 'em', 'figcaption', 'figure', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'i', 'iframe', 'ins',
    'kbd', 'li', 'mark', 'ol', 'p', 'picture', 'pre', 'q', 's', 'small', 'span', 'strong', 'sub', 'summary',
    'sup', 'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'time', 'tr', 'u', 'ul', 'video',
}
# removed together with everything inside them
DROP_CONTENT = {'script', 'style', 'iframe', 'object', 'applet', 'svg', 'math', 'template', 'noscript',
                'form', 'select', 'textarea', 'title', 'head', 'frameset', 'noembed', 'noframes', 'xmp', 'plaintext'}
GLOBAL_ATTRS = {'class', 'title', 'lang', 'dir', 'role', 'style', 'aria-label', 'aria-hidden', 'aria-describedby'}
TAG_ATTRS = {
    'a': {'href', 'target', 'rel', 'download'},
    'img': {'src', 'alt', 'width', 'height', 'loading', 'decoding'},
    'iframe': {'src', 'width', 'height', 'loading', 'allowfullscreen', 'frameborder'},
    'video': {'src', 'poster', 'width', 'height', 'controls', 'preload', 'muted', 'loop', 'playsinline'},
    'audio': {'src', 'controls', 'preload'},
    'source': {'src', 'type'},
    'td': {'colspan', 'rowspan', 'align', 'valign', 'width'},
    'th': {'colspan', 'rowspan', 'align', 'valign', 'width', 'scope'},
    'col': {'span', 'width'},
    'colgroup': {'span'},
    'table': {'width'},
    'ol': {'start', 'reversed', 'type'},
    'li': {'value'},
    'time': {'datetime'},
    'blockquote': {'cite'},
    'q': {'cite'},
    'details': {'open'},
}
URL_ATTRS = {'href', 'src', 'poster', 'cite'}
# a start tag that closes the element still open before it (HTML lets authors omit these end tags)
CLOSES = {
    'li': {'li'}, 'dt': {'dt', 'dd'}, 'dd': {'dt', 'dd'}, 'td': {'td', 'th'}, 'th': {'td', 'th'},
    'tr': {'td', 'th', 'tr'}, 'thead': {'td', 'th', 'tr', 'tbody', 'tfoot'},
    'tbody': {'td', 'th', 'tr', 'thead', 'tfoot'}, 'tfoot': {'td', 'th', 'tr', 'thead', 'tbody'},
}
CLOSE_P = {'p', 'div', 'ul', 'ol', 'dl', 'table', 'blockquote', 'pre', 'hr', 'figure', 'details',
           'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
LINK_SCHEMES = {'http', 'https', 'mailto', 'tel'}
MEDIA_SCHEMES = {'http', 'https'}
IFRAME_SRC = re.compile(r'https://(?:www\.youtube-nocookie\.com/embed/|www\.youtube\.com/embed/|'
                        r'maps\.google\.com/maps\?|www\.google\.com/maps/embed\?)[^\s"\'<>\\]*', re.I)
DATA_IMAGE = re.compile(r'data:image/(?:png|jpeg|gif|webp|avif);base64,[A-Za-z0-9+/=\s]+', re.I)
STYLE_PROPS = re.compile(
    r'(?:text-align|vertical-align|width|min-width|max-width|height|color|background-color|font-weight|font-style|'
    r'font-size|line-height|text-decoration|white-space|list-style-type|border(?:-[a-z]+){0,2}|'
    r'margin(?:-[a-z]+)?|padding(?:-[a-z]+)?)')
STYLE_VALUE = re.compile(r'[\w\s.,%#()+-]{1,80}')
STYLE_BAD = re.compile(r'url|expression|image|var\s*\(|attr\s*\(', re.I)
SCHEME = re.compile(r'([a-z][a-z0-9+.-]*):', re.I)


def esc_text(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def esc_attr(s):
    return html.escape(s, quote=False).replace('"', '&quot;')


def url_scheme(value):
    """Scheme the browser will see (it ignores spaces and control characters), '' for a relative URL."""
    m = SCHEME.match(re.sub(r'[\x00-\x20\x7f]+', '', value))
    return m.group(1).lower() if m else ''


def safe_url(tag, name, value):
    scheme = url_scheme(value)
    if not scheme:
        return True
    if tag == 'a' or name == 'cite':
        return scheme in LINK_SCHEMES
    if tag == 'img' and scheme == 'data':
        return bool(DATA_IMAGE.fullmatch(value.strip()))
    return scheme in MEDIA_SCHEMES


def safe_style(value):
    keep = []
    for decl in value.split(';'):
        prop, sep, val = decl.partition(':')
        prop, val = prop.strip().lower(), val.strip()
        if sep and STYLE_PROPS.fullmatch(prop) and STYLE_VALUE.fullmatch(val) and not STYLE_BAD.search(val):
            keep.append(f'{prop}: {val}')
    return '; '.join(keep)


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out = []
        self.removed = []
        self.open = []
        self.skip = None  # [tag, depth] while inside a removed element

    # ------------------------------------------------------------ tags
    def _attrs(self, tag, attrs):
        allowed = GLOBAL_ATTRS | TAG_ATTRS.get(tag, set())
        seen, parts, blank = set(), [], False
        for name, value in attrs:
            if name in seen or name not in allowed:
                self.removed.append(f'{tag}[{name}]')
                continue
            seen.add(name)
            if value is None:
                parts.append(f' {name}')
                continue
            if name in URL_ATTRS and not safe_url(tag, name, value):
                self.removed.append(f'{tag}[{name}={value[:40]}]')
                continue
            if name == 'style':
                clean = safe_style(value)
                if clean.count(':') < sum(1 for d in value.split(';') if d.strip()):
                    self.removed.append(f'{tag}[style]')
                if not clean:
                    continue
                value = clean
            if name == 'target':
                if value != '_blank':
                    continue
                blank = True
            parts.append(f' {name}="{esc_attr(value)}"')
        if blank and 'rel' not in seen:
            parts.append(' rel="noopener noreferrer"')
        return ''.join(parts)

    def _start(self, tag, attrs, closed):
        if self.skip:
            if tag == self.skip[0] and not closed:
                self.skip[1] += 1
            return
        if tag == 'iframe':
            src = dict(attrs).get('src') or ''
            if not IFRAME_SRC.fullmatch(src.strip()):
                self.removed.append(f'iframe[{src[:60]}]')
                if not closed:
                    self.skip = [tag, 1]
                return
        elif tag not in ALLOWED:
            self.removed.append(f'<{tag}>')
            if tag in DROP_CONTENT and not closed:
                self.skip = [tag, 1]
            return
        while self.open and (self.open[-1] in CLOSES.get(tag, ()) or (self.open[-1] == 'p' and tag in CLOSE_P)):
            self.out.append(f'</{self.open.pop()}>')
        if tag in VOID:
            self.out.append(f'<{tag}{self._attrs(tag, attrs)}{"/" if closed else ""}>')
        elif closed:  # <div/> is not self-closing in HTML
            self.out.append(f'<{tag}{self._attrs(tag, attrs)}></{tag}>')
        else:
            self.out.append(f'<{tag}{self._attrs(tag, attrs)}>')
            self.open.append(tag)

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[0]:
                self.skip[1] -= 1
                if not self.skip[1]:
                    self.skip = None
            return
        if tag in VOID or tag not in self.open:
            return  # stray closing tag
        while self.open:
            last = self.open.pop()
            self.out.append(f'</{last}>')
            if last == tag:
                break

    # ------------------------------------------------------------ text
    def handle_data(self, data):
        if not self.skip:
            self.out.append(esc_text(data))

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f'&{name};' if name + ';' in html5 else f'&amp;{name}')

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f'&#{name};')

    def handle_comment(self, data):
        pass

    def handle_decl(self, decl):
        pass

    def handle_pi(self, data):
        pass

    def unknown_decl(self, data):
        pass


def sanitize(markup, report=None):
    """Returns the cleaned HTML. `report`, if given, is a list that receives what was removed."""
    if not markup or ('<' not in markup and '&' not in markup):
        return markup or ''
    p = _Sanitizer()
    try:
        p.feed(markup)
        p.close()
    except Exception:  # the parser should accept anything; if it does not, show the text as is
        if report is not None:
            report.append('unparsable markup')
        return esc_text(markup)
    while p.open:
        p.out.append(f'</{p.open.pop()}>')
    if report is not None:
        report.extend(p.removed)
    return ''.join(p.out)
