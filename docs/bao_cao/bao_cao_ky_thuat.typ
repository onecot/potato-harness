// Báo cáo kỹ thuật vòng 2, Track 2 "The Builder".
// Dựng PDF từ gốc repo:  typst compile docs/bao_cao/bao_cao_ky_thuat.typ
// Đưa vào code.zip:      python round2/pack.py --report docs/bao_cao/bao_cao_ky_thuat.pdf
// Phông chữ và hình vẽ đều có sẵn trong Typst (đã thử với 0.15.1), không cần tải thêm gói nào.
//
// Báo cáo được viết cho bài nộp vòng 2. Đội không nộp kịp hạn 31/12/2026, nên bản lưu ở đây ghi rõ điều đó
// và bỏ email đăng ký. Mã được mô tả là commit fa13fa1, bản đạt 99,4 điểm ở vòng public.

// ---------- A. Thông tin đội ----------
#let team = [Potato]
#let members = [Lê Minh Tân, Nguyễn Đăng Quốc Thịnh, Nguyễn Đức Giang]
#let public-score = [99,4]

// ---------- B. Số liệu theo phiên bản ----------
#let version = "4.7"             // commit fa13fa1. agent.py: version() vẫn trả về "4.6"
#let logged-version = "4.6"
#let code-size = [32 file Python, khoảng 18.400 dòng] // kit/potato/*.py
#let limit = (
  turns: 60,                      // final.py: max_turns
  stop: 550,                      // agent.py: TIME_BUDGET - STOP_MARGIN (giây)
  open: 4,                        // model_calls.py: MAX_OPEN
  silence: [13 đến 50],           // model_calls.py: SILENCE, HEDGE_AFTER (giây)
  copies: 3,                      // model_calls.py: MAX_COPIES
  outage: 45,                     // model_calls.py: PATIENCE (giây)
  outage-429: 60,                // model_calls.py: LIMIT_PATIENCE (giây)
  late: 180,                      // model_calls.py: LIMIT_LATE (giây)
  think: [5.000],                 // model_calls.py: THINK_TOKENS
  blocks: [hai],                  // verify.py: MAX_VERIFY_BLOCKS
  review-left: [2 phút],          // audit.py: FALLBACK_MIN_LEFT (100 giây, so với lời giải thứ hai),
                                  // FLASH_MIN_TIMEOUT + AUDIT_RESERVE (130 giây, V Flash soát)
  findings: 8,                    // audit.py: MAX_ITEMS
  double-pages: 10,               // documents.py: DOUBLE_PAGES
  steps: 20,                      // desktop.py: MAX_STEPS
)

// ---------- C. Số đo từ log của batch được chấm và từ lần chạy thử trong image ----------
#let measured-version = "4.7"
#let measured = (
  total: "21,3 triệu",
  mean: 213,
  median: 163,
  longest: 543,
  kinds: ( // loại task, số task, token trung bình mỗi task (nghìn)
    ([Web], 39, 289),
    ([File], 38, 181),
    ([Chương trình desktop], 12, 103),
    ([Màn hình trình duyệt], 11, 177),
  ),
)
// Lần chạy thử bằng round2/simulate.py, theo ROADMAP.md, mục V4.5
#let trial = (version: "4.5", runs: 15, open: 4, requests: 14, tokens: 125, memory-runs: [Chín], memory: 323)

