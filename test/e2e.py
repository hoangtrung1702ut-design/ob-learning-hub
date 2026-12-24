"""Kiểm thử tự động OB Learning Hub (Playwright + Chrome).

Chạy:  python3 test/e2e.py [đường_dẫn_thư_mục_site]
Phục vụ thư mục site/ ở cổng 8765. Supabase được giả lập hoàn toàn (không chạm dữ liệu thật).
Trình duyệt: đặt biến CHROME=/đường/dẫn/chrome nếu muốn dùng Chrome có sẵn, không thì dùng Chromium của Playwright.
"""
import collections, functools, http.server, json, os, re, socketserver, sys, threading
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'site')
PORT = 8765
BASE = f'http://127.0.0.1:{PORT}/'
BANK = json.load(open(os.path.join(SITE, 'bank.json'), encoding='utf-8'))
Q = BANK['questions']
QM = {q['id']: q for q in Q}
TOTAL = len(Q)
MOCK_ALLOC = {float(k): v for k, v in BANK['mock']['alloc'].items()}

# Supabase giả lập: "máy chủ" được giữ trong localStorage.__server để sống qua tải lại trang.
MOCK_SB = """
(function(){
  var SEED=%(remote)s, SIGNED=%(signed)s, FAIL=%(fail)s;
  if(localStorage.getItem('__server')===null) localStorage.setItem('__server', JSON.stringify(SEED));
  window.__tables=[]; window.__saved=[]; window.__authcb=null;
  var server=function(){return JSON.parse(localStorage.getItem('__server'))};
  window.supabase={createClient:function(){
    var b={select:function(){return b},eq:function(){return b},
      maybeSingle:async function(){var d=server();return {data:d?{data:d}:null,error:null}},
      upsert:async function(row){if(FAIL)return {error:{message:'503'}};window.__saved.push(JSON.parse(JSON.stringify(row)));localStorage.setItem('__server',JSON.stringify(row.data));return {error:null}}};
    return {auth:{getSession:async function(){return {data:{session:SIGNED?{user:{id:'u1',email:'sv@example.com'}}:null}}},
                  onAuthStateChange:function(cb){window.__authcb=cb},
                  signOut:async function(){window.__authcb&&window.__authcb('SIGNED_OUT',null);return {error:null}}},
            from:function(t){window.__tables.push(t);return b}};}};
})();
"""

results = []


def check(name, cond, detail=''):
    results.append((name, bool(cond), str(detail)))
    print(('  ✓ ' if cond else '  ✗ ') + name + (f' — {str(detail)[:400]}' if detail != '' and not cond else ''), flush=True)
    return cond


def serve():
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(('127.0.0.1', PORT), functools.partial(H, directory=SITE))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def new_page(browser, mode='guest', local=None, remote=None, signed=True, fail=False, viewport=(1280, 900), clock=False):
    """mode: guest (không cấu hình máy chủ) | sb (Supabase giả lập)."""
    ctx = browser.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, locale='vi-VN')
    page = ctx.new_page()
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.on('console', lambda m: page.errors.append(m.text) if m.type == 'error' and 'favicon' not in m.text else None)
    if mode == 'guest':
        page.route('**/config.js', lambda r: r.fulfill(content_type='application/javascript',
                                                       body='window.OB_CONFIG={supabaseUrl:"",supabaseAnonKey:""};'))
    else:
        js = MOCK_SB % dict(remote=json.dumps(remote), signed=json.dumps(signed), fail=json.dumps(fail))
        page.route('**/cdn.jsdelivr.net/**', lambda r: r.fulfill(content_type='application/javascript', body=js))
    if local is not None:
        page.add_init_script("if(!sessionStorage.getItem('seeded')){localStorage.setItem('ob.v1',%s);sessionStorage.setItem('seeded','1')}"
                             % json.dumps(json.dumps(local)))
    if clock:
        page.clock.install()
    return ctx, page


def ready(page, frag=''):
    page.goto(BASE + frag)
    page.wait_for_function("document.querySelector('#app .loading')===null")


def S(page):
    return page.evaluate("JSON.parse(localStorage.getItem('ob.v1')||'null')")


def cur(page):
    s = S(page)['resume']
    return s['ids'][s['i']]


def head(page):
    return page.locator('.qhead b').inner_text()


def text(page, sel='#app'):
    return page.locator(sel).first.inner_text()


def raw(page, sel):
    """textContent nguyên bản (không phụ thuộc CSS)."""
    return page.locator(sel).first.evaluate('e=>e.textContent')


def no_err_view(page):
    return page.locator('text=Đã xảy ra lỗi khi hiển thị trang').count() == 0


def start_chapter(page, ch, mode='seq', count=None, shuffle=None, **filters):
    ready(page, f'#chapter-{ch}')
    page.click(f'label.opt:has(input[value={mode}])')
    if count:
        page.fill('#cnt', str(count))
    if shuffle is not None:
        page.set_checked('#shufc', shuffle)
    for k, v in filters.items():
        if k == 'test':
            page.set_checked('#testm', v)
        else:
            page.select_option('#' + k, str(v))
    page.click('#chf button.btn.pri')
    page.wait_for_selector('.qtext, .dlg')  # trang đổi bất đồng bộ qua hashchange


def click_option(page, qid, correct=True):
    q = QM[qid]
    target = q['a'] if correct else (q['a'] + 1) % 4
    page.click(f'button.op[data-o="{target}"]')


