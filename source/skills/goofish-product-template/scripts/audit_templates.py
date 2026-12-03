#!/usr/bin/env python3
"""闲鱼商品模板长度、首段标题规范与三份违禁/盗版/版权词库自动化合规扫描工具。"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys


SKILL_DIR = Path(__file__).resolve().parent.parent
REFERENCES_DIR = SKILL_DIR / 'references'

WORD_LIST_FILES = (
    ('商品违禁词', REFERENCES_DIR / 'prohibited-words.txt'),
    ('平台盗版违规词', REFERENCES_DIR / 'piracy-words.txt'),
    ('商品版权词', REFERENCES_DIR / 'copyright-words.txt'),
)

# 全品类及教辅/短剧高危零容忍目标词
HIGH_RISK_TERMS = (
    '夸克网盘', '百度网盘', '百度云', '网盘', '云资源', '云端资源',
    '加微信', '微信', '免费观看', '免费领',
    '尸体', '病历', '药品', '期货', '股市', '直播', '破解', '赚钱', '兼职',
    '工伤', '迷信', '银行', '武功', '病毒',
    '小学', '初中', 'PDF', '电子版', '电子书', '电子样书', '人教版', '教材', '官方电子',
)

# 已知在正常剧情/语境中常见的单字或角色名误报，单独归类提示而非阻断
KNOWN_FALSE_POSITIVE_WORDS = {
    '商品违禁词': frozenset({'平安', '操', '薇', '佛'}),
    '平台盗版违规词': frozenset(),
    '商品版权词': frozenset({'古灵', '女王', '傻了', '南风', '小六', '开始了', '芙蓉', '蔷薇', '香香'}),
}

BAD_HEADLINE_PREFIX_RE = re.compile(r'^【(?:高清PDF|全\d+集|第\d+[-~]\d+季)')


def load_word_list(path: Path) -> list[str]:
    """读取逗号/换行分隔的词库文件并去重保序返回词条列表。"""
    if not path.exists():
        raise FileNotFoundError(f'缺少词库文件：{path}')
    raw = path.read_text(encoding='utf-8', errors='replace')
    words: list[str] = []
    seen: set[str] = set()
    for part in re.split(r'[,，\n]+', raw):
        token = part.strip()
        if token and token.lower() not in seen:
            seen.add(token.lower())
            words.append(token)
    return words


def load_templates_from_json(path: Path, *, include_disabled: bool = False) -> list[dict]:
    """兼容加载标准导入文档（manifest.json）或数据库导出 JSON 列表。"""
    raw = path.read_text(encoding='utf-8')
    first_arr = raw.find('[')
    first_obj = raw.find('{')
    candidates = [idx for idx in (first_arr, first_obj) if idx != -1]
    if not candidates:
        raise ValueError(f'文件不包含有效 JSON：{path}')
    parsed = json.loads(raw[min(candidates):])

    if isinstance(parsed, dict):
        items = parsed.get('items') or parsed.get('templates') or []
    elif isinstance(parsed, list):
        items = parsed
    else:
        raise ValueError('JSON 根节点必须为数组或含 items/templates 的对象')

    normalized: list[dict] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        status = str(item.get('status') or 'active').strip().lower()
        if not include_disabled and status == 'disabled':
            continue
        normalized.append({
            'key': str(item.get('id') or item.get('code') or item.get('externalKey') or f'#{idx}'),
            'name': str(item.get('name') or item.get('templateName') or '').strip(),
            'desc': str(item.get('desc') or '').strip(),
            'title': str(item.get('title') or '').strip(),
            'separate': bool(item.get('title_desc_separate', item.get('titleDescSeparate', False))),
            'status': status,
        })
    return normalized


def find_word_pos(text_low: str, word: str) -> int:
    """查找词条位置；对 <=3 字符的纯英文短词施加字母边界以减少子串误报。"""
    wl = word.lower()
    if re.fullmatch(r'[a-z]+', wl) and len(wl) <= 3:
        matched = re.search(rf'(?<![a-z]){re.escape(wl)}(?![a-z])', text_low)
        return matched.start() if matched else -1
    return text_low.find(wl)


def audit_items(items: list[dict], *, max_len: int = 990) -> dict:
    """执行全量长度、首段规范、高危词与三份词库扫描，返回结构化报告。"""
    word_lists = {label: load_word_list(path) for label, path in WORD_LIST_FILES}

    length_errors: list[dict] = []
    prefix_warnings: list[dict] = []
    high_risk_hits: dict[str, list[dict]] = defaultdict(list)
    dict_real_hits: dict[str, dict[str, list[dict]]] = {
        label: defaultdict(list) for label, _ in WORD_LIST_FILES
    }
    dict_fp_hits: dict[str, dict[str, list[dict]]] = {
        label: defaultdict(list) for label, _ in WORD_LIST_FILES
    }

    for item in items:
        desc = item['desc']
        first_line = desc.splitlines()[0] if desc else ''
        desc_low = desc.lower()

        if not desc:
            length_errors.append({'key': item['key'], 'len': 0, 'reason': '商品描述为空'})
        elif len(desc) > max_len:
            length_errors.append({
                'key': item['key'],
                'len': len(desc),
                'reason': f'长度 {len(desc)} 超过上限 {max_len}',
            })

        if BAD_HEADLINE_PREFIX_RE.search(first_line):
            prefix_warnings.append({'key': item['key'], 'firstLine': first_line[:30]})

        for term in HIGH_RISK_TERMS:
            pos = find_word_pos(desc_low, term)
            if pos != -1:
                ctx = desc[max(0, pos - 10):min(len(desc), pos + len(term) + 10)].replace('\n', '↵')
                high_risk_hits[term].append({'key': item['key'], 'ctx': ctx})

        for label, words in word_lists.items():
            fp_set = KNOWN_FALSE_POSITIVE_WORDS.get(label, frozenset())
            for word in words:
                pos = find_word_pos(desc_low, word)
                if pos == -1:
                    continue
                ctx = desc[max(0, pos - 10):min(len(desc), pos + len(word) + 10)].replace('\n', '↵')
                bucket = dict_fp_hits[label] if word in fp_set else dict_real_hits[label]
                bucket[word].append({'key': item['key'], 'ctx': ctx})

    blocking_count = (
        len(length_errors)
        + sum(len(v) for v in high_risk_hits.values())
        + sum(len(entries) for group in dict_real_hits.values() for entries in group.values())
    )
    return {
        'totalChecked': len(items),
        'blockingCount': blocking_count,
        'lengthErrors': length_errors,
        'prefixWarnings': prefix_warnings,
        'highRiskHits': high_risk_hits,
        'dictRealHits': dict_real_hits,
        'dictFalsePositiveHits': dict_fp_hits,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='闲鱼商品模板长度与违禁/盗版/版权合规检查工具')
    parser.add_argument('input_json', nargs='?', help='标准导入文档 manifest.json 或模板导出 JSON 路径')
    parser.add_argument('--text', default='', help='直接检查单条商品文案文本')
    parser.add_argument('--max-len', type=int, default=990, help='最大允许正文字符数（默认 990）')
    parser.add_argument('--include-disabled', action='store_true', help='是否包含 status=disabled 的模板')
    parser.add_argument('--show-preview', type=int, default=5, help='展示前 N 条首段前 18 字预览（默认 5）')
    args = parser.parse_args()

    if args.text:
        items = [{'key': 'CLI_TEXT', 'name': '', 'desc': args.text.strip(), 'title': args.text.strip(), 'separate': False, 'status': 'active'}]
    elif args.input_json:
        items = load_templates_from_json(Path(args.input_json), include_disabled=args.include_disabled)
    else:
        parser.error('请提供 input_json 文件路径或 --text 参数')

    report = audit_items(items, max_len=args.max_len)

    print(f'已扫描模板数量: {report["totalChecked"]}（长度上限 <= {args.max_len}）')
    if args.show_preview > 0 and items:
        print('\n[首段前 18 字截断预览]')
        for item in items[:args.show_preview]:
            first = item['desc'].splitlines()[0] if item['desc'] else ''
            print(f'  {item["key"]:>6} | 前18字: {first[:18]} | 全长: {len(item["desc"])}')

    if report['lengthErrors']:
        print(f'\n[阻断] 长度/空内容异常 ({len(report["lengthErrors"])} 条):')
        for err in report['lengthErrors'][:10]:
            print(f'  - {err["key"]}: {err["reason"]}')

    if report['prefixWarnings']:
        print(f'\n[警告] 存在占字方括号前缀 ({len(report["prefixWarnings"])} 条):')
        for warn in report['prefixWarnings'][:10]:
            print(f'  - {warn["key"]}: {warn["firstLine"]}')

    if report['highRiskHits']:
        print(f'\n[阻断] 高危/盗版零容忍词命中 ({len(report["highRiskHits"])} 个词):')
        for term, entries in sorted(report['highRiskHits'].items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print(f'  - 「{term}」({len(entries)} 条) | 示例 {entries[0]["key"]}: ...{entries[0]["ctx"]}...')

    for label, group in report['dictRealHits'].items():
        if group:
            print(f'\n[阻断] 《{label}》实质命中 ({len(group)} 个词):')
            for word, entries in sorted(group.items(), key=lambda kv: (-len(kv[1]), kv[0])):
                print(f'  - 「{word}」({len(entries)} 条) | 示例 {entries[0]["key"]}: ...{entries[0]["ctx"]}...')

    fp_summary = [
        f'{label}:{len(group)}词'
        for label, group in report['dictFalsePositiveHits'].items()
        if group
    ]
    if fp_summary:
        print(f'\n[提示] 常见字面误报白名单命中（建议抽检语境）: {", ".join(fp_summary)}')

    if report['blockingCount'] == 0 and not report['prefixWarnings']:
        print('\nRESULT: PASS（0 阻断项，0 前缀告警）')
        return 0
    if report['blockingCount'] == 0:
        print('\nRESULT: PASS WITH WARNINGS（0 阻断项，存在首段前缀建议优化）')
        return 0
    print(f'\nRESULT: FAIL（共 {report["blockingCount"]} 处阻断项需清理）')
    return 1


if __name__ == '__main__':
    sys.exit(main())