// ---------- D. Thành phần bên ngoài: tên, phiên bản, giấy phép, việc trong harness ----------
#let components = (
  ([Harbor], [0.27.0], [Apache-2.0], [Lớp agent cơ sở, môi trường task, nhật ký]),
  ([openai (Python)], [3.76.1], [Apache-2.0], [Gửi request tới gateway (không gọi OpenAI)]),
  ([httpx], [0.29.0], [BSD-3-Clause], [Đi kèm openai, để báo lỗi quá thời gian chờ]),
  ([pydantic], [2.14.4], [MIT], [Khai báo và kiểm tra cấu hình của harness]),
  ([numpy], [2.5.5], [BSD-3-Clause; phần nhỏ 0BSD, MIT, Zlib, CC0-1.0], [Tính toán trên ảnh màn hình]),
  ([opencv-python-headless], [4.14.0.94], [Apache-2.0; kèm FFmpeg (LGPL-2.1)],
    [Tìm nút và ô nhập trên ảnh, ghép ảnh cuộn, phóng to ảnh nhỏ]),
  ([openpyxl, et_xmlfile], [3.1.5, 2.0.0], [MIT], [Đọc và ghi Excel trong môi trường task]),
  ([Python], [3.12], [PSF-2.0], [Image gốc #box(`python:3.12-slim-bookworm`)]),
)
#let pinned-packages = 116 // số dòng ghim phiên bản trong round2/constraints.txt
#let litellm = "1.115.1"

// ---------- Trình bày ----------
#let accent = rgb("#1f4e79")
#set document(title: "Báo cáo kỹ thuật: harness Potato", date: none)
#set page(
  paper: "a4",
  margin: (x: 20mm, top: 17mm, bottom: 18mm),
  footer: context text(8.5pt, fill: luma(90))[
    Báo cáo kỹ thuật, harness Potato #version #h(1fr) Trang #counter(page).display("1/1", both: true)
  ],
)
#set text(font: "Libertinus Serif", size: 11pt, lang: "vi")
#set par(justify: true, leading: 0.6em, spacing: 0.85em)
#set heading(numbering: "1.1")
#show heading: set text(fill: accent)
#show heading.where(level: 1): set text(13.5pt)
#show heading.where(level: 1): set block(above: 1.35em, below: 0.75em)
#show heading.where(level: 2): set text(11.5pt)
#show heading.where(level: 2): set block(above: 1.15em, below: 0.65em)
#show raw: set text(font: "DejaVu Sans Mono", size: 0.95em)
#set enum(spacing: 0.6em, indent: 0pt, body-indent: 0.5em)
#set list(spacing: 0.55em, indent: 0pt, body-indent: 0.5em)
#set table(
  stroke: (_, y) => (bottom: if y == 0 { 0.8pt + accent } else { 0.4pt + luma(200) }),
  inset: (x: 4pt, y: 3.4pt),
  align: left + horizon,
)
#show table: set text(10pt)
#show table: set par(justify: false, leading: 0.5em)
#show table.cell.where(y: 0): set text(weight: "bold", fill: accent)
#set figure(gap: 0.6em)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.caption: set text(10pt)