def answer(page, qid, correct=True, note='Câu trả lời thử nghiệm'):
    """Trả lời câu đang mở ở chế độ luyện (trắc nghiệm hoặc tự luận)."""
    q = QM[qid]
    if q['ty'] == 'essay':
        page.fill('#note', note)
        page.click('#showModel')
        if correct:
            for i in range(len(q['rubric'])):
                page.check(f'input[data-rub="{i}"]')
        page.click(f'[data-saveself="{qid}"]')
    else:
        click_option(page, qid, correct)


def redo(page, qid):
    page.locator(f'details:has([data-redo="{qid}"]) summary').click()
    page.click(f'[data-redo="{qid}"]')
    if page.locator('.dlg').count():
        page.click('.dlg [data-yes]')
    page.wait_for_selector('.qtext')


def session_of(ids, **kw):
    s = dict(mode='practice', label='Phiên thử', ids=ids, i=0, ans={}, done={}, self={}, notes={}, rub={}, order={},
             start=1797850000000, exam=None, time=0, submitted=False, back='#chapters')
    s.update(kw)
    return s


def state(**kw):
    s = dict(v=1, q={}, hist=[], days={}, resume=None, rt=0, prefs=dict(hideExp=False, shuffle=False), mocks=[])
    s.update(kw)
    return s


def rec(ok, t, wrong=False):
    d = dict(n=1, c=1 if ok else 0, last=1 if ok else 0, t=t)
    if wrong:
        d.update(wr=True, m=False, sk=0)
    return d


# ---------------------------------------------------------------- các nhóm kiểm thử
def t1_resume_essay(b):
    print('Nhóm 1 – Tiếp tục phiên đã lưu khi câu hiện tại là câu tự luận (không có phương án)')
    essay = 'C2-S2'
    st = state(resume=session_of(['C2-01', 'C2-02', essay, 'C2-03'], i=2, done={'C2-01': True, 'C2-02': True},
                                 ans={'C2-01': 0, 'C2-02': 1}, label='Chapter 2 – Ngẫu nhiên', back='#chapter-2'), rt=5)
    for label, mode in (('khách', 'guest'), ('tài khoản', 'sb')):
        ctx, page = new_page(b, mode, local=st if mode == 'guest' else None, remote=st)
        ready(page)
        if mode == 'sb':
            page.wait_for_function("document.querySelector('#who').textContent.includes('sv@example.com')")
        btn = page.locator('button#resume')
        check(f'[{label}] “Tiếp tục” là một <button> thật, ghi đúng câu 3/4', btn.count() == 1 and '(câu 3/4)' in btn.inner_text())
        btn.click()
        page.wait_for_selector('.qtext', timeout=3000)
        check(f'[{label}] Mở đúng câu tự luận 3/4, có ô nhập, không treo',
              head(page) == 'Câu 3/4' and page.locator('#note').count() == 1 and raw(page, '.qtext') == QM[essay]['q'] and no_err_view(page))
        check(f'[{label}] Scenario của câu tự luận hiển thị đầy đủ', raw(page, '.scen') == 'Scenario' + QM[essay]['sc'])
        # bấm Tiếp tục khi hash đã là #quiz
        ready(page, '#home'); page.click('#resume'); page.click('nav.main a[href="#home"]'); page.click('#resume')
        check(f'[{label}] Bấm Tiếp tục nhiều lần vẫn đúng câu', head(page) == 'Câu 3/4')
        answer(page, essay, True)
        check(f'[{label}] Xem đáp án mẫu, chấm theo rubric và lưu được 10/10',
              page.locator('.model').count() == 1 and 'Tự chấm: 10/10' in text(page) and S(page)['q'][essay]['c'] == 1)
        check(f'[{label}] Không có lỗi console', not page.errors, '; '.join(page.errors))
        ctx.close()

    print('  … phiên lưu bị hỏng')
    broken = state(resume=dict(ids=['XX1', 'C2-S2', 'C2-01'], i=1, order={'C2-01': [0, 0, 9, 1], 'C2-S2': [1, 0]}, ans={'C2-01': 9}))
    ctx, page = new_page(b, local=broken)
    ready(page); page.click('#resume'); page.wait_for_selector('.qtext')
    check('Bỏ ID lạ, bổ sung trường thiếu, loại thứ tự/đáp án sai, mở đúng C2-S2', head(page) == 'Câu 1/2' and raw(page, '.qtext') == QM['C2-S2']['q'])
    page.click('#next')
    check('Câu trắc nghiệm kế tiếp đủ 4 phương án, chưa chọn sẵn', page.locator('button.op').count() == 4 and page.locator('.fb').count() == 0)
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()
    ctx, page = new_page(b, local=state(resume=session_of(['XX1', 'XX2'])))
    ready(page)
    page.wait_for_function("location.hash==='#chapters'")
    check('Phiên toàn ID không còn tồn tại: thông báo và chuyển tới danh sách chương',
          page.locator('.toast:has-text("không còn hợp lệ")').count() >= 1 and page.locator('#resume').count() == 0)
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()


