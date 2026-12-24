#!/usr/bin/env python3
"""Kiểm tra bank/*.json và dựng site/bank.json + INVENTORY.md.

Chạy:  python3 build.py
Chỉ cần thư mục bank/ (không cần slide hay tài liệu gốc).
"""
import collections, glob, json, os, re, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BANK = os.path.join(ROOT, 'bank')


def load(name):
    with open(os.path.join(BANK, name), encoding='utf-8') as f:
        return json.load(f)


def rubric_points(line):
    m = re.search(r'\((\d+)\s*điểm\)', line)
    return int(m.group(1)) if m else 0


def validate(questions, meta):
    errs = []
    chs = {c['n'] for c in meta['chapters']}
    ids = collections.Counter(q['id'] for q in questions)
    errs += [f'ID trùng: {i}' for i, n in ids.items() if n > 1]
    stems = collections.Counter((q.get('sc', '') + ' ' + q['q']).lower().strip() for q in questions)
    errs += [f'Câu trùng nội dung: {s[:70]}' for s, n in stems.items() if n > 1]
    for q in questions:
        i = q['id']
        e = lambda m: errs.append(f'{i}: {m}')
        if q['ch'] not in chs:
            e('chương không tồn tại')
        want = 'C' + str(q['ch']).replace('.', '') + '-'
        if not i.startswith(want):
            e(f'ID không khớp chương (cần {want}…)')
        for k in ('tp', 'q', 'k'):
            if not str(q.get(k, '')).strip():
                e(f'thiếu {k}')
        if q.get('d') not in (1, 2, 3):
            e('độ khó phải là 1–3')
        if q.get('cog') not in ('K', 'U', 'P', 'N'):
            e('mức nhận thức không hợp lệ')
        if q.get('src') not in ('lecturer', 'original'):
            e('nguồn không hợp lệ')
        if not q.get('pg'):
            e('thiếu trang slide')
        if q['ty'] == 'mcq':
            o = q.get('o', [])
            if len(o) != 4 or len(set(x.lower() for x in o)) != 4:
                e('cần đúng 4 phương án khác nhau')
            if q.get('a') not in range(4):
                e('đáp án ngoài phạm vi')
            if len(q.get('w', [])) != 4 or not all(q.get('w', [])):
                e('thiếu giải thích phương án')
            if not q.get('e'):
                e('thiếu giải thích')
        elif q['ty'] == 'essay':
            for k in ('kc', 'model', 'rubric', 'mist'):
                if not q.get(k):
                    e(f'tự luận thiếu {k}')
            if sum(map(rubric_points, q.get('rubric', []))) != 10:
                e('rubric phải cộng đủ 10 điểm')
            if q.get('kind') not in ('theory', 'scenario'):
                e('kind phải là theory/scenario')
            if q.get('kind') == 'scenario' and not q.get('sc'):
                e('câu tình huống thiếu scenario')
        else:
            e('loại câu không hợp lệ')
    lec = sorted(q['ln'] for q in questions if q['src'] == 'lecturer')
    if lec != list(range(1, 21)):
        errs.append(f'Câu giảng viên phải đủ 1–20, đang có: {lec}')
    for c in meta['chapters']:
        qs = [q for q in questions if q['ch'] == c['n']]
        mcq = sum(q['ty'] == 'mcq' for q in qs)
        ess = len(qs) - mcq
        if mcq < c['alloc'] * 2 or ess < 3:
            errs.append(f'Chapter {c["n"]}: không đủ câu ({mcq} MCQ, {ess} tự luận)')
    if sum(meta['mock']['alloc'].values()) != meta['mock']['mcq']:
        errs.append('Phân bổ đề thi thử không cộng đủ số câu')
    return errs


