# OB Learning Hub

Web ôn tập **Organizational Behavior (IM2017, HCMUT)**: https://hoangtrung1702ut-design.github.io/ob-learning-hub/

- 344 câu (320 trắc nghiệm + 24 tự luận ngắn) cho Chapter 1–7, có giải thích tiếng Việt.
- Luyện theo chương, lọc theo chủ đề / độ khó / loại câu / nguồn.
- Thi thử 40 trắc nghiệm + 2 tự luận trong 70 phút; đáp án chỉ hiện sau khi nộp.
- Sổ tay câu sai, thống kê theo chương và chủ đề, tìm kiếm, sáng/tối.
- Lưu tiến độ trên trình duyệt (`ob.v1`); tùy chọn đồng bộ qua Supabase (bảng `progress_ob`).

Phương án nhiễu, giải thích và các câu biên soạn mới không phải đáp án chính thức của giảng viên.
Chi tiết số câu, bản đồ nội dung và câu cần xác nhận: [INVENTORY.md](INVENTORY.md).

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `bank/` | Dữ liệu câu hỏi (`ch*.json`), bản đồ chương (`meta.json`), nguồn đối chiếu (`refs.json`) |
| `build.py` | Kiểm tra dữ liệu, dựng `site/bank.json` và `INVENTORY.md` |
| `site/` | Trang web tĩnh (được GitHub Actions đưa lên Pages) |
| `test/e2e.py` | Kiểm thử tự động bằng Playwright |
| `supabase_schema.sql` | Bảng và chính sách RLS |

## Sửa câu hỏi và đưa lên lại

```bash
# 1. sửa bank/chX.json
python3 build.py                 # phải báo OK
# 2. kiểm thử
pip install playwright && playwright install chromium
python3 test/e2e.py
# 3. đưa lên
git add -A && git commit -m "Cập nhật câu hỏi" && git push
```

GitHub Actions tự triển khai thư mục `site/` khi có thay đổi trên nhánh `main`.

Trang được phát triển từ mã nguồn PLDC Learning Hub. Kho này không chứa slide hay giáo trình gốc.
