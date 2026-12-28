"""Resolve Douyin shares without launching a browser or executing page scripts."""
import http.client
import json
import re
from common import strip_custom_schemes
import sys
from urllib.parse import urlsplit, urljoin, parse_qs

HOSTS = {'douyin.com', 'www.douyin.com', 'v.douyin.com', 'm.douyin.com',
         'iesdouyin.com', 'www.iesdouyin.com', 'm.iesdouyin.com'}
HELP = '请复制 https://www.douyin.com/user/ 开头的电脑端主页地址、作品链接或已有清单。'


def redirect(parts):
    conn = http.client.HTTPSConnection(parts.hostname, timeout=12)
    try:
        path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
        conn.request('GET', path, headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15'})
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return response.getheader('Location')
        return None
    finally:
        conn.close()


def resolve_share(text):
    text = strip_custom_schemes(text)
    match = re.search(r'https?://[a-z0-9._~:/?#@!$&()*+,;=%-]+', text, re.I)
    if not match:
        raise ValueError('未找到网页链接，已跳过应用唤起。' + HELP)
    url = match.group().rstrip('.,);')
    seen = set()
    for hop in range(6):
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or parts.netloc.lower() not in HOSTS:
            raise ValueError('已停止应用唤起或非抖音跳转。' + HELP)
        if url in seen:
            break
        seen.add(url)
        video = re.fullmatch(r'/(?:share/)?(video|note)/([0-9]{15,22})/?', parts.path)
        if video:
            kind, key = video.groups()
        else:
            profile = re.fullmatch(r'/(?:share/)?user/([A-Za-z0-9_=-]+)/?', parts.path)
            params = parse_qs(parts.query)
            key = (params.get('sec_uid') or params.get('sec_user_id') or [''])[0]
            if profile and not profile[1].isdigit():
                key = profile[1]
            if re.fullmatch(r'[A-Za-z0-9_=-]{6,256}', key) and not key.isdigit():
                kind = 'user'
            else:
                if hop == 5:
                    break
                try:
                    location = redirect(parts)
                except (OSError, http.client.HTTPException, UnicodeError) as exc:
                    raise ValueError('无法解析分享地址。' + HELP) from exc
                if not location:
                    break
                url = urljoin(url, location)
                continue
        return {'kind': kind, 'id': key, 'url': f'https://www.douyin.com/{kind}/{key}'}
    raise ValueError('未获得有效的网页地址，已停止跳转。' + HELP)


if __name__ == '__main__':
    try:
        print(json.dumps(resolve_share(sys.stdin.read())))
    except ValueError as exc:
        sys.exit(str(exc))
