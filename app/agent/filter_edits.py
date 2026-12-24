"""Recognize a whole edit of one filter, never a fragment of a longer request.

Only produce existing unambiguous search commands. Both parsers still run
their normal checks. Nothing in this module can select or rate an item.
"""
from __future__ import annotations

import re
import unicodedata

from app.agent import evidence, genres
from app.agent.intents import IntentContext
from app.agent.lexicon import number

_KEEP = re.compile(
    r"(?:其他|其它|其余|别的|剩下的)(?:条件|筛选|要求|设置)?(?:都)?(?:不变|照旧|保留|不改|别动)"
    r"|(?:主题|类型|题材)(?:不变|照旧|保留|别动)"
    r"|(?:保留|保持)(?:其他|其余|原有|原来)(?:的)?(?:条件|筛选|设置|类型和排除项)"
    r"|(?:keep (?:the |my )?(?:theme|genre|other filters)|same filters|keep everything else)(?: unchanged)?"
)
_CAP = re.compile(
    r"(?:(?:只|请|把|只把)?(?P<field>片长|时长|总集数|集数)?(?:上限|限制)(?:调整为|改成|改为|设成|设为|设到|为|是)"
    r"|(?:请|只)?(?:改成|改为|调整为|最多|不超过|不要超过|别超过|最长)"
    r"|(?:set (?:the )?(?P<set>runtime|episode) (?:cap|limit) to|cap (?:the )?(?P<cap>runtime|episodes) at"
    r"|(?:except )?max(?:imum)? (?P<max>runtime|episode count)(?: is(?: now)?)?|at most) )?"
    r"\s*(?P<n>[0-9]{1,4}|[零一二两三四五六七八九十百]{1,7})\s*"
    r"(?P<unit>分钟|小时|集|minutes?|mins?|hours?|hrs?|h|episodes?|eps?)"
    r"\s*(?P<suffix>以内|封顶|为上限|max(?:imum)?)?"
)
_ALLOW = re.compile(
    r"(?:只)?(?:取消|解除|撤掉|去掉)对(?P<cn>[\u4e00-\u9fff]{2})片?的排除"
    r"|(?:不用|不再|不必)排除(?P<pre>[\u4e00-\u9fff]{2})片?了?"
    r"|(?P<post>[\u4e00-\u9fff]{2})片?(?:不用|不再|不必)排除了?"
    r"|(?:remove|drop|clear) (?:only )?(?:the )?(?P<en>[a-z -]{2,24}) exclusion"
    r"|stop excluding (?P<verb>[a-z -]{2,24})(?: movies| films)?"
)
_DROP = re.compile(
    r"(?:drop|remove|lift|clear) (?:the |my )?(runtime|episode) (?:limit|cap)"
    r"|(?:取消|移除|撤掉|去掉)(片长|时长|集数)(?:上限|限制)"
    r"|(?:取消|移除|撤掉|去掉)?([0-9]{1,4}|[零一二两三四五六七八九十百]{1,7})(分钟|集)的(片长|时长|集数)?限制(?:取消|移除|撤掉|去掉)?"
)
_MOVIE = {'片长','时长','runtime'}
_ANIME = {'集数','总集数','episode','episode count','episodes'}


def _genre(raw: str) -> str | None:
    if raw in genres.MOVIE_GENRES:
        return raw
    if not raw.isascii():
        return None
    words = raw.removesuffix(' movies').removesuffix(' films')
    meanings = set().union(*(v for p, v in evidence.ENGLISH_THEME.items() if p.fullmatch(words)))
    # The exclusion list can only contain movie genres (e.g. action, never 热血).
    meanings.intersection_update(genres.MOVIE_GENRES)
    return next(iter(meanings)) if len(meanings) == 1 else None


def canonical_edit(message: str, context: IntentContext) -> str:
    if len(message) > 150:
        return message
    text = unicodedata.normalize('NFKC', message).casefold().strip().rstrip('.。')
    if any(text == unicodedata.normalize('NFKC', t).casefold().strip().rstrip('.。') for t in context.titles):
        return message
    parts = re.split(r'\s*[,。;.]\s*', text)
    if len(parts) == 2 and _KEEP.fullmatch(parts[0]):
        text = parts[1]
    elif len(parts) == 2 and _KEEP.fullmatch(parts[1]):
        text = parts[0]
    elif len(parts) != 1:
        return message
    movie = context.filters.domain == 'movie'
    unit = '分钟' if movie else '集'
    field = '片长' if movie else '集数'
    wrong = _ANIME if movie else _MOVIE
    if match := _CAP.fullmatch(text):
        prefix = text[:match.start('n')].strip()
        if re.fullmatch(r'(?:只|请)?(?:改成|改为|调整为)?', prefix) and not match['suffix']:
            return message
        if any(match[name] in wrong for name in ('field', 'set', 'cap', 'max')):
            return message
        u = match['unit']
        if movie == (u == '集' or u.startswith('ep')):
            return message
        value = number(match['n'])
        if value and value.is_integer() and not re.search(r'[十百]{2}|百.*百|十.*十|十.*百', match['n']):
            count = int(value) * (60 if u == '小时' or u.startswith('h') else 1)
            if 0 < count <= 9999:
                return f'最多{count}{unit}'
    elif match := _DROP.fullmatch(text):
        en, cn, old, old_unit, label = match.groups()
        if not any(t in wrong for t in (en, cn, label)):
            if not old or (old_unit == unit and number(old) == context.filters.length_limit
                           and context.filters.length_limit and re.search('取消|移除|撤掉|去掉', text)):
                return f'取消{field}限制'
    elif movie and (match := _ALLOW.fullmatch(text)):
        genre = _genre(next(t for t in match.groups() if t))
        if genre and genre in context.avoided:
            return f'不用排除{genre}片了'
    return message
