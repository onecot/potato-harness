<div align="center">
  <img src="assets/potato-logo.svg" alt="Logo Potato" width="120" />
  <h1>Potato</h1>
  <p>Agent harness giải tác vụ văn phòng tiếng Việt trong Docker: tệp, bản quét, ứng dụng web và giao diện desktop.</p>
  <p><strong>99,4 / 100</strong> điểm Public Test chính thức, VNPT AI Hackathon 2026, Track 2 "The Builder".</p>
  <p>
    <a href="docs/bao_cao/bao_cao_ky_thuat.pdf">Báo cáo kỹ thuật (PDF)</a> ·
    <a href="docs/guide.md">Tài liệu chi tiết</a> ·
    <a href="docs/history/ROADMAP.md">Nhật ký phát triển</a> ·
    <a href="README.md">English</a>
  </p>
</div>

## Bài toán

Mỗi bài gồm một đề tiếng Việt và một container có bảng tính, tài liệu quét, ứng dụng web hoặc chương trình desktop. Agent có 10 phút. Bộ chấm không xem agent nói gì, chỉ kiểm tra tệp và dữ liệu mà agent để lại.

Đội chỉ được dùng ba model VNPT AI (V Pro, V Flash, V Swift) qua một gateway có hạn mức. Phần việc của đội là harness bao quanh model: model thấy gì, được làm thao tác nào, đáp án được kiểm tra ra sao và xử lý thế nào khi lời gọi bị lỗi.

## Cách hoạt động

```mermaid
flowchart TD
    A[Đề bài] --> B["Đọc trước: tệp, bản quét, trang web, màn hình đầu tiên"]
    B --> C["Rút quy tắc từ tài liệu của đề"]
    C --> D["Vòng lặp chính: V Pro chọn một thao tác mỗi lượt"]
    D <--> E["Shell, Python giữ trạng thái, biểu mẫu web, thao tác màn hình"]
    D --> F["Rà soát trước thay đổi đầu tiên không thể hoàn tác"]
    F --> D
    D --> G["Kiểm tra bằng code: tệp, định dạng, mã, phần chép nguyên văn"]
    D -.-> H["Bài chỉ có tệp: lời giải thứ hai độc lập"]
    H --> G
    G -- "còn chỗ sai" --> D
    G --> I[Xong]
```

V Pro ra quyết định. V Flash đọc bản quét, rà soát và làm thay khi V Pro không phục vụ. V Swift đọc lại lần hai các bộ bản quét nhỏ.

## Các vấn đề đã giải quyết

| Vấn đề | Cách làm của Potato |
|---|---|
| Code chạy không báo lỗi vẫn có thể tính sai | Viết chương trình thứ hai cho cùng đề mà không thấy chương trình đầu, so từng giá trị, chỗ nào khác thì model xem lại |
| Biểu mẫu đã gửi, nút đã bấm thì không rút lại được | Một lượt rà soát độc lập trước thay đổi đầu tiên ở bài web và bài màn hình |
| Model đoán tọa độ màn hình kém | Xử lý ảnh tìm và đánh số từng điều khiển. Model chọn theo số hoặc theo chữ, không dùng tọa độ |
| Chữ tiếng Việt nhỏ trong ảnh bị đọc nhầm | Phóng to ảnh trước khi đọc. Trên tài liệu tự tạo với chữ cao 13 pixel, tỷ lệ tên và địa chỉ bị V Flash chép sai giảm từ 24,7% xuống 4,0% |
| Cùng một bản quét, mỗi lần đọc ra một kiểu | Đọc ở nhiệt độ 0. Trên 32 ảnh thật, số ảnh được đọc giống hệt nhau tăng từ 13 lên 32 |
| Gateway treo, từ chối hoặc hết hạn mức | Gửi lại yêu cầu im lặng quá lâu, model khác làm thay, một phần trợ giúp hỏng không làm mất bài |
| Sửa muộn làm hỏng đáp án đã xong | Giữ bản đã hoàn chỉnh và trả lại nếu hết giờ khi đang sửa dở |

Harness vẽ số lên ảnh chụp trước khi model nhìn thấy. Trang dưới đây là ví dụ tự tạo:

![Trang duyệt đề nghị thanh toán, mỗi liên kết, ô nhập và nút có một số](assets/numbered-controls.png)

## Kết quả

Điểm chính thức trên 100 bài public, mỗi bài chạy một lần:

| Bản | Điểm cao nhất | Thay đổi chính |
|---|---|---|
| V4.3 | 90,7 | Điểm chính thức đầu tiên |
| V4.5 | 98,3 | Lời giải thứ hai, kiểm tra chéo, không mất bài khi gặp lỗi |
| V4.6 | 96,8 | Thêm dạng tệp, rà soát bài màn hình. Chạy sau khi gateway siết hạn mức |
| **V4.7** | **99,4** | Sửa các lỗi tìm thấy trong log của V4.6 |

Ở lô 99,4 điểm, cả 100 bài kết thúc bình thường, trung bình dùng 213 nghìn token, bài lâu nhất mất 543 trên 600 giây. Nhật ký có [điểm của mọi lô](docs/history/ROADMAP.md#điểm-chính-thức-của-các-lô-public-100), kể cả các lô thấp.

**Những điều các con số này chưa cho biết**

- Không có điểm Private Test. Đội lỡ hạn nộp vòng 2, chỉ mở trong ngày 31/12/2026.
- Mỗi bản chỉ được chấm với một lần chạy mỗi bài, nên chênh lệch nhỏ giữa các bản có phần may rủi. Một bản sau đó, không gộp vào đây, được 98,6.
- Chưa đo tỷ lệ một bài đúng cả ba lần chạy liên tiếp.

## Chạy test

712 test chạy ngoại tuyến, không cần Docker hay API key, mất khoảng hai phút.

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt
PYTHONPATH=kit python -m unittest discover -s tests
```

Muốn chạy agent trên bài thật thì cần starter kit của BTC và key VNPT AI, cả hai đều không có trong repo. Xem [docs/usage.md](docs/usage.md).

## Cấu trúc repo

| Đường dẫn | Nội dung |
|---|---|
| [`kit/potato/`](kit/potato) | Mã harness. Nên đọc [`agent.py`](kit/potato/agent.py) (vòng lặp) và [`final.py`](kit/potato/final.py) (cấu hình được chấm) trước |
| [`tests/`](tests) | Test ngoại tuyến, có trình duyệt giả và chương trình desktop giả |
| [`round2/`](round2) | Docker image, đóng gói và bộ giả lập giới hạn của cuộc thi |
| [`docs/`](docs) | Báo cáo kỹ thuật, tài liệu thiết kế và nhật ký phát triển |

## Đội

Potato, đội ba người, làm từ 23 tới 30/12/2026. Mã nguồn do [@onecot](https://github.com/onecot) và [@vngthin](https://github.com/vngthin) viết.

Potato chạy trên [Harbor](https://github.com/harbor-framework/harbor), kèm sẵn `openpyxl` và `et_xmlfile` (MIT).