def t2_refresh(b):
    print('Nhóm 2 – Tải lại trang giữa chừng')
    ctx, page = new_page(b)
    start_chapter(page, 3, count=6, shuffle=True)
    ids = S(page)['resume']['ids']
    answer(page, ids[0], True); page.click('#next'); answer(page, ids[1], False); page.click('#next')
    click_option(page, ids[2], True)
    before = [t for t in page.locator('button.op').all_inner_texts()]
    page.reload(); page.wait_for_selector('.qtext')
    check('Luyện tập: sau khi tải lại vẫn ở câu 3/6, giữ đáp án và thứ tự phương án đã đảo',
          head(page) == 'Câu 3/6' and page.locator('.fb.ok').count() == 1 and page.locator('button.op').all_inner_texts() == before, head(page))
    check('Bảng câu giữ đúng 2 đúng, 1 sai', page.locator('.pal button.ok').count() == 2 and page.locator('.pal button.bad').count() == 1)
    ready(page, '#home')
    check('Trang chủ sau khi tải lại ghi “câu 3/6”', '(câu 3/6)' in text(page, '#resume'))
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()

    ctx, page = new_page(b, clock=True)
    start_chapter(page, 4, count=5, test=True, tyf='')
    ids = S(page)['resume']['ids']
    page.click('button.op >> nth=1'); page.click('#next'); page.click('button.op >> nth=2'); page.click('#next')
    page.click('#flag')
    page.reload(); page.wait_for_selector('.qtext')
    st = S(page)['resume']
    check('Chế độ kiểm tra: tải lại giữ câu 3/5, 2 đáp án, cờ đánh dấu, chưa lộ đáp án',
          head(page) == 'Câu 3/5' and len(st['ans']) == 2 and S(page)['q'][ids[2]]['f'] and page.locator('.fb, .exp').count() == 0)
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()

    ctx, page = new_page(b)
    ready(page, '#mock'); page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext')
    page.click('.pal button[data-go="40"]')
    page.fill('#note', 'Bản nháp tự luận gõ xong là tải lại ngay')
    page.reload(); page.wait_for_selector('#note')
    check('Đề thi: nội dung tự luận vừa gõ không mất khi tải lại ngay', page.input_value('#note') == 'Bản nháp tự luận gõ xong là tải lại ngay' and head(page) == 'Câu 41/42')
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()


def t3_switch(b):
    print('Nhóm 3 – Đổi chương khi đang làm dở: chỉ hỏi khi cần')
    ctx, page = new_page(b)
    start_chapter(page, 3, count=5)
    start_chapter(page, 2, count=5)
    check('Chưa làm câu nào: chuyển chương không hỏi', page.locator('.dlg').count() == 0 and page.locator('.qtext').count() == 1 and S(page)['resume']['ids'][0].startswith('C2-'))
    ids = S(page)['resume']['ids']
    answer(page, ids[0], True); page.click('#next'); answer(page, ids[1], False)
    start_chapter(page, 3, count=5)
    check('Đã làm 2/5 câu: hỏi xác nhận trước khi thay lượt', page.locator('.dlg').count() == 1 and 'lượt làm dở' in text(page, '.dlg'))
    page.keyboard.press('a'); page.keyboard.press('ArrowRight')
    check('Hộp thoại mở: phím tắt không tác động phía sau', page.locator('.dlg').count() == 1)
    page.click('.dlg [data-resume]'); page.wait_for_selector('.qtext')
    check('“Tiếp tục lượt cũ”: về đúng Chapter 2, câu 2/5', head(page) == 'Câu 2/5' and S(page)['resume']['ids'] == ids)
    start_chapter(page, 3, count=5)
    page.click('.dlg [data-yes]'); page.wait_for_selector('.qtext')
    st = S(page)
    check('“Bắt đầu lượt mới”: vào Chapter 3; kết quả Chapter 2 vẫn còn',
          st['resume']['ids'][0].startswith('C3-') and st['q'][ids[0]]['c'] == 1 and st['q'][ids[1]]['wr'] is True)
    ids = st['resume']['ids']
    for k in range(4):
        answer(page, ids[k], True)
        page.click('#next')
    start_chapter(page, 4, count=5)
    check('Gần xong (4/5): chuyển chương không hỏi', page.locator('.dlg').count() == 0 and S(page)['resume']['ids'][0].startswith('C4-'))
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()
    ctx, page = new_page(b)
    ready(page, '#mock'); page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext'); page.click('button.op >> nth=0')
    start_chapter(page, 3, count=5)
    check('Bài thi chưa nộp đã chọn đáp án: luôn hỏi xác nhận', page.locator('.dlg').count() == 1 and 'Bài thi chưa nộp' in text(page, '.dlg'))
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()


