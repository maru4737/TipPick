"""Reference discovery for official documents, web search, and community tips.

Official documents remain the strongest evidence, but they are no longer a
prerequisite for a low-risk tip. Search/community references are recorded with
their provenance and remain ineligible for automatic publication until usage
permission is confirmed by the publication gate.
"""
import hashlib
import ipaddress
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
import urllib.request
from html.parser import HTMLParser
from xml.etree import ElementTree


SOURCES = {
    'venv': 'https://docs.python.org/3/tutorial/venv.html',
    'json': 'https://docs.python.org/3/library/json.html',
    'pathlib': 'https://docs.python.org/3/library/pathlib.html',
    # Official source discovered for the owner's marriage-support topic.
    'marriage-support-2027': 'https://moel.go.kr/news/enews/report/enewsView.do?news_seq=19843',
    # Official everyday-life reference.  The page is useful for drafting, but
    # its public-use terms are not a blanket commercial/derivative licence.
    'food-fridge-storage': 'https://www.foodsafetykorea.go.kr/portalmobile/content/detail.do?bbs_no=bbs427&ntctxt_no=1069310',
}

SOURCE_METADATA = {
    SOURCES['venv']: {'publisher': 'Python Software Foundation', 'license_url': 'https://docs.python.org/3/license.html', 'source_type': 'official', 'use_allowed': True},
    SOURCES['json']: {'publisher': 'Python Software Foundation', 'license_url': 'https://docs.python.org/3/license.html', 'source_type': 'official', 'use_allowed': True},
    SOURCES['pathlib']: {'publisher': 'Python Software Foundation', 'license_url': 'https://docs.python.org/3/license.html', 'source_type': 'official', 'use_allowed': True},
    SOURCES['marriage-support-2027']: {
        'publisher': '고용노동부',
        'license_url': 'https://moel.go.kr/copyright.do',
        'discovery': 'official-government-registry-match',
        'source_type': 'official',
        'use_allowed': True,
    },
    SOURCES['food-fridge-storage']: {
        'publisher': '식품안전나라',
        'license_url': 'https://www.foodsafetykorea.go.kr/portal/member/policyView.do',
        'discovery': 'official-government-registry-match',
        'source_type': 'official',
        'use_allowed': False,
        'rights_status': '공공누리 출처표시·상업적 이용금지·변경금지 조건 확인 필요',
    },
}


SEARCH_ENDPOINT = 'https://www.bing.com/search?format=rss&q='


def _search_query(request: str) -> str:
    # The owner request also contains routing, QA, and publication instructions.
    # Never send those operational clauses to a search engine: they produce
    # unrelated results and make the PM reject a valid topic.
    supplemental = re.search(r'추가\s*검색어\s*:\s*(.+)', request, flags=re.I | re.S)
    if supplemental:
        candidate = re.sub(r'\s+', ' ', supplemental.group(1)).strip(' .,:')
        if len(candidate) >= 2:
            return candidate[:160]
    quoted = re.search(r"[‘“\"']\s*([^‘’”\"']{2,140}?)\s*[’”\"']", request)
    if quoted:
        return re.sub(r'\s+', ' ', quoted.group(1)).strip()
    # A content request often starts with the topic and then adds the
    # production workflow, for example "주제에 대한 새 글을 ...".  Prefer
    # that leading topic over a later operational phrase such as
    # "주제 문장만 검색하고".
    leading_topic = re.search(
        r'^\s*[‘“\"\']?(.{2,140}?)(?:에\s*대한\s*새\s*(?:글|콘텐츠)|에\s*관한\s*새\s*(?:글|콘텐츠)|관련\s*새\s*(?:글|콘텐츠))',
        request,
        flags=re.I,
    )
    if leading_topic:
        candidate = re.sub(r'\s+', ' ', leading_topic.group(1)).strip(' .,:\"\'’”')
        if len(candidate) >= 2:
            return candidate[:160]
    topic = re.search(
        r'(?:주제|소재)\s*(?:는|은|:)?\s*(.+?)(?:으로\s*(?:해|작성|만들)|로\s*(?:해|작성|만들)|\.|$)',
        request,
        flags=re.I,
    )
    if topic:
        candidate = re.sub(r'\s+', ' ', topic.group(1)).strip(' .,:')
        # Do not mistake an instruction such as "주제 문장만 검색하고" for
        # the article topic.  If it contains workflow markers, continue to
        # the safer leading/fallback extraction below.
        if len(candidate) >= 2 and not re.search(
            r'(검색|검색어|문장만|PM이|팀|검수|등록|공개|발행|진행)', candidate, flags=re.I
        ):
            return candidate[:160]
    query = re.sub(r'https?://[^\s<>]+', ' ', request)
    query = re.sub(r'(PM이|팀에|나눠서|진행해|공식 자료만|기다리지 말고|검색 결과와|사용자 경험 자료를|구분해|확인하고|확인 가능한 내용만|작성해|이미지가 필요하면|이미지팀과|독립 이미지 QA가|판단해|모든 검수 완료 후|블로그 DB에|초안으로 등록하되|자동 공개는 하지 말고|각 팀 결과와|멈춘 원인을|지시센터에|남겨줘)', ' ', query, flags=re.I)
    query = re.sub(r'(새\s*(?:콘텐츠|글)|콘텐츠|컨텐츠|포스팅|블로그|인터넷|최근뉴스|서칭|검색|조사|제작|작성|만들어|만들|추가|시작|너가|니가|하나|한개|글|이여씀|이었음|해서|에서|해줘|줘|해|좀|부터|들을|들|를|을)', ' ', query, flags=re.I)
    query = re.sub(r'\s+', ' ', query).strip(' .,:')
    # A generic "make content" is not a topic (and must not become a search
    # for conversational words).
    return query[:160] or '생활 정리 수납 실천 팁'