// ---------- Hình 1 (đơn vị: mm) ----------
#let ink = rgb("#39434f")
#let flow = {
  // Cột: vị trí, bề rộng, màu nền, màu viền
  let code = (x: 9, w: 52, fill: rgb("#e9edf2"), line: rgb("#7b8794"))
  let pro = (x: 75, w: 37, fill: rgb("#d9e7f7"), line: rgb("#3a6db0"))
  let flash = (x: 117, w: 31, fill: rgb("#fdeacb"), line: rgb("#b9721a"))
  let swift = (x: 151, w: 19, fill: rgb("#dcf0de"), line: rgb("#3c8748"))
  let put(x, y, body) = place(top + left, dx: x * 1mm, dy: y * 1mm, body)
  let head(lane, name) = put(lane.x, 0, box(
    width: lane.w * 1mm, height: 7mm, fill: lane.line, radius: 1.5pt,
    align(center + horizon, text(9.5pt, fill: white, weight: "bold", name)),
  ))
  let node(lane, y, h, body, when-needed: false) = put(lane.x, y, box(
    width: lane.w * 1mm, height: h * 1mm, fill: lane.fill, radius: 1.5pt, inset: (x: 1.6mm),
    stroke: (paint: lane.line, thickness: 0.8pt, dash: if when-needed { "dashed" }),
    align(left + horizon, { set par(justify: false, leading: 0.42em); text(9pt, body) }),
  ))
  // Đường gấp khúc có mũi tên ở điểm cuối
  let arrow(..points) = {
    let p = points.pos()
    let (a, b) = (p.at(-2), p.at(-1))
    let (dx, dy) = (b.at(0) - a.at(0), b.at(1) - a.at(1))
    let (sx, sy) = (if dx > 0 { 1 } else if dx < 0 { -1 } else { 0 }, if dy > 0 { 1 } else if dy < 0 { -1 } else { 0 })
    let (long, half) = (2, 0.95)
    let mm(q) = (q.at(0) * 1mm, q.at(1) * 1mm)
    let base = (b.at(0) - sx * long, b.at(1) - sy * long)
    place(top + left, curve(
      stroke: 0.9pt + ink,
      curve.move(mm(p.at(0))), ..p.slice(1, -1).map(q => curve.line(mm(q))), curve.line(mm(base)),
    ))
    place(top + left, polygon(
      fill: ink, mm(b), mm((base.at(0) + sy * half, base.at(1) + sx * half)),
      mm((base.at(0) - sy * half, base.at(1) - sx * half)),
    ))
  }
  let note(x, y, body) = put(x, y, text(8.8pt, style: "italic", fill: ink, body))
  let step(n, name, more) = [*#n. #name* #linebreak() #more]

  box(width: 170mm, height: 117mm, {
    // Nền của vòng lặp chính
    put(6.5, 48, box(width: 143mm, height: 29mm, fill: luma(248), stroke: 0.5pt + luma(190), radius: 2pt))
    head(code, [Harness (code)])
    head(pro, [V Pro])
    head(flash, [V Flash])
    head(swift, [V Swift])

    node(code, 9, 9.5, step(1, [Nhận dạng loại task], [từ nội dung của đề]))
    node(code, 22, 9.5, step(2, [Đọc trước dữ liệu], [file, trang web, màn hình đầu tiên]))
    node(flash, 22, 9.5, [chép chữ từ trang quét và ảnh], when-needed: true)
    node(swift, 22, 9.5, [đọc thêm lần hai], when-needed: true)
    node(code, 35, 9.5, step(3, [Rút quy tắc], [nếu task kèm tài liệu quy định]))
    node(pro, 35, 9.5, [viết các quy tắc cần theo], when-needed: true)
    node(code, 50, 25, step(4, [Vòng lặp chính], [tối đa #limit.turns lượt: kiểm tra tham số, chạy thao tác trong môi trường task, trả kết quả]))
    node(pro, 50, 11, [*chọn một thao tác #linebreak() mỗi lượt*])
    node(pro, 64, 11, [task file: viết lời giải thứ hai ở nền], when-needed: true)
    node(flash, 50, 11, [web, màn hình: soát trước thay đổi đầu tiên], when-needed: true)
    node(flash, 64, 11, [làm thay khi V Pro không trả lời], when-needed: true)
    node(code, 80.5, 9.5, step(5, [Kiểm tra bằng code], [file kết quả, cấu trúc, mã số]))
    node(code, 93.5, 9.5, step(6, [Soát một lần], [trước khi kết thúc, nếu chưa soát]))
    node(flash, 93.5, 9.5, [soát khi không có lời giải thứ hai], when-needed: true)
    node(code, 106.5, 9.5, step(7, [Kết thúc], [kết quả ở lại môi trường task]))

    // Từ bước này sang bước sau
    let middle = code.x + code.w / 2
    for (a, b) in ((18.5, 22), (31.5, 35), (44.5, 50), (75, 80.5), (90, 93.5), (103, 106.5)) {
      arrow((middle, a), (middle, b))
    }
    let (right, left-pro, right-pro) = (code.x + code.w, pro.x, pro.x + pro.w)
    // Bước 2 và 3 hỏi model
    arrow((right, 26.75), (flash.x, 26.75))
    arrow((right + 52.5, 26.75), (right + 52.5, 19.2), (swift.x + swift.w / 2, 19.2), (swift.x + swift.w / 2, 22))
    arrow((right, 39.75), (left-pro, 39.75))
    // Vòng lặp chính
    arrow((left-pro, 53.4), (right, 53.4))
    note(right + 2.2, 49.1, [thao tác])
    arrow((right, 58.2), (left-pro, 58.2))
    note(right + 1.6, 59.7, [kết quả])
    arrow((flash.x, 55.5), (right-pro, 55.5))
    // Bước 6: so với lời giải thứ hai hoặc V Flash soát
    arrow((93.5, 75), (93.5, 95.8), (right, 95.8))
    note(right + 3, 91.5, [so sánh])
    arrow((flash.x, 100.6), (right, 100.6))
    note(right + 3, 101.9, [góp ý])
    // Quay lại vòng lặp chính
    arrow((code.x, 85.25), (4.6, 85.25), (4.6, 70), (code.x, 70))
    arrow((code.x, 98.25), (1.6, 98.25), (1.6, 64.5), (code.x, 64.5))
  })
}

// ---------- Nội dung ----------
#align(center)[
  #text(18pt, weight: "bold", fill: accent)[Báo cáo kỹ thuật: harness Potato]
  #v(-0.5em)
  #text(11pt)[VNPT AI Hackathon 2026, Track 2 "The Builder"]
  #v(-0.4em)
  #text(10pt, style: "italic")[Viết cho vòng 2 (Private Test). Đội không nộp kịp hạn 31/12/2026, nên không có điểm vòng 2.]
]

= Thông tin đội

#{
  show table.cell.where(y: 0): set text(weight: "regular", fill: black)
  table(
    columns: (46mm, 1fr),
    stroke: (bottom: 0.4pt + luma(200)),
    inset: (x: 4pt, top: 5.2pt, bottom: 4pt),
    [Tên đội], team,
    [Thành viên], members,
    [Harness], [Potato #version (nhật ký ghi #logged-version), lớp `potato.final:FinalPotato`],
  )
}

= Tổng quan harness

== Kiến trúc

Potato là harness do đội tự viết bằng Python, chạy trên Harbor 0.27.0. Harness nối với hai nơi: gateway của BTC để gọi ba model, và môi trường task qua hai lệnh của Harbor là `exec` (chạy chương trình) và `upload_file` (đưa file vào).

Model đọc hiểu, quyết định và viết code tính toán. Harness mở file, chạy lệnh, chụp màn hình, kiểm tra kết quả và canh thời gian. Những việc này không cần suy luận, nên làm bằng code để nhanh hơn và không tốn token.

== Luồng xử lý một task

Luồng đầy đủ có bảy bước. @flow cho thấy model nào tham gia ở bước nào. @kinds cho biết bước nào chạy với loại task nào.

#figure(
  flow,
  alt: "Sơ đồ bảy bước xử lý một task, chia cột theo phần làm việc: harness, V Pro, V Flash và V Swift.",
  caption: [Đường đi của một task. Khung nét liền luôn chạy. Khung nét đứt chỉ chạy khi cần. Hai mũi tên bên trái: còn lỗi hoặc còn chỗ cần xem lại thì quay về vòng lặp chính.],
) <flow>

+ *Nhận dạng.* Harness xếp task vào một trong bốn loại: file, web (làm qua request HTTP), chương trình desktop và màn hình trình duyệt (cả hai làm qua ảnh chụp, chuột và bàn phím). Dấu hiệu là địa chỉ và đường dẫn ghi trong đề. Loại task quyết định model được dùng công cụ nào.
+ *Đọc trước.* Nội dung đọc được đi kèm đề ngay ở lượt gọi đầu tiên, để model không tốn lượt tìm hiểu dữ liệu.
+ *Rút quy tắc.* V Pro đọc quy chế, quy trình của task rồi viết ra cách tính, điều kiện và ngoại lệ, kèm số điều khoản. Bản này nằm cạnh đề trong suốt quá trình làm. Khi nó khác tài liệu thì tài liệu được ưu tiên.
+ *Vòng lặp chính.* Mỗi lượt là một lần gọi V Pro: V Pro chọn một thao tác, harness chạy thao tác đó rồi trả kết quả. Với task file, V Pro còn được gọi riêng để viết lời giải thứ hai, vì code chạy không báo lỗi vẫn có thể tính sai. Lời giải này là một chương trình khác cho cùng đề, viết mà không thấy cách làm của vòng lặp chính, và ghi kết quả vào thư mục riêng.
+ *Kiểm tra bằng code.* Khi V Pro báo xong, harness kiểm tra mà không gọi model: file kết quả có đủ, mở được, đúng cấu trúc trong đề không, và mã số trong file có xuất hiện trong dữ liệu nguồn không. Còn lỗi thì V Pro làm tiếp, tối đa #limit.blocks lần.
+ *Soát một lần.* Với task file, harness so từng giá trị với lời giải thứ hai, rồi V Pro kiểm tra lại những chỗ khác nhau. Không có lời giải thứ hai, ví dụ vì dữ liệu quá dài, thì V Flash soát: nó đọc đề, tài liệu và kết quả rồi nêu những chỗ nghi sai. Với task web và task màn hình, V Flash soát sớm hơn, trước thay đổi hoặc quyết định đầu tiên, vì làm xong thì dữ liệu đã đổi. V Pro quyết định có sửa theo góp ý hay không. Trước khi sửa, harness chép lại kết quả đang hoàn chỉnh, và trả bản này về nếu hết giờ khi đang sửa dở. Khi chỉ còn khoảng #limit.review-left thì bỏ bước này, vì không kịp sửa nữa.
+ *Kết thúc.* Kết quả nằm trong môi trường task. File `trajectory.json` được ghi sau mỗi bước, nên lượt chạy bị ngắt giữa chừng vẫn còn nhật ký.

#figure(
  table(
    columns: (42mm, 1fr, 1fr, 1fr, 1fr),
    [Bước], [File], [Web], [Chương trình desktop], [Màn hình trình duyệt],
    [2\. Đọc trước], [file, tài liệu], [thêm trang web của task], [file, tài liệu; chụp màn hình], [chỉ chụp màn hình],
    [3\. Rút quy tắc], [có], [có, song song với các lượt đầu], [có], [không],
    [4\. Lời giải thứ hai], [có], [không], [không], [không],
    [5\. Kiểm tra bằng code], [có], [có, thêm bước xác nhận còn thiếu], [có], [chỉ kiểm tra báo cáo đã lưu],
    [6\. Soát], [so với lời giải thứ hai, hoặc V Flash], [V Flash], [V Flash], [V Flash],
  ),
  caption: [Các bước theo loại task],
) <kinds>

== Vai trò của ba model

#figure(
  table(
    columns: (auto, 1fr, 1.15fr),
    [Model], [Việc], [Khi nào],
    table.cell(rowspan: 3)[V Pro], [Chọn thao tác, xem trực tiếp ảnh màn hình và ảnh tài liệu], [Mọi lượt của vòng lặp chính],
    [Rút quy tắc], [Task có tài liệu quy định],
    [Viết lời giải thứ hai], [Task file],
    table.cell(rowspan: 3)[V Flash], [Chép chữ từ trang quét và ảnh], [Tài liệu không đọc được bằng code],
    [Soát, tối đa #limit.findings góp ý], [Task web, task màn hình; task file không có lời giải thứ hai],
    [Làm thay V Pro], [V Pro lỗi liên tục #limit.outage giây (#limit.outage-429 giây với lỗi 429), hoặc hết hạn mức phút khi còn dưới #limit.late giây],
    table.cell(rowspan: 2)[V Swift], [Đọc cùng lúc với V Flash để so hai bản chép], [Khi lần đọc có tối đa #limit.double-pages trang],
    [Đọc thay V Flash], [Trang mà V Flash không chép được],
  ),
  caption: [Việc của từng model],
) <models>

Harness tìm model theo tên trong `VNPTAI_MODELS`, không theo thứ tự. V Flash đứng đầu danh sách ở vòng 2, nhưng V Pro vẫn là model chính.

Hai model cùng đọc một trang vì khi thử với phiếu viết tay, chúng sai ở những chỗ khác nhau. Harness ghi các chỗ khác nhau cạnh phần chữ, để V Pro phóng to ảnh và xem lại. Lời giải thứ hai do V Pro viết. Đội đã thử V Flash ở việc này, nhưng lời giải của nó làm harness báo sai ở cả những chỗ vốn đúng.

Để giữ token ở mức thấp, harness rút gọn kết quả của các lượt cũ trước khi gửi lại cho model. Nhật ký vẫn giữ đủ. Khi V Pro suy luận quá khoảng #limit.think token, harness dừng lượt đó, đưa lại phần đã nghĩ và yêu cầu trả lời. Trước khi có cách này, hơn một nửa số lượt dài như vậy hết giới hạn độ dài mà chưa có câu trả lời.

== Làm việc với môi trường task

*Dòng lệnh.* Model chạy được lệnh shell và code Python. Phiên Python giữ biến trong suốt task, nên model không phải đọc lại dữ liệu ở mỗi lượt.

*File.* Harness đọc PDF, DOCX, XLSX, PPTX, thư EML, file nén, SQLite và CSV bằng code. Trang quét và ảnh được chép thành chữ như ở @models. Model vẫn mở được ảnh gốc khi cần xem kỹ.

*Web.* Harness đọc trước website của task và đưa cho model danh sách bản ghi dạng bảng. Công cụ web chỉ gửi request tới địa chỉ ghi trong đề và không đi theo chuyển hướng sang nơi khác. Harness lọc cookie đăng nhập khỏi kết quả trước khi trả cho model. Biểu mẫu giống hệt lần trước bị giữ lại để tránh ghi hai lần, trừ khi model nói rõ là muốn gửi lại.

*Màn hình.* Harness chụp màn hình, tìm nút và ô nhập bằng xử lý ảnh, rồi ghi số lên ảnh. Model chọn theo số hoặc theo chữ nhìn thấy, không phải đoán tọa độ. Harness đổi lựa chọn đó thành thao tác chuột và bàn phím. Trang dài được cuộn và ghép thành một ảnh. Một lượt làm được tối đa #limit.steps bước, để không phải gọi model cho từng cú bấm.

- _Màn hình trình duyệt:_ ảnh và thao tác đi qua dịch vụ `gui.local:8000` của BTC. Model không có shell và Python, chỉ có thêm một máy tính số học và lệnh lưu báo cáo. Token của dịch vụ này không được đưa cho model.
- _Chương trình desktop:_ harness chụp bằng `import` và điều khiển bằng `xdotool`, như gợi ý trong đề. Model vẫn có shell và Python để tính toán và ghi file kết quả. Model được dặn chỉ làm việc qua cửa sổ ứng dụng, nhưng code không giới hạn việc dùng shell. Ở cả 12 task public loại này, ứng dụng chạy trong container khác và chỉ dùng chung màn hình với môi trường task, nên shell không đọc được dữ liệu của ứng dụng.

== Giới hạn và xử lý lỗi

#figure(
  table(
    columns: (62mm, 1fr),
    [Giới hạn hoặc lỗi], [Harness làm gì],
    [600 giây mỗi task], [Tự dừng ở giây #limit.stop. Phần đã lưu vẫn được chấm],
    [5 request cùng lúc], [Mở tối đa #limit.open, vì request vừa bỏ có thể còn được tính trong chốc lát],
    [30 request và 300.000 token mỗi phút: V Flash 120.000, V Swift 100.000, V Pro 80.000], [Gặp lỗi 429 thì chờ rồi gọi lại. Gần hết giờ hoặc hết hạn mức ngày của V Pro thì V Flash làm thay],
    [Gateway không trả lời], [Sau #limit.silence giây im lặng, tùy model và loại request, thì gửi thêm một bản. Có tối đa #limit.copies bản, lấy câu trả lời đến trước],
    [Không có mạng, hệ thống file chỉ đọc], [Thư viện nằm sẵn trong image. Container harness chỉ ghi nhật ký vào thư mục log],
  ),
  caption: [Cách harness giữ trong giới hạn của vòng 2],
) <limits>

Khi một phần phụ hỏng, ví dụ bước soát, harness bỏ phần đó và làm tiếp. Khi gặp lỗi không khắc phục được sau ít nhất một lượt làm việc, harness kết thúc bình thường để phần đã lưu vẫn được chấm.

Đội đã chạy thử bản #trial.version trong image, với giới hạn của vòng 2. Trong #trial.runs lượt, harness mở nhiều nhất #trial.open request cùng lúc, dùng nhiều nhất #trial.requests request và #trial.tokens nghìn token mỗi phút. #trial.memory-runs lượt có đo bộ nhớ, nhiều nhất là #trial.memory MB trên 4 GB. Bản #version dùng cùng cách dựng image và đã qua phần tự kiểm của BTC, nhưng chưa chạy lại các lượt thử này.

= Thành phần bên ngoài

*Phần có sẵn.* Potato kế thừa lớp agent cơ sở của Harbor. Từ Terminus 2, agent mẫu trong Harbor, harness chỉ dùng lại khai báo cách nhận địa chỉ và key của gateway, đúng như README của kit hướng dẫn. Vòng lặp, prompt và công cụ của Terminus 2 không được dùng.

*Phần đội tự phát triển.* Toàn bộ thư mục `potato` (#code-size): vòng lặp chính, prompt, công cụ, phần đọc tài liệu, web và màn hình, lời giải thứ hai, các bước kiểm tra và soát. Đội có tham khảo ý tưởng từ các bài báo, trong đó có ReAct (arXiv:2210.03629) về xen kẽ thao tác và quan sát, CodeAct (arXiv:2402.01030) về dùng code làm thao tác, The Complexity Trap (arXiv:2508.21433) về rút gọn lịch sử.

*Thư viện.* @components liệt kê mã nguồn mở mà harness dùng trực tiếp. Riêng openpyxl và et_xmlfile được đưa vào môi trường task khi ở đó chưa có, vì lúc chạy không có mạng để cài. File `constraints.txt` trong `code.zip` khóa phiên bản của toàn bộ #pinned-packages gói Python trong image. Theo khai báo trong các gói, phần lớn dùng MIT, Apache-2.0 hoặc BSD. Số còn lại dùng ISC, PSF, MPL-2.0, Unlicense và CNRI-Python. Không gói nào khai báo giấy phép GPL.

*Công cụ của BTC.* Một số công cụ có sẵn trong môi trường task, harness chỉ gọi chứ không đóng gói: Poppler để đọc PDF, ImageMagick và `xdotool` cho màn hình, LibreOffice để tính công thức Excel khi so sánh.

#figure(
  table(
    columns: (39mm, 21mm, 40mm, 1fr),
    [Thành phần], [Phiên bản], [Giấy phép], [Dùng để làm gì],
    ..components.flatten(),
  ),
  caption: [Mã nguồn mở harness dùng trực tiếp],
) <components>

= Kết quả vòng 1

Điểm vòng public: #public-score

Batch được chấm dùng Potato #measured-version: 100 task public, mỗi task một lần, lần lượt từng task. Mã của batch là commit `fa13fa1`. Số đo lấy từ log.

#figure(
  table(
    columns: (1fr, 26mm, 58mm),
    align: (left + horizon, right + horizon, right + horizon),
    [Loại task], [Số task], [Token trung bình mỗi task],
    ..measured.kinds.map(((kind, count, tokens)) => (kind, [#count], [#tokens nghìn])).flatten(),
    [*Cả batch*], [*100*], [*#measured.mean nghìn* (trung vị #measured.median nghìn)],
  ),
  caption: [Lượng token của batch được chấm, tổng cộng #measured.total],
) <tokens>

Task lâu nhất mất #measured.longest giây trên giới hạn 600 giây. Cả 100 task kết thúc bình thường.

*Chưa đo.* Với mã này, mỗi task mới chạy một lần, nên chưa có số liệu về độ ổn định qua ba lượt chạy. Một phần của mức 99,4 điểm có thể do may rủi.

= Cam kết

- *Chỉ dùng ba model của BTC.* Khi chạy, harness chỉ gọi V Pro, V Flash và V Swift qua gateway của BTC. Địa chỉ và key do Harbor truyền vào lúc chạy, không ghi trong code. Mỗi câu trả lời được dùng đều có tên model và id phản hồi trong `trajectory.json`, nên BTC đối chiếu được.
- *Không dùng dịch vụ hay model AI nào khác.* Khi chạy, harness không gọi dịch vụ hay model AI nào ngoài ba model trên. Phần tìm nút và ô nhập trên ảnh là xử lý ảnh thông thường bằng OpenCV, không có model học máy.
- *Không ghi sẵn đáp án.* Code không chứa đáp án hay tên task của bộ public, và không rẽ nhánh theo một task cụ thể. Prompt có hai đoạn giải nghĩa chung, viết sau khi đội xem lại các lượt chạy ở vòng public: thứ tự khôi phục từ các bản sao lưu, và câu "không thao tác nào khác" nghĩa là chỉ làm đúng việc đề yêu cầu. Mỗi đoạn chỉ được thêm khi đề nhắc tới chủ đề đó.

*Kết nối mạng.* Từ container harness, code của đội chỉ kết nối tới gateway. Trong môi trường task, công cụ của harness chỉ kết nối tới trang web ghi trong đề và dịch vụ màn hình của BTC. Code do model viết không bị harness chặn mạng, nhưng môi trường task ở vòng 2 không có mạng ngoài.

Harbor kéo theo thư viện litellm #litellm (MIT). Khi được nạp, nó thử tải một bảng giá model từ GitHub, trừ khi biến `LITELLM_LOCAL_MODEL_COST_MAP` là `True` như trong lệnh tự kiểm của BTC. Không tải được thì nó dùng bảng có sẵn. Harness không gọi model qua litellm và không dùng bảng giá này.