def t4_mistakes(b):
    print('Nhóm 4 – Sổ tay câu sai; scenario hiện đầy đủ')
    qid = 'C3-31'
    q = QM[qid]
    ctx, page = new_page(b)
    start_chapter(page, 3, mode='all', shuffle=False)
    ids = S(page)['resume']['ids']
    page.click(f'.pal button[data-go="{ids.index(qid)}"]')
    click_option(page, qid, False)
    check('Trả lời sai: phản hồi đỏ, giải thích đủ 4 phương án', page.locator('.fb.bad').count() == 1 and page.locator('.why li').count() == 4)
    ready(page, '#mistakes')
    card = page.locator('details.card')
    check('Câu sai vào sổ tay, scenario và câu hỏi đầy đủ ngay khi chưa mở',
          card.count() == 1 and raw(page, 'details.card .scen') == 'Scenario' + q['sc'] and q['q'] in card.inner_text())
    clipped = page.locator('details.card .scen').evaluate('e=>e.scrollHeight>e.clientHeight+1||e.scrollWidth>e.clientWidth+1')
    check('Khối scenario không bị cắt bởi CSS', not clipped)
    redo(page, qid); click_option(page, qid, False); ready(page, '#mistakes')
    check('Sai lần 2: vẫn 1 mục, “Sai 2/2 lần”', page.locator('details.card').count() == 1 and 'Sai 2/2 lần' in text(page, 'details.card'))
    redo(page, qid); click_option(page, qid, True); ready(page, '#mistakes')
    check('Đúng lần 1: còn trong sổ tay, “đúng liên tiếp 1/2”', 'đúng liên tiếp 1/2' in text(page, 'details.card'))
    redo(page, qid); click_option(page, qid, True); ready(page, '#mistakes')
    check('Đúng 2 lần liên tiếp: rời sổ tay, tính “đã nắm vững”', page.locator('details.card').count() == 0 and 'Đã nắm vững: 1 câu' in text(page))
    # tự luận chấm chưa đạt cũng vào sổ tay
    ready(page, '#search'); page.fill('#st', 'C2-S2'); page.click('#sf button.btn.pri')
    page.click('[data-redo="C2-S2"]')
    if page.locator('.dlg').count():
        page.click('.dlg [data-yes]')
    answer(page, 'C2-S2', False)
    ready(page, '#mistakes')
    check('Tự luận tự chấm chưa đạt nằm trong sổ tay, có scenario đầy đủ',
          page.locator('details.card').count() == 1 and raw(page, 'details.card .scen') == 'Scenario' + QM['C2-S2']['sc'])
    page.locator('details.card summary').click(); page.click('[data-master="C2-S2"]')
    check('“Đã nắm vững” đưa câu ra khỏi sổ tay', page.locator('details.card').count() == 0)
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()


def mock_ids(page):
    return S(page)['resume']['ids']


def check_mock(page, ids, label):
    mc = [i for i in ids if QM[i]['ty'] == 'mcq']
    es = [i for i in ids if QM[i]['ty'] == 'essay']
    per = collections.Counter(float(QM[i]['ch']) for i in mc)
    check(f'[{label}] 40 trắc nghiệm + 2 tự luận, không trùng, tự luận ở cuối',
          len(mc) == 40 and len(es) == 2 and len(set(ids)) == 42 and ids[-2:] == es, f'{len(mc)}+{len(es)}')
    check(f'[{label}] 1 câu lý thuyết/so sánh + 1 câu tình huống', sorted(QM[i]['kind'] for i in es) == ['scenario', 'theory'])
    check(f'[{label}] Số câu mỗi chương đúng phân bổ', dict(per) == MOCK_ALLOC, dict(per))
    d = collections.Counter(QM[i]['d'] for i in mc)
    check(f'[{label}] Trộn đủ Easy/Medium/Hard', d[1] >= 6 and d[2] >= 12 and d[3] >= 6, dict(d))