def _public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('검색·사용자 자료는 https 공개 URL만 사용할 수 있습니다.')
    host = parsed.hostname.lower().rstrip('.')
    if host in {'localhost', 'localhost.localdomain'} or host.endswith('.local'):
        raise ValueError('내부 네트워크 주소는 참고 자료로 사용할 수 없습니다.')
    try:
        address = ipaddress.ip_address(host)
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise ValueError('내부 네트워크 주소는 참고 자료로 사용할 수 없습니다.')
    except ValueError as exc:
        if str(exc) == '내부 네트워크 주소는 참고 자료로 사용할 수 없습니다.':
            raise
    return url


def select_source(request: str) -> dict:
    """Choose a reference tier without requiring an official source.

    Unknown low-risk topics become a web-search plan. The actual search is
    performed by ``fetch_source`` so its result URLs, snippets, and timestamp
    can be persisted in the content run evidence.
    """
    normalized = request.lower()
    # Use the cleaned article topic for source selection too. Routing text can
    # mention implementation terms such as "JSON 처리"; those words must not
    # silently select an unrelated built-in Python document.
    topic = _search_query(request).lower()
    urls = re.findall(r'https?://[^\s<>]+', request)
    if urls:
        if len(urls) != 1:
            raise ValueError('참고 URL은 한 번에 하나만 지정해 주세요.')
        if urls[0] in SOURCE_METADATA:
            url = urls[0]
            return {'url': url, **SOURCE_METADATA[url]}
        url = _public_url(urls[0])
        return {'url': url, 'publisher': '사용자 제공 자료', 'source_type': 'community',
                'use_allowed': False, 'discovery': 'owner-provided-community-url'}
    elif any(word in topic for word in ('결혼', '혼인', '혼인지원금')) and any(
        word in topic for word in ('100만원', '100 만원', '지원금', '돈준대', '돈 준대')
    ):
        url = SOURCES['marriage-support-2027']
        return {'url': url, **SOURCE_METADATA[url]}
    elif any(word in topic for word in ('냉장고', '식품 보관', '식재료 보관', '음식 보관', '식품안전')):
        url = SOURCES['food-fridge-storage']
        return {'url': url, **SOURCE_METADATA[url]}
    elif any(word in topic for word in ('python', '파이썬', '가상환경', 'venv', 'json', 'pathlib')):
        key = 'json' if 'json' in topic else 'pathlib' if 'pathlib' in topic else 'venv' if any(w in topic for w in ('venv','가상환경')) else None
        if key:
            url = SOURCES[key]
            return {'url': url, **SOURCE_METADATA[url]}
    return {'url': None, 'publisher': '웹 검색 결과', 'source_type': 'search',
            'use_allowed': False, 'discovery': 'bounded-web-search', 'query': _search_query(request)}


class SourceText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = max(0, self.skip-1)

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('source redirect requires registry review')


class SearchResultParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.current_result = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get('class') or '').split())
        if tag == 'a' and 'result__a' in classes:
            self.current = 'title'
            self.current_result = {'href': attrs.get('href', ''), 'title': ''}
        elif tag in ('a', 'div') and 'result__snippet' in classes and self.current_result is not None:
            self.current = 'snippet'
            self.current_result['snippet'] = ''

    def handle_data(self, data):
        if self.current and self.current_result is not None:
            self.current_result[self.current] = self.current_result.get(self.current, '') + data

    def handle_endtag(self, tag):
        if tag == 'a' and self.current == 'title' and self.current_result is not None:
            self.current = None
        elif self.current == 'snippet' and tag in ('a', 'div'):
            href = self.current_result.get('href', '')
            if href.startswith('//duckduckgo.com/l/'):
                href = parse_qs(urlparse(href).query).get('uddg', [''])[0]
            href = unquote(href)
            if href.startswith('https://'):
                self.current_result['url'] = href
                self.results.append({k: str(v).strip() for k, v in self.current_result.items() if k != 'href'})
            self.current = None
            self.current_result = None