def inventory(bank):
    qs, chs = bank['questions'], bank['chapters']
    of = lambda n: [q for q in qs if q['ch'] == n]
    L = ['# Kiểm kê & bản đồ nội dung – OB Learning Hub', '',
         'File này do `build.py` sinh ra, không sửa tay.', '',
         '## Số câu theo chương', '',
         '| Chapter | Tên | MCQ | Tự luận | Easy | Medium | Hard | Giảng viên | Biên soạn mới | Có đối chiếu ngoài |',
         '|---|---|---|---|---|---|---|---|---|---|']
    tot = collections.Counter()
    for c in chs:
        x = of(c['n'])
        m = [q for q in x if q['ty'] == 'mcq']
        row = [len(m), len(x) - len(m)] + [sum(q['d'] == d for q in m) for d in (1, 2, 3)] + [
            sum(q['src'] == 'lecturer' for q in x), sum(q['src'] == 'original' for q in x), sum(bool(q.get('ref')) for q in x)]
        for i, v in enumerate(row):
            tot[i] += v
        L.append(f'| {c["n"]} | {c["name"]} | ' + ' | '.join(map(str, row)) + ' |')
    L.append('| **Tổng** | | ' + ' | '.join(str(tot[i]) for i in range(8)) + ' |')
    L += ['', '## Bản đồ nội dung', '']
    names = [('topics', 'Chủ đề chính'), ('definitions', 'Định nghĩa'), ('models', 'Lý thuyết / mô hình'),
             ('classifications', 'Phân loại'), ('comparisons', 'Cặp dễ nhầm'), ('exam', 'Trọng tâm có thể thi')]
    for c in chs:
        L += [f'### Chapter {c["n"]}. {c["full"]}', '']
        for k, t in names:
            L.append(f'- **{t}:** ' + '; '.join(c['map'][k]))
        L.append('- **Câu ôn của giảng viên:** ' + (', '.join(f'#{n}' for n in c['map']['lecturer']) or 'không có'))
        L.append('- **Cần làm rõ:** ' + ('; '.join(c['map']['clarify']) or 'không'))
        L.append('')
    L += ['## Ma trận bao phủ (chủ đề × độ khó, MCQ + tự luận)', '',
          '| Chapter | Chủ đề | Easy | Medium | Hard | Tổng |', '|---|---|---|---|---|---|']
    for c in chs:
        x = of(c['n'])
        for tp in dict.fromkeys(q['tp'] for q in x):
            y = [q for q in x if q['tp'] == tp]
            L.append(f'| {c["n"]} | {tp} | ' + ' | '.join(str(sum(q['d'] == d for q in y)) for d in (1, 2, 3)) + f' | {len(y)} |')
    L += ['', '## 20 câu ôn của giảng viên', '', '| # | Mã | Chapter | Câu hỏi | Đáp án |', '|---|---|---|---|---|']
    for q in sorted((q for q in qs if q['src'] == 'lecturer'), key=lambda q: q['ln']):
        L.append(f'| {q["ln"]} | {q["id"]} | {q["ch"]} | {q["q"]} | {q["o"][q["a"]]} |')
    L += ['', '## Câu cần xác nhận với giảng viên', '']
    for q in qs:
        if q['st'] == 'r':
            L.append(f'- **{q["id"]}**: {q.get("nt", "")}')
    s = bank['sources']
    L += ['', '## Nguồn đã tra cứu', '', f'- [{s["course_page"]["title"]}]({s["course_page"]["url"]})']
    L += [f'- [{r["title"]}]({r["url"]})' for r in bank['refs'].values()]
    L += [f'- {b}' for b in s['books']]
    L += [''] + [f'> {n}' for n in s['notes']] + ['']
    return '\n'.join(L)


THEORY_LISTS = ('items', 'kw', 'topics', 'memorize', 'links', 'head', 'check')