def t5_mock(b):
    print('Nhóm 5 – Đề thi thử: tỷ lệ câu, giấu đáp án, hết giờ tự nộp, xem lại')
    ctx, page = new_page(b, clock=True)
    ready(page, '#mock'); page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext')
    ids = mock_ids(page)
    check_mock(page, ids, 'đề 1')
    check('Không hiện tên chương/chủ đề/độ khó khi đang thi', 'Chapter' not in text(page, '.qwrap > .card') and page.locator('.qhead .chip').count() == 0)
    order = S(page)['resume']['order']
    check('Phương án được đảo ngẫu nhiên', sum(v != [0, 1, 2, 3] for v in order.values()) > 20)
    check('Đồng hồ bắt đầu ở 70 phút', page.locator('#timer').inner_text() in ('1:10:00', '1:09:59', '1:09:58'), page.locator('#timer').inner_text())
    for k in range(3):
        qid = mock_ids(page)[k]
        click_option(page, qid, k < 2); page.click('#next')
    check('Không hiện đáp án/giải thích trước khi nộp', page.locator('.fb, .exp, .model, .why').count() == 0)
    page.click('.pal button[data-go="40"]')
    page.fill('#note', 'Social loafing là khi cá nhân giảm nỗ lực trong nhóm.')
    page.clock.run_for(60_000)
    left = sum(int(x) * 60 ** i for i, x in enumerate(reversed(page.locator('#timer').inner_text().split(':'))))
    check('Đồng hồ đếm ngược chạy (sau 60 giây còn khoảng 69 phút)', 4130 <= left <= 4141, left)
    page.clock.run_for(70 * 60_000)
    page.wait_for_selector('text=Kết quả:', timeout=5000)
    st = S(page)
    check('Hết giờ: tự nộp, ghi nhận đề vào lịch sử, xóa phiên dở', st['resume'] is None and len(st['mocks']) == 1 and st['mocks'][0]['n'] == 40 and st['mocks'][0]['dur'] == 70 * 60)
    res = text(page)
    c = st['mocks'][0]['c']
    check('Điểm và số câu đúng/sai/bỏ trống khớp nhau', f'{c}/40' in res and f'{round(c * 10 / 40, 1):g}/10' in res, res[:200])
    check(f'Có phân tích theo từng chương ({len(BANK["chapters"])} dòng)', page.locator('#bych tbody tr').count() == len(BANK['chapters']))
    check('Câu tự luận hiện đáp án mẫu, rubric và bài làm của sinh viên',
          page.locator('.essay-res').count() == 2 and page.locator('.essay-res .model').count() == 2 and 'Social loafing là khi cá nhân' in res)
    e1 = ids[40]
    for i in range(len(QM[e1]['rubric'])):
        page.check(f'input[data-q="{e1}"][data-rub="{i}"]')
    page.click(f'[data-saveself="{e1}"]')
    st = S(page)
    check('Tự chấm tự luận sau khi nộp được lưu vào đề (10/10)', st['mocks'][0]['es'].get(e1) == 10 and st['q'][e1]['c'] == 1)
    page.click('#review'); page.wait_for_selector('.qtext')
    check('Xem lại: hiện đáp án + giải thích, phương án bị khóa, hiện chương',
          page.locator('.fb').count() == 1 and page.locator('.exp .why li').count() == 4 and page.locator('button.op[disabled]').count() == 4 and 'Chapter' in text(page, '.qwrap'))
    before = S(page)['q']
    page.keyboard.press('b')
    check('Sau khi nộp không đổi được đáp án', S(page)['q'] == before)
    ready(page, '#mock')
    check('Trang Thi thử lưu điểm đề #1', f'{c}/40' in text(page) and '#1' in text(page))
    # đề 2 và 3 không lặp đề gần nhất
    page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext'); ids2 = mock_ids(page)
    check_mock(page, ids2, 'đề 2')
    check('Đề 2 không trùng câu nào với đề 1', not set(ids) & set(ids2), set(ids) & set(ids2))
    page.click('#submit2'); page.click('.dlg [data-yes]'); page.wait_for_selector('text=Kết quả:')
    ready(page, '#mock'); page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext'); ids3 = mock_ids(page)
    check('Đề 3 không trùng câu nào với đề 1 và 2', not (set(ids) | set(ids2)) & set(ids3), (set(ids) | set(ids2)) & set(ids3))
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()

    ctx, page = new_page(b)
    ready(page, '#mock')
    for v in ['2', '3', '4']:
        page.uncheck(f'input[name=mch][value="{v}"]')
    page.click('#mkf button.btn.pri'); page.wait_for_selector('.qtext')
    ids = mock_ids(page)
    check('Bỏ Chapter 2–4: vẫn đủ 40 + 2, không có câu từ chương bị bỏ',
          sum(QM[i]['ty'] == 'mcq' for i in ids) == 40 and len(ids) == 42 and all(float(QM[i]['ch']) >= 5 for i in ids))
    page.click('#submit2')
    check('Nộp sớm có hộp xác nhận ghi số câu chưa trả lời', '42' in text(page, '.dlg'))
    page.click('.dlg [data-yes]'); page.wait_for_selector('text=Kết quả:')
    check('Nộp bài trống: 0/40, không lỗi', '0/40' in text(page) and S(page)['mocks'][0]['c'] == 0 and not page.errors, '; '.join(page.errors))
    ctx.close()


def t6_long_case(b):
    print('Nhóm 6 – Câu tình huống dài: đầy đủ, tách khỏi câu hỏi và phương án (máy tính và điện thoại 390px)')
    cases = sorted((q for q in Q if q.get('sc')), key=lambda q: -len(q['sc'] + q['q']))[:8]
    for vw, vh in ((1280, 900), (390, 844)):
        ctx, page = new_page(b, viewport=(vw, vh), local=state(resume=session_of([q['id'] for q in cases])))
        ready(page); page.click('#resume'); page.wait_for_selector('.qtext')
        bad = []
        for k, q in enumerate(cases):
            ok = raw(page, '.scen') == 'Scenario' + q['sc'] and raw(page, '.qtext') == q['q']
            ok &= page.evaluate("""()=>{const s=document.querySelector('.scen'),t=document.querySelector('.qtext'),o=document.querySelector('.opts,#note');
              const a=s.getBoundingClientRect(),b=t.getBoundingClientRect(),c=o.getBoundingClientRect();
              return a.bottom<=b.top+1 && b.bottom<=c.top+1 && s.scrollHeight<=s.clientHeight+1 && s.scrollWidth<=s.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth}""")
            if not ok:
                bad.append(q['id'])
            if k == 0:
                page.screenshot(path=os.path.join(HERE, f'shot_case_{vw}.png'), full_page=True)
            if k < len(cases) - 1:
                page.click('#next')
        check(f'[{vw}px] 8 câu tình huống dài nhất hiển thị trọn vẹn, thứ tự Scenario → câu hỏi → phương án, không tràn ngang', not bad, bad)
        start_chapter(page, 4, count=3)
        if page.locator('.dlg').count():
            page.click('.dlg [data-yes]'); page.wait_for_selector('.qtext')
        check(f'[{vw}px] Bắt đầu lượt từ cuối trang chương: câu hỏi hiện từ đầu trang', page.evaluate('scrollY') == 0, page.evaluate('scrollY'))
        for frag in ('', '#chapters', '#chapter-6.2', '#mock', '#mistakes', '#stats', '#search', '#about', '#account', '#learn-5'):
            ready(page, frag)
            w = page.evaluate('document.documentElement.scrollWidth')
            if w > vw or not no_err_view(page):
                bad.append((frag, w))
        check(f'[{vw}px] Mọi trang hiển thị được, không tràn ngang', not bad, bad)
        check(f'[{vw}px] Không có lỗi console', not page.errors, '; '.join(page.errors))
        ctx.close()