def search_web(query: str) -> list[dict]:
    request = urllib.request.Request(
        SEARCH_ENDPOINT + quote_plus(query),
        headers={'User-Agent': 'AI-Blog-Factory/1.0 reference-discovery', 'Accept-Language': 'ko,en;q=0.8'},
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
        raw = response.read(400001)
    results = []
    try:
        root = ElementTree.fromstring(raw)
        for item in root.findall('./channel/item'):
            title = (item.findtext('title') or '').strip()
            url = (item.findtext('link') or '').strip()
            snippet = (item.findtext('description') or '').strip()
            if title and url.startswith('https://'):
                published = (item.findtext('pubDate') or '').strip()
                results.append({'url': url, 'title': title, 'snippet': snippet, 'published_at': published})
    except ElementTree.ParseError:
        # Keep a small HTML fallback for configured providers that return the
        # DuckDuckGo-style result markup.
        parser = SearchResultParser()
        parser.feed(raw.decode('utf-8', errors='replace'))
        results = parser.results
    unique = []
    seen = set()
    for result in results:
        url = result.get('url')
        if url and url not in seen and result.get('title'):
            unique.append(result)
            seen.add(url)
    if not unique:
        raise ValueError('검색 결과를 찾지 못했어요. 다른 표현으로 다시 시도해 주세요.')
    return unique[:5]


def _fetch_page(url: str) -> tuple[bytes, str]:
    with urllib.request.build_opener(NoRedirect).open(
        urllib.request.Request(url, headers={'User-Agent': 'AI-Blog-Factory/1.0 reference-discovery'}), timeout=20
    ) as response:
        raw = response.read(800001)
        if len(raw) > 800000:
            raise ValueError('source size cap exceeded')
    parser = SourceText()
    parser.feed(raw.decode('utf-8', errors='replace'))
    text = '\n'.join(parser.parts)
    marker = text.find('¶')
    if marker >= 0:
        text = text[max(0, marker-120):]
    return raw, text[:12000]


def _precollected_source(request: str, collection_store) -> dict | None:
    """Reuse a successful daily collection before starting a new web search."""
    if collection_store is None or not hasattr(collection_store, 'find_collection_items'):
        return None
    items = collection_store.find_collection_items(_search_query(request), limit=5)
    if not items:
        return None
    primary = items[0]
    text = '\n'.join(
        f"[{item['source_kind']}] {item['title']}\n{item['snippet']}\n참고 URL: {item['url']}"
        for item in items
    )
    raw = text.encode('utf-8')
    return {
        'url': primary['url'],
        'publisher': primary['domain'] or '일일 수집 자료',
        'source_type': 'precollected',
        'use_allowed': False,
        'discovery': 'daily-source-collection',
        'collection_run_id': primary['collection_run_id'],
        'related_urls': [item['url'] for item in items],
        'search_results': [
            {'url': item['url'], 'title': item['title'], 'snippet': item['snippet'],
             'source_kind': item['source_kind'], 'rank': item['rank'],
             'popularity_signal': item['popularity_signal']}
            for item in items
        ],
        'checked_at': primary['checked_at'],
        'rights_status': primary['rights_status'],
        'text': text[:12000],
        'sha256': hashlib.sha256(raw).hexdigest(),
        'use': '일일 수집 후보를 요약하고 원문을 복제하지 않음',
    }


def fetch_source(request: str, collection_store=None) -> dict:
    pooled = _precollected_source(request, collection_store)
    if pooled:
        return pooled
    selected = select_source(request)
    if selected['source_type'] == 'search':
        results = search_web(selected['query'])
        # Lexical overlap is only a ranking hint, not proof of relevance.
        # PM must compare the material with the original topic and request
        # supplemental search when unsuitable. Do not discard valid synonyms.
        tokens=[w for w in re.findall(r'[가-힣A-Za-z0-9]+', selected['query'].casefold())
                if len(w)>=2 and w not in {'콘텐츠','만들어','만들어줘','작성','작성해줘','추가','검색','검색어','추가해줘','으로','에서'}]
        results=sorted(results,key=lambda r:sum(t in (r.get('title','')+' '+r.get('snippet','')).casefold() for t in tokens),reverse=True)
        primary = results[0]
        text = '\n'.join(f"{item['title']}\n{item.get('snippet', '')}\n참고 URL: {item['url']}" for item in results)
        raw = text.encode('utf-8')
        return {**selected, 'url': primary['url'], 'publisher': urlparse(primary['url']).hostname or '웹 검색 결과',
                'related_urls': [item['url'] for item in results],
                'checked_at': datetime.now(timezone.utc).isoformat(),
                'relevance_check_required':True,
                'search_results': results, 'text': text[:12000], 'sha256': hashlib.sha256(raw).hexdigest(),
                'use': '검색 결과를 요약하고 원문을 복제하지 않음'}
    if selected['source_type'] == 'community':
        _public_url(selected['url'])
    raw, text = _fetch_page(selected['url'])
    return {**selected, 'text': text, 'sha256': hashlib.sha256(raw).hexdigest(),
            'use': '원문을 복제하지 않고 요약하며 참고 URL과 출처 유형을 표시'}
