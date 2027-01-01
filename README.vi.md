<div align="center">
  <img src="assets/potato-logo.svg" alt="Logo Potato" width="120" />
  <h1>Potato</h1>
  <p>Harness viết bằng Python giúp agent xử lý tài liệu tiếng Việt, ứng dụng web và phần mềm desktop.</p>
  <p><strong>99,4 / 100</strong> điểm Public Test chính thức, VNPT AI Hackathon 2026, Track 2 "The Builder".</p>
  <p>
    <a href="docs/bao_cao/bao_cao_ky_thuat.pdf">Báo cáo kỹ thuật (PDF)</a> ·
    <a href="docs/guide.md">Tài liệu chi tiết</a> ·
    <a href="docs/history/ROADMAP.md">Nhật ký phát triển</a> ·
    <a href="README.md">English</a>
  </p>
</div>

## Bài toán

Agent có 10 phút để làm theo một yêu cầu tiếng Việt trong container Docker. Chẳng hạn, agent có thể phải đối chiếu bảng tính với chứng từ quét rồi cập nhật ứng dụng web. Bộ chấm kiểm tra các tệp và trạng thái ứng dụng sau khi agent làm xong.

Đội được dùng ba model VNPT qua một gateway có hạn mức. Potato chọn dữ liệu gửi cho từng model, kiểm tra kết quả và xử lý khi yêu cầu bị gián đoạn.

## Thử nhận diện nút trên màn hình

Để mở chứng từ của phiếu **DN-103**, model có thể yêu cầu `{"action": "click", "mark": 9}`. Nếu chọn số 8, nó sẽ mở chính phiếu đề nghị thanh toán. [Potato tìm và đánh số](kit/potato/targets.py) các nút, liên kết và ô nhập từ [ảnh chụp trang mẫu](assets/payment-requests.png).

![Trang thanh toán giả lập có 15 phần tử được đánh số. Số 9 là chứng từ của phiếu DN-103.](assets/numbered-controls.png)

Chạy [demo](scripts/number_controls.py) bằng [uv](https://docs.astral.sh/uv/) từ thư mục gốc. Lệnh tạo ảnh `numbered.png` và in ra loại cùng tọa độ tâm của từng phần tử. Demo chạy ngay trên máy, không cần model, Docker hay bộ công cụ của BTC.

```bash
PYTHONPATH=kit uv run --python 3.12 --with-requirements requirements-gui.txt scripts/number_controls.py
```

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

### Những chỗ dễ sai

| Vấn đề | Cách Potato xử lý |
|---|---|
| Chương trình chạy bình thường nhưng tính sai | Với bài xử lý tệp, [một chương trình thứ hai](kit/potato/second.py) giải độc lập cùng đề. Agent đối chiếu hai kết quả rồi xem lại những chỗ khác nhau. |
| Gửi biểu mẫu hoặc bấm nút xong khó hoàn tác | Nếu còn đủ thời gian, [một lượt rà soát độc lập](kit/potato/audit.py) kiểm tra các quyết định trước thay đổi đầu tiên khó hoàn tác. |
| Chữ tiếng Việt nhỏ dễ bị đọc nhầm | Khi [phóng to ảnh](kit/potato/pictures.py) tài liệu tự tạo với chữ cao 13 pixel, tỷ lệ tên và địa chỉ bị V Flash chép sai giảm từ 24,7% xuống 4,0%. |
| Cùng một bản quét, mỗi lần đọc ra một kiểu | Ở nhiệt độ 0, V Flash chép giống hệt nhau trong hai lần đọc cả 32 ảnh, so với 13 ảnh ở nhiệt độ mặc định. Phép đo này chỉ cho biết độ nhất quán. |
| Gateway treo hoặc từ chối yêu cầu | [Bộ xử lý yêu cầu](kit/potato/model_calls.py) thử lại trong thời gian còn lại và có thể chuyển model. |
| Hết giờ khi đang sửa kết quả | Agent khôi phục [bản hoàn chỉnh gần nhất](kit/potato/kept.py). |

## Kết quả

Mỗi lô chạy một lượt trên cùng 100 bài Public Test. Bảng ghi điểm chính thức cao nhất của từng phiên bản.

| Bản | Điểm cao nhất | Thay đổi chính |
|---|---|---|
| V4.3 | 90,7 | Điểm chính thức đầu tiên |
| V4.5 | 98,3 | Lời giải độc lập, kiểm tra chéo và khôi phục kết quả khi gặp lỗi |
| V4.6 | 96,8 | Thêm dạng tệp, rà soát bài màn hình. Chạy sau khi gateway siết hạn mức |
| **V4.7** | **99,4** | Sửa các lỗi tìm thấy trong log của V4.6 |

Trong [lô đạt 99,4 điểm](docs/history/ROADMAP.md#điểm-chính-thức-của-các-lô-public-100), cả 100 bài đều xong trong hạn. Trung bình mỗi bài dùng 213 nghìn token. Bài lâu nhất mất 543 trên 600 giây. Mã harness ở đây khớp với [commit `fa13fa1`](https://github.com/onecot/potato-agent/commit/fa13fa110b536a61baf0959fac4068694dab2251).

**Giới hạn của kết quả.** Đội lỡ hạn nộp ngày 31/12/2026 nên không có điểm Private Test. Đội chưa đo độ ổn định qua ba lượt chạy. Một bản sửa sau đó đạt 98,6 điểm Public Test. Mỗi bản trong phép so sánh này chỉ chạy một lô, nên chênh lệch 0,8 điểm có thể do dao động giữa các lần chạy.

## Chạy test

Bộ 712 test chạy ngoại tuyến trong khoảng hai phút trên Linux. Cài Poppler (`poppler-utils` trên Ubuntu) để chạy cả test dựng ảnh từ PDF. macOS bỏ qua ba test máy tính cần cơ chế giới hạn bộ nhớ của Linux.

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt kit/potato/wheels/*.whl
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