def t7_sync(b):
    print('Nhóm 7 – Đồng bộ trình duyệt ↔ máy chủ, không mất dữ liệu')
    mk = lambda t, c: dict(t=t, c=c, n=40, score=c / 4, dur=100, byCh={}, ids=[], es={})
    local = state(q={'C3-01': rec(True, 1000), 'C3-02': rec(False, 5000, True)}, days={'2026-12-20': dict(n=2, c=1)},
                  resume=session_of(['C3-01', 'C3-02', 'C3-03'], i=2, label='Máy này (mới hơn)'), rt=9000, mocks=[mk(100, 20)])
    remote = state(q={'C2-01': rec(True, 2000), 'C3-02': rec(True, 1000)}, hist=[dict(t=50, label='x', mode='practice', n=1, c=1, dur=3)],
                   resume=session_of(['C2-01', 'C2-02'], i=1, label='Máy chủ (cũ hơn)'), rt=4000, mocks=[mk(200, 30)])
    ctx, page = new_page(b, 'sb', local=local, remote=remote)
    ready(page)
    page.wait_for_function("window.__saved && window.__saved.length>0")
    row = page.evaluate('window.__saved[window.__saved.length-1]')
    d = row['data']
    check('Chỉ dùng bảng progress_ob', set(page.evaluate('window.__tables')) == {'progress_ob'} and row['user_id'] == 'u1', page.evaluate('window.__tables'))
    check('Gộp đủ câu của cả hai phía; câu trùng lấy lần làm mới hơn',
          set(d['q']) == {'C3-01', 'C3-02', 'C2-01'} and d['q']['C3-02']['t'] == 5000 and d['q']['C3-02']['wr'] is True)
    check('Lịch sử, ngày học, đề thi thử của cả hai phía đều còn', len(d['hist']) == 1 and '2026-12-20' in d['days'] and [m['t'] for m in d['mocks']] == [100, 200])
    check('Chọn phiên đang làm có thời điểm cập nhật mới hơn (máy này)', d['resume']['label'] == 'Máy này (mới hơn)' and 'Máy này' in text(page, '#resume'))
    page.click('#resume'); page.wait_for_selector('.qtext'); answer(page, 'C3-03', True)
    page.wait_for_function("(window.__saved.at(-1).data.q['C3-03']||{}).n===1", timeout=5000)
    check('Câu vừa làm được đẩy lên máy chủ', True)
    ready(page, '#stats')
    check('Sau khi tải lại, số liệu vẫn đủ 4 câu', f'4/{TOTAL}' in text(page))
    # thiết bị thứ hai, trình duyệt trống
    server = page.evaluate("JSON.parse(localStorage.getItem('__server'))")
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx2, p2 = new_page(b, 'sb', remote=server)
    ready(p2, '#stats'); p2.wait_for_function("document.querySelector('#who').textContent.includes('sv@')")
    p2.wait_for_function(f"document.querySelector('#app').innerText.includes('4/{TOTAL}')", timeout=5000)
    check('Thiết bị mới đăng nhập thấy đúng tiến độ (4 câu)', True)
    p2.click('nav.main a[href="#home"]') ; p2.goto(BASE + '#account'); p2.wait_for_selector('#sbOut'); p2.click('#sbOut')
    p2.wait_for_selector('#sbf')
    check('Đăng xuất: dữ liệu tài khoản được xóa khỏi máy, máy chủ vẫn giữ',
          S(p2)['q'] == {} and len(p2.evaluate("JSON.parse(localStorage.getItem('__server')).q")) == 4)
    check('Không có lỗi console (thiết bị 2)', not p2.errors, '; '.join(p2.errors))
    ctx.close(); ctx2.close()

    ctx, page = new_page(b, 'sb', local=local, signed=False)
    ready(page)
    page.wait_for_function("document.querySelector('#who').textContent.includes('Đăng nhập')")
    page.evaluate("window.__authcb('SIGNED_OUT',null)")
    check('Khách chưa đăng nhập: sự kiện SIGNED_OUT không xóa dữ liệu, không ghi lên máy chủ',
          len(S(page)['q']) == 2 and page.evaluate('window.__saved.length') == 0)
    ctx.close()

    ctx, page = new_page(b, 'sb', local=local, remote=remote, fail=True)
    ready(page)
    page.wait_for_function("document.querySelector('#who').textContent.includes('sv@')")
    check('Máy chủ lỗi khi ghi: dữ liệu gộp vẫn còn trên máy', len(S(page)['q']) == 3 and page.locator('#resume').count() == 1)
    ctx.close()

    ctx, page = new_page(b, 'sb', local=local)
    page.unroute('**/cdn.jsdelivr.net/**'); page.route('**/cdn.jsdelivr.net/**', lambda r: r.abort())
    ready(page)
    page.wait_for_function("document.querySelector('#who').textContent.includes('chưa kết nối')")
    page.click('#resume'); page.wait_for_selector('.qtext')
    check('Không kết nối được máy chủ: vẫn học tiếp ở chế độ khách', head(page) == 'Câu 3/3' and len(S(page)['q']) == 2)
    ctx.close()

    ctx, page = new_page(b)
    ready(page)
    page.evaluate("localStorage.setItem('pldc.v1','KHONG-DUNG-CHAM')")
    start_chapter(page, 3, count=2); answer(page, S(page)['resume']['ids'][0], True)
    check('Chỉ ghi khóa ob.v1, không đụng khóa của web khác', page.evaluate("localStorage.getItem('pldc.v1')") == 'KHONG-DUNG-CHAM'
          and sorted(page.evaluate('Object.keys(localStorage)')) == ['ob.v1', 'pldc.v1'])
    ctx.close()


