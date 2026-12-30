"""Who is a program and not a person, by the User-Agent header. Plain substring checks: cheap on every request.

Programs are served like everybody else; they are only counted apart from people in the visit statistics.
"""

# Not a person in a browser: crawlers, link previews, HTTP libraries, headless and automated browsers.
NOT_PEOPLE = (
    'bot', 'crawl', 'spider', 'slurp', 'monitor', 'uptime', 'preview', 'fetcher', 'archiver',
    'chatgpt-user', 'perplexity-user', 'meta-externalagent',
    'cohere-ai', 'cohere-training-data-crawler', 'diffbot', 'omgili', 'img2dataset', 'scrapy', 'mistralai-user',
    'webzio-extended',
    'curl/', 'wget/', 'python-', 'httpx', 'aiohttp', 'go-http-client', 'okhttp', 'java/', 'apache-httpclient',
    'node-fetch', 'axios', 'undici', 'libwww', 'httpclient', 'guzzle',
    'headless', 'phantomjs', 'selenium', 'puppeteer', 'playwright', 'lighthouse', 'pagespeed',
    'facebookexternalhit', 'whatsapp', 'telegram', 'discord', 'skype', 'slack', 'embedly', 'vkshare',
)


def is_bot(user_agent):
    """True for anything that is not a browser of a person; an empty User-Agent too."""
    ua = (user_agent or '').lower()
    return not ua or any(marker in ua for marker in NOT_PEOPLE)