def load_theory(chapter_ns):
    """Đọc bank/theory/*.yaml (tài liệu lý thuyết), kiểm tra cấu trúc. Trả về (theory, lỗi)."""
    import yaml
    out, errs = {}, []
    def leaf_str(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in THEORY_LISTS and isinstance(v, list):
                    for i, it in enumerate(v):
                        if not isinstance(it, str) and not (isinstance(it, dict) and 't' in it):
                            errs.append(f'{path}.{k}[{i}] không phải chuỗi: {it!r}')
                leaf_str(v, f'{path}.{k}')
        elif isinstance(x, list):
            for i, v in enumerate(x):
                leaf_str(v, f'{path}[{i}]')
    for p in sorted(glob.glob(os.path.join(BANK, 'theory', '*.yaml'))):
        with open(p, encoding='utf-8') as f:
            d = yaml.safe_load(f)
        name = os.path.basename(p)
        n = d.get('n')
        if n not in chapter_ns:
            errs.append(f'{name}: chương {n} không có trên web')
            continue
        for k in ('title', 'map', 'sections', 'compare', 'scenarios', 'memorize', 'traps'):
            if not d.get(k):
                errs.append(f'{name}: thiếu phần {k}')
        leaf_str(d, name)
        tables = [t for t in d.get('compare', [])] + [s['diagram'] for s in d.get('sections', []) if (s.get('diagram') or {}).get('type') == 'table']
        for t in tables:
            for r in t.get('rows', []):
                if len(r) != len(t['head']) or not all(isinstance(c, str) for c in r):
                    errs.append(f'{name}: bảng "{t["title"]}" có dòng sai số cột: {r}')
        for s in d.get('sections', []):
            dg = s.get('diagram') or {}
            if dg.get('type') == 'matrix' and (len(dg['cells']) != len(dg['rows']) or any(len(r) != len(dg['cols']) for r in dg['cells'])):
                errs.append(f'{name}: ma trận "{dg["title"]}" sai kích thước')
            for c in s.get('cards', []):
                for k in ('term', 'def', 'vi', 'kw'):
                    if not c.get(k):
                        errs.append(f'{name}: thẻ "{c.get("term")}" thiếu {k}')
        for sc in d.get('scenarios', []):
            if not all(sc.get(k) for k in ('s', 'th', 'kw', 'why', 'not')):
                errs.append(f'{name}: tình huống thiếu trường: {sc.get("s", "")[:40]}')
        out[str(n)] = d
    missing = [n for n in chapter_ns if str(n) not in out]
    errs += [f'Chương {n} chưa có tài liệu lý thuyết' for n in missing]
    return out, errs


def main():
    meta, refs = load('meta.json'), load('refs.json')
    excluded = set(meta.get('excluded', []))
    meta['chapters'] = [c for c in meta['chapters'] if c['n'] not in excluded]
    questions = []
    order = [c['n'] for c in meta['chapters']]
    for p in sorted(glob.glob(os.path.join(BANK, 'ch*.json'))):
        with open(p, encoding='utf-8') as f:
            questions += [q for q in json.load(f) if q['ch'] not in excluded]
    questions.sort(key=lambda q: (order.index(q['ch']) if q['ch'] in order else 99, q['ty'] != 'mcq', q['id']))
    for q in questions:
        r = [k for k, topics in refs['byTopic'].items() if q['tp'] in topics]
        if r:
            q['ref'] = r
    errs = validate(questions, meta)
    theory, terrs = load_theory(order)
    errs += terrs
    errs += [f'Chủ đề trong refs.json không tồn tại: {t}' for ts in refs['byTopic'].values() for t in ts
             if not any(q['tp'] == t for q in questions) and not t.startswith('C1:')]
    if errs:
        print('\n'.join(errs))
        sys.exit(f'{len(errs)} lỗi – chưa dựng site/bank.json')
    bank = dict(course=meta['course'], mock=meta['mock'], chapters=meta['chapters'], questions=questions,
                theory=theory, refs=refs['refs'], sources=dict(course_page=refs['course_page'], books=refs['books'], notes=refs['notes']))
    os.makedirs(os.path.join(ROOT, 'site'), exist_ok=True)
    with open(os.path.join(ROOT, 'site', 'bank.json'), 'w', encoding='utf-8') as f:
        json.dump(bank, f, ensure_ascii=False, separators=(',', ':'))
    with open(os.path.join(ROOT, 'INVENTORY.md'), 'w', encoding='utf-8') as f:
        f.write(inventory(bank))
    mcq = sum(q['ty'] == 'mcq' for q in questions)
    print(f'OK: {len(questions)} câu ({mcq} MCQ, {len(questions) - mcq} tự luận), '
          f'{sum(q["src"] == "lecturer" for q in questions)} câu giảng viên, '
          f'{sum(bool(q.get("ref")) for q in questions)} câu có đối chiếu ngoài, '
          f'{sum(q["st"] == "r" for q in questions)} câu cần xác nhận')


if __name__ == '__main__':
    main()