def t8_full(b):
    print(f'Nhóm 8 – Chạy toàn bộ {TOTAL} câu trong một lượt, so khớp nội dung với ngân hàng')
    ctx, page = new_page(b)
    ready(page, '#search')
    page.click('#sf button.btn.pri'); page.click('#practiceFound'); page.wait_for_selector('.qtext')
    ids = S(page)['resume']['ids']
    order = S(page)['resume']['order']
    check('Lượt chứa đủ mọi câu, không trùng', len(ids) == TOTAL and set(ids) == set(QM))
    bad = []
    wrong = set()
    for k, qid in enumerate(ids):
        q = QM[qid]
        if not no_err_view(page) or page.locator('.qtext').count() != 1:
            bad.append((qid, 'không hiển thị')); break
        if raw(page, '.qtext') != q['q'] or (raw(page, '.scen') if q.get('sc') else None) != ('Scenario' + q['sc'] if q.get('sc') else None):
            bad.append((qid, 'sai nội dung'))
        ok = k % 7 != 0
        if q['ty'] == 'mcq':
            shown = page.locator('button.op span:last-child').all_text_contents()
            perm = order.get(qid, [0, 1, 2, 3])
            if shown != [q['o'][i] for i in perm]:
                bad.append((qid, 'sai phương án'))
            if k % 2:
                page.keyboard.press('abcd'[perm.index(q['a'] if ok else (q['a'] + 1) % 4)])
            else:
                click_option(page, qid, ok)
            letter = 'ABCD'[perm.index(q['a'])]
            if f'Đáp án đúng là {letter}. {q["o"][q["a"]]}' not in raw(page, '.fb') or page.locator('.exp .why li').count() != 4:
                bad.append((qid, 'phản hồi/giải thích sai'))
            if page.locator('.fb.ok').count() != int(ok):
                bad.append((qid, 'chấm sai'))
        else:
            answer(page, qid, ok)
            if page.locator('.exp .model').count() != 1:
                bad.append((qid, 'thiếu đáp án mẫu'))
        if not ok:
            wrong.add(qid)
        if k < len(ids) - 1:
            page.click('#next')
    check(f'Cả {TOTAL} câu hiển thị đúng nội dung, chấm đúng và có giải thích', not bad, bad[:8])
    page.click('#finish'); page.wait_for_selector('text=Kết quả:')
    st = S(page)
    check('Kết quả lượt khớp số câu đúng', f'{TOTAL - len(wrong)}/{TOTAL}' in text(page) and st['resume'] is None, text(page)[:120])
    check('Dữ liệu ghi đủ mọi câu', len([1 for v in st['q'].values() if v.get('n') == 1]) == TOTAL)
    ready(page, '#home'); home = text(page, '.hero')
    ready(page, '#stats'); stats = text(page)
    ready(page, '#mistakes'); n_wrong = page.locator('details.card').count()
    acc = int((TOTAL - len(wrong)) * 100 / TOTAL + 0.5)
    check('Trang chủ, Thống kê, Sổ tay cùng một số liệu',
          f'{TOTAL}/{TOTAL}' in home and f'{len(wrong)} câu trong sổ tay' in home and f'{TOTAL}/{TOTAL}' in stats
          and f'{acc}%' in stats and n_wrong == len(wrong), (home[-120:], n_wrong, len(wrong), acc))

    # lọc theo chủ đề / độ khó / nguồn
    start_chapter(page, 5, mode='all', dif=3, tyf='mcq')
    got = S(page)['resume']['ids']
    check('Lọc Hard + trắc nghiệm ở Chapter 5 đúng tập câu', set(got) == {q['id'] for q in Q if q['ch'] == 5 and q['d'] == 3 and q['ty'] == 'mcq'})
    start_chapter(page, 7, mode='all', srcf='lecturer')
    if page.locator('.dlg').count():
        page.click('.dlg [data-yes]')
    check('Lọc “câu của giảng viên” ở Chapter 7 đúng', S(page)['resume']['ids'] == ['C7-01'])
    ready(page, '#about')
    check('Trang Kiểm kê: đủ 20 câu giảng viên', page.locator('table.stack').nth(1).locator('tbody tr').count() == 20)
    ready(page, '#learn-6.1')
    check('Trang kiến thức chương 6.1 hiển thị', 'Leadership' in text(page) and page.locator('[data-topic]').count() >= 3)
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()

    ctx, page = new_page(b)
    page.route('**/bank.json', lambda r: r.fulfill(status=503, body='x'))
    page.goto(BASE); page.wait_for_selector('text=Không tải được ngân hàng câu hỏi')
    check('Lỗi tải ngân hàng câu hỏi: có thông báo và nút Thử lại', page.locator('text=Thử lại').count() == 1)
    ctx.close()



def t9_theory(b):
    print('Nhóm 9 – Theory Review: đủ chương 2–7, đánh dấu đã học, chuyển thẳng sang quiz; bỏ Chapter 1')
    chs = [c['n'] for c in BANK['chapters']]
    check('Ngân hàng trên web không còn Chapter 0–1 (chương: %s)' % chs,
          1 not in chs and 0 not in chs and not any(q['ch'] in (0, 1) for q in Q))
    check('Mỗi chương trên web đều có tài liệu lý thuyết', set(BANK['theory']) == {str(c) for c in chs}, sorted(BANK['theory']))
    ctx, page = new_page(b)
    ready(page, '#chapters')
    check('Trang Quiz theo chương không còn Chapter 1', 'Chapter 1.' not in text(page) and 'Introduction to OB' not in text(page))
    ready(page, '#mock')
    check('Thi thử không có ô chọn Chapter 1', page.locator('input[name=mch][value="1"]').count() == 0 and page.locator('input[name=mch]').count() == len(chs))
    ready(page, '#theory')
    check('Danh sách Theory Review có %d chương' % len(chs), page.locator('.feat').count() == len(chs))
    ok_all, info = True, []
    for c in chs:
        key = str(c)
        t = BANK['theory'][key]
        ready(page, '#theory-' + key)
        n_cards = page.locator('.tc').count()
        n_exp = sum(len(s.get('cards', [])) for s in t['sections'])
        n_sc = page.locator('.sc').count()
        good = (n_cards == n_exp and n_sc == len(t['scenarios']) and page.locator('.mem li').count() == len(t['memorize'])
                and page.locator('.traps li').count() == len(t['traps']) and page.locator('.mm-n').count() == len(t['map']['branches'])
                and page.locator('table.cmp').count() >= len(t['compare']))
        ok_all &= good
        info.append(f'{key}:{n_cards}/{n_exp} thẻ,{n_sc} tình huống')
    check('Mỗi chương hiển thị đủ thẻ, bảng so sánh, tình huống, must-memorize, bẫy', ok_all, '; '.join(info))
    ready(page, '#theory-4')
    total = page.locator('input[data-th]').count()
    page.locator('input[data-th="4|ov"]').check()
    page.locator('input[data-th="4|s0"]').check()
    check('Đánh dấu đã học cập nhật thanh tiến độ', text(page, '#thp') == f'2/{total}', text(page, '#thp'))
    page.reload(); page.wait_for_selector('.tb')
    check('Tải lại trang vẫn giữ phần đã học', page.locator('input[data-th="4|s0"]').is_checked() and text(page, '#thp') == f'2/{total}')
    check('Dữ liệu đã học lưu trong ob.v1', bool(S(page).get('th', {}).get('4', {}).get('s0', {}).get('v')))
    page.locator('input[data-th="4|s0"]').uncheck()
    check('Bỏ đánh dấu cũng được lưu', text(page, '#thp') == f'1/{total}')
    page.click('.thend [data-thquiz]'); page.wait_for_selector('.qtext')
    r = S(page)['resume']
    check('Nút cuối chương mở ngay quiz Chapter 4 (20 câu, đúng chương)',
          len(r['ids']) == 20 and all(QM[i]['ch'] == 4 for i in r['ids']) and r['back'] == '#theory-4', r['label'])
    ready(page, '#theory')
    check('Danh sách chương hiện tiến độ lý thuyết của Chapter 4', '1/%d' % total in text(page))
    ready(page, '#theory-6.1')
    page.click('.toc [data-jump="tb-trap"]'); page.wait_for_timeout(600)
    check('Mục lục nhảy tới phần G', page.evaluate("document.getElementById('tb-trap').getBoundingClientRect().top < innerHeight"))
    check('Không có lỗi console', not page.errors, '; '.join(page.errors))
    ctx.close()
    ctx, page = new_page(b, viewport=(390, 844))
    over = []
    for c in chs:
        ready(page, '#theory-' + str(c))
        if page.evaluate('document.documentElement.scrollWidth > innerWidth'):
            over.append(str(c))
    check('Điện thoại 390px: không trang lý thuyết nào tràn ngang', not over, ','.join(over))
    ready(page, '#theory-5')
    page.click('.thh [data-thquiz]'); page.wait_for_selector('.qtext')
    check('Điện thoại: nút “Làm quiz chương này” hoạt động', all(QM[i]['ch'] == 5 for i in S(page)['resume']['ids']))
    check('Không có lỗi console (điện thoại)', not page.errors, '; '.join(page.errors))
    ctx.close()

def main():
    srv = serve()
    only = os.environ.get('ONLY')
    with sync_playwright() as p:
        kw = dict(args=['--no-sandbox'])
        if os.environ.get('CHROME'):
            kw['executable_path'] = os.environ['CHROME']
        browser = p.chromium.launch(**kw)
        for n, fn in enumerate((t1_resume_essay, t2_refresh, t3_switch, t4_mistakes, t5_mock, t6_long_case, t7_sync, t8_full, t9_theory), 1):
            if only and str(n) not in only.split(','):
                continue
            try:
                fn(browser)
            except Exception as e:  # một nhóm hỏng không che kết quả các nhóm khác
                check(f'Nhóm {n} chạy hết không bị gián đoạn', False, repr(e)[:900])
        browser.close()
    srv.shutdown()
    ok = sum(1 for r in results if r[1])
    print(f'\nKẾT QUẢ: {ok}/{len(results)} kiểm tra đạt')
    sys.exit(0 if ok == len(results) else 1)


if __name__ == '__main__':
    main()
